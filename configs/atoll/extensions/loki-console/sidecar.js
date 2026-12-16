#!/usr/bin/env node
/**
 * loki-console — Atoll notch extension for the Gimle-hosted Loki gateway.
 *
 * Shows the current (most recent non-cron) Loki session from Gimle's state.db
 * and lets Lucas send messages into it from the notch.
 *
 *   read path : SSH (gimle) + `sqlite3 -readonly` polling every 4 s — never writes.
 *   send path : the gateway's own session REST API
 *               (POST /api/sessions/{id}/chat, bearer API_SERVER_KEY) reached
 *               through an SSH-forwarded loopback 127.0.0.1:18642 → Gimle
 *               127.0.0.1:8642. The key is fetched from Gimle's ~/.hermes/.env
 *               at startup and held in memory (never logged). If the API is
 *               unreachable (e.g. the documented silent-socket-death mode),
 *               sends fall back to the canonical detached hermes CLI over SSH.
 *
 * Run:  node sidecar.js            (LaunchAgent: dk.loki-console)
 * Env:  LOKI_CONSOLE_SSH_HOST  (default: gimle)
 *       LOKI_CONSOLE_PORT      (default: 39291)
 *       LOKI_CONSOLE_TOKEN     (default: random per start; gates /state and /send)
 *       LOKI_CONSOLE_SESSION_ID (default: 20261027_095435_684751 — pinned Gimle session)
 *       ATOLL_BUNDLE_ID        (default: dev.hima.notch-plugins — already authorized)
 */
'use strict';

const http = require('node:http');
const { execFile } = require('node:child_process');
const os = require('node:os');
const path = require('node:path');
const crypto = require('node:crypto');
const fs = require('node:fs');

const {
  AtollClient,
  createNotchExperience,
  createLiveActivity,
  AtollLiveActivityPriority,
  createColor,
  symbolIcon,
} = require('@ebullioscopic/atoll-js');

// ── configuration ────────────────────────────────────────────────────────────
const SSH_HOST = process.env.LOKI_CONSOLE_SSH_HOST || 'gimle';
const PORT = Number(process.env.LOKI_CONSOLE_PORT || 39291);
const BUNDLE_ID = process.env.ATOLL_BUNDLE_ID || 'dev.hima.notch-plugins';
const EXPERIENCE_ID = 'dk.loki-console.tab.v1';
const ACTIVITY_ID = 'dk.loki-console.activity.v1';
const STATE_SQL_PATH = path.join(__dirname, 'state-query.sql');
const POLL_MS = 4000;
const JOB_POLL_MS = 2500;
const JOB_TIMEOUT_MS = 15 * 60 * 1000;
const REPRESHENT_MS = 5 * 60 * 1000;
const API_CYCLE_MS = 60 * 1000;

const API_FORWARD_PORT = 18642; // local end of the SSH forward
const API_TARGET = '127.0.0.1:8642'; // Gimle loopback API server
const API_TURN_TIMEOUT_MS = 16 * 60 * 1000; // one synchronous agent turn

const SSH_OPTS = [
  '-o', `ControlPath=${os.homedir()}/.ssh/cm-loki-console-%r@%h`,
  '-o', 'ControlMaster=auto',
  '-o', 'ControlPersist=600',
  '-o', 'ConnectTimeout=8',
  '-o', 'BatchMode=yes',
];

// Shared secret for the localhost API. It is embedded only in the presented
// webview HTML, so a random website that can reach 127.0.0.1 cannot read the
// session state or trigger sends. Override with LOKI_CONSOLE_TOKEN.
const API_TOKEN = process.env.LOKI_CONSOLE_TOKEN || crypto.randomBytes(16).toString('hex');
log(`console api token: ${API_TOKEN}`);

// ── logging ──────────────────────────────────────────────────────────────────
function log(...parts) {
  console.log(new Date().toISOString(), ...parts);
}

// ── shared state ─────────────────────────────────────────────────────────────
let state = {
  gimleReachable: false,
  session: null,
  messages: [],
  fetchedAt: 0,
  lastError: null,
};
let apiReachable = false;
let apiKey = null; // bearer for the Gimle API server; never logged
let job = null; // { id, sessionId, text, startedAt, status, detail, transport }
let atollConnected = false;

// ── ssh helpers ──────────────────────────────────────────────────────────────
function sshRun(remoteCommand, { timeoutMs = 30000 } = {}) {
  return new Promise((resolve) => {
    execFile(
      'ssh',
      [...SSH_OPTS, SSH_HOST, remoteCommand],
      { timeout: timeoutMs, maxBuffer: 4 * 1024 * 1024 },
      (err, stdout, stderr) => {
        resolve({
          code: err ? (err.code ?? 1) : 0,
          stdout: String(stdout || ''),
          stderr: String(stderr || ''),
          timedOut: Boolean(err && err.killed),
        });
      },
    );
  });
}

function sshRunStdin(remoteCommand, stdinData, { timeoutMs = 30000 } = {}) {
  return new Promise((resolve) => {
    const child = execFile(
      'ssh',
      [...SSH_OPTS, SSH_HOST, remoteCommand],
      { timeout: timeoutMs, maxBuffer: 4 * 1024 * 1024 },
      (err, stdout, stderr) => {
        resolve({
          code: err ? (err.code ?? 1) : 0,
          stdout: String(stdout || ''),
          stderr: String(stderr || ''),
          timedOut: Boolean(err && err.killed),
        });
      },
    );
    child.stdin.end(stdinData || '');
  });
}

function sshLocal(args, { timeoutMs = 15000 } = {}) {
  return new Promise((resolve) => {
    execFile('ssh', args, { timeout: timeoutMs }, (err, stdout, stderr) => {
      resolve({
        code: err ? (err.code ?? 1) : 0,
        stdout: String(stdout || ''),
        stderr: String(stderr || ''),
        timedOut: Boolean(err && err.killed),
      });
    });
  });
}

// ── state polling (read-only ssh sqlite) ─────────────────────────────────────
const SESSION_ID = process.env.LOKI_CONSOLE_SESSION_ID || '20261027_095435_684751';
const STATE_SQL = fs.readFileSync(STATE_SQL_PATH, 'utf8').replaceAll('__SESSION_ID__', SESSION_ID);

async function pollState() {
  const prevTitle = state.session ? (state.session.title || '(untitled)') : null;
  const res = await sshRunStdin('sqlite3 -readonly ~/loki-data/live/hermes/state.db', STATE_SQL);
  if (res.code !== 0 || !res.stdout.trim()) {
    state.gimleReachable = false;
    state.lastError = res.timedOut ? 'ssh timeout' : (res.stderr.trim() || 'ssh/sqlite failure');
    return;
  }
  let parsed;
  try {
    parsed = JSON.parse(res.stdout.trim());
  } catch {
    state.gimleReachable = false;
    state.lastError = 'unparseable state response';
    return;
  }
  const messages = Array.isArray(parsed.messages) ? parsed.messages : [];
  // chronological; drop empty assistant rows (tool-call-only turns)
  const cleaned = messages
    .slice()
    .reverse()
    .filter((m) => !(m.role === 'assistant' && !String(m.content || '').trim()))
    .slice(-14);
  state = {
    gimleReachable: true,
    session: parsed.session || null,
    messages: cleaned,
    fetchedAt: Number(parsed.now) || Math.floor(Date.now() / 1000),
    lastError: null,
  };
  const newTitle = state.session ? (state.session.title || '(untitled)') : null;
  if (newTitle !== prevTitle && atollConnected) presentActivity().catch(() => {});
}

// ── gateway API layer (send path) ────────────────────────────────────────────
async function fetchApiKey() {
  const res = await sshRunStdin(
    'sh -s',
    `sed -n 's/^API_SERVER_KEY=//p' "$HOME/.hermes/.env" | head -1`,
  );
  if (res.code !== 0) return false;
  const v = res.stdout.trim().replace(/^["']|["']$/g, '');
  if (!v) return false;
  apiKey = v;
  return true;
}

async function ensureApiForward() {
  // The ControlMaster is kept warm by the state poll; add the local forward to
  // it. "Already exists" style failures are tolerated — the health probe below
  // is the source of truth.
  const res = await sshLocal([
    ...SSH_OPTS, '-O', 'forward', '-L', `${API_FORWARD_PORT}:${API_TARGET}`, SSH_HOST,
  ]);
  if (res.code !== 0 && res.stderr && !/exist/i.test(res.stderr)) {
    log('forward request:', res.stderr.trim().slice(0, 120));
  }
}

function httpApiRequest(method, apiPath, bodyObj, timeoutMs) {
  return new Promise((resolve) => {
    const payload = bodyObj === undefined ? null : JSON.stringify(bodyObj);
    const req = http.request(
      {
        host: '127.0.0.1',
        port: API_FORWARD_PORT,
        path: apiPath,
        method,
        headers: {
          Host: `127.0.0.1:${API_FORWARD_PORT}`,
          Connection: 'close',
          ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {}),
          ...(payload ? { 'Content-Type': 'application/json', 'Content-Length': Buffer.byteLength(payload) } : {}),
        },
        timeout: timeoutMs,
      },
      (res) => {
        let data = '';
        res.setEncoding('utf8');
        res.on('data', (c) => { data += c; if (data.length > 2 * 1024 * 1024) req.destroy(); });
        res.on('end', () => {
          let body = null;
          try { body = JSON.parse(data); } catch { /* raw */ }
          resolve({ code: res.statusCode || 0, body, text: data });
        });
      },
    );
    let timedOut = false;
    req.on('timeout', () => { timedOut = true; req.destroy(new Error('api timeout')); });
    req.on('error', (e) => resolve({ code: 0, body: null, text: '', timedOut, transportError: String(e && e.message || e) }));
    if (payload) req.write(payload);
    req.end();
  });
}

async function ensureApi() {
  const master = await sshRun('true');
  if (master.code !== 0) { apiReachable = false; return; }
  await ensureApiForward();
  if (!apiKey) await fetchApiKey();
  const health = await httpApiRequest('GET', '/v1/health', undefined, 5000);
  apiReachable = health.code === 200;
}

// ── send jobs ────────────────────────────────────────────────────────────────
function buildJobScript(jobId, sessionId, textB64) {
  return [
    '#!/bin/sh',
    `jid='${jobId}'`,
    `txt="/tmp/loki-console-$jid.txt"`,
    `out="/tmp/loki-console-$jid.out"`,
    `ex="/tmp/loki-console-$jid.exit"`,
    `pid="/tmp/loki-console-$jid.pid"`,
    `rm -f "$txt" "$out" "$ex" "$pid"`,
    `printf %s '${textB64}' | base64 -D > "$txt"`,
    `nohup env HERMES_HOME="$HOME/loki-data/live/hermes" "$HOME/.local/bin/hermes" -r '${sessionId}' chat -Q -q "$(< \"$txt\")" > "$out" 2>&1 &`,
    `echo $! > "$pid"`,
    `nohup sh -c 'while kill -0 $(cat "$pid") 2>/dev/null; do sleep 2; done; echo done > "$ex" 2>/dev/null || true' >/dev/null 2>&1 &`,
    'echo started',
  ].join('\n');
}

function chatPath(sessionId) {
  return `/api/sessions/${encodeURIComponent(sessionId)}/chat`;
}

function completeFromApiResponse(j, res) {
  if (res.code === 200 && res.body && res.body.status === 'completed') {
    const reply = res.body.message && res.body.message.content;
    j.status = 'done';
    j.detail = reply
      ? `Loki replied: ${String(reply).slice(0, 140)}`
      : 'reply recorded in the session';
    log(j.id, 'api turn complete');
    return true;
  }
  return false;
}

async function dispatchSend(j) {
  if (!apiReachable) await ensureApi();
  if (!apiKey) await fetchApiKey();
  const res = await httpApiRequest('POST', chatPath(j.sessionId), { message: j.text }, API_TURN_TIMEOUT_MS);
  if (j !== job) return; // superseded
  if (!res.transportError && res.code === 200 && completeFromApiResponse(j, res)) return;
  if (res.transportError) {
    if (res.timedOut) {
      // The request was sent; the synchronous turn may still be running on
      // Gimle. Do not double-send via the CLI.
      j.status = 'timeout';
      j.detail = 'turn timed out or connection dropped — it may still complete; check the session';
      return;
    }
    // API unreachable (forward down, silent socket death): fall back to the
    // canonical detached CLI over SSH.
    log(j.id, 'api transport failure — falling back to ssh cli:', res.transportError);
    j.transport = 'cli';
    j.detail = 'api unreachable — dispatched via ssh cli';
    dispatchCliJob(j);
    return;
  }
  if (res.code === 401) {
    const ok = await fetchApiKey();
    if (ok) {
      const res2 = await httpApiRequest('POST', chatPath(j.sessionId), { message: j.text }, API_TURN_TIMEOUT_MS);
      if (j !== job) return;
      if (!res2.transportError && res2.code === 200 && completeFromApiResponse(j, res2)) return;
      if (res2.transportError) {
        if (res2.timedOut) {
          j.status = 'timeout';
          j.detail = 'turn timed out or connection dropped — it may still complete; check the session';
          return;
        }
        j.transport = 'cli';
        dispatchCliJob(j);
        return;
      }
      j.status = 'failed';
      j.detail = `api refused after key refresh (http ${res2.code})`;
      return;
    }
  }
  j.status = 'failed';
  const errText = (res.body && (res.body.error || res.body.detail || res.body.message)) || res.text.slice(0, 160);
  j.detail = `api http ${res.code}: ${String(errText).slice(0, 160)}`;
  log(j.id, j.detail);
}

function dispatchCliJob(j) {
  const textB64 = Buffer.from(j.text, 'utf8').toString('base64');
  sshRunStdin('sh -s', buildJobScript(j.id, j.sessionId, textB64)).then((res) => {
    if (j !== job) return;
    if (res.code !== 0) {
      j.status = 'failed';
      j.detail = `cli dispatch failed: ${res.stderr.trim().slice(0, 160) || (res.timedOut ? 'ssh timeout' : 'unknown')}`;
      log(j.id, j.detail);
    } else {
      log(j.id, 'cli job started on gimle');
    }
  });
}

function startSendJob(sessionId, text) {
  if (job && job.status === 'running') {
    return { error: 'Loki is still working on the previous message — wait for it to finish.' };
  }
  if (!/^[A-Za-z0-9_.:-]{1,160}$/.test(String(sessionId || ''))) {
    return { error: 'unexpected session id shape — refusing shell interpolation' };
  }
  const jobId = `job-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
  job = {
    id: jobId,
    sessionId,
    text,
    startedAt: Date.now(),
    status: 'running',
    detail: 'delivered to Loki — thinking',
    transport: 'api',
  };
  dispatchSend(job).catch((e) => {
    if (job !== undefined && job && job.id === jobId && job.status === 'running') {
      // unexpected dispatch error: fall back rather than hang
      job.transport = 'cli';
      job.detail = 'api dispatch error — fell back to ssh cli';
      dispatchCliJob(job);
    }
    log(jobId, 'dispatch error:', e && e.message);
  });
  return { jobId };
}

async function pollJob() {
  if (!job || job.status !== 'running' || job.transport !== 'cli') return;
  if (Date.now() - job.startedAt > JOB_TIMEOUT_MS) {
    job.status = 'timeout';
    job.detail = 'timed out after 15 minutes — check the session';
    return;
  }
  const jid = job.id;
  // Authoritative liveness: the remote hermes process itself. The exit-marker
  // watcher can die on SIGHUP when the dispatch ssh session closes, so never
  // rely on the marker alone. A transport failure is not a process exit: only
  // an explicit DEAD (or the exit marker) may complete a job; the timeout cap
  // backstops repeated ssh failures.
  const alive = await sshRun(
    `kill -0 $(cat /tmp/loki-console-${jid}.pid 2>/dev/null) 2>/dev/null && echo ALIVE || echo DEAD`,
  );
  const aliveOut = (alive.stdout || '').trim();
  if (!aliveOut.includes('ALIVE') && !aliveOut.includes('DEAD')) {
    job.detail = 'liveness check failed (ssh) — will retry';
    return;
  }
  const res = await sshRun(
    `cat /tmp/loki-console-${jid}.exit 2>/dev/null; tail -c 600 /tmp/loki-console-${jid}.out 2>/dev/null | head -c 600`,
  );
  const out = res.stdout || '';
  const exitIdx = out.indexOf('\n');
  const exitMark = out.slice(0, exitIdx === -1 ? out.length : exitIdx).trim();
  const tail = exitIdx === -1 ? '' : out.slice(exitIdx + 1);
  if (aliveOut.includes('DEAD') || exitMark === 'done') {
    job.status = 'done';
    const failed = exitMark && exitMark !== 'done' && exitMark !== '';
    job.detail = failed
      ? `turn exited ${exitMark}; check the session for the reply`
      : 'reply recorded in the session';
    sshRun(`rm -f /tmp/loki-console-${jid}.txt /tmp/loki-console-${jid}.out /tmp/loki-console-${jid}.exit /tmp/loki-console-${jid}.pid`);
    log(jid, 'job complete (process exited)');
  } else if (tail && /refusal|not a `hermes` command/i.test(tail) && !tail.includes('↻')) {
    // heuristics only; the authoritative reply lands in state.db via the state poll
    job.detail = `finished — last output: ${tail.trim().slice(0, 160)}`;
  }
}

// ── http server (localhost console API) ──────────────────────────────────────
function currentState() {
  return {
    gimleReachable: state.gimleReachable,
    lastError: state.lastError,
    apiReachable,
    apiKeyPresent: Boolean(apiKey),
    session: state.session,
    messages: state.messages,
    fetchedAt: state.fetchedAt,
    job: job ? { id: job.id, status: job.status, detail: job.detail, startedAt: job.startedAt, sessionId: job.sessionId, text: job.text, transport: job.transport } : null,
    atollConnected,
    serverTime: Math.floor(Date.now() / 1000),
  };
}

const server = http.createServer((req, res) => {
  const send = (code, obj) => {
    const body = JSON.stringify(obj);
    res.writeHead(code, {
      'Content-Type': 'application/json',
      'Access-Control-Allow-Origin': '*',
      'Cache-Control': 'no-store',
    });
    res.end(body);
  };
  if (req.method === 'OPTIONS') {
    res.writeHead(204, {
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
      'Access-Control-Allow-Headers': 'Content-Type, X-Loki-Console-Token',
    });
    return res.end();
  }
  const url = new URL(req.url, `http://127.0.0.1:${PORT}`);
  if (req.method === 'GET' && url.pathname === '/health') {
    return send(200, { ok: true, name: 'loki-console', version: 2 });
  }
  const tokenOk =
    (typeof req.headers['x-loki-console-token'] === 'string' &&
      req.headers['x-loki-console-token'] === API_TOKEN) ||
    url.searchParams.get('token') === API_TOKEN;
  if (req.method === 'GET' && url.pathname === '/state') {
    if (!tokenOk) return send(401, { ok: false, error: 'missing or bad console token' });
    return send(200, currentState());
  }
  if (req.method === 'POST' && url.pathname === '/send') {
    if (!tokenOk) return send(401, { ok: false, error: 'missing or bad console token' });
    let body = '';
    req.on('data', (c) => { body += c; if (body.length > 64 * 1024) req.destroy(); });
    req.on('end', () => {
      let parsed;
      try {
        parsed = JSON.parse(body || '{}');
      } catch {
        return send(400, { ok: false, error: 'body must be JSON {"text": "..."}' });
      }
      const text = String(parsed.text || '').trim();
      if (!text) return send(400, { ok: false, error: 'empty text' });
      if (text.length > 8000) return send(400, { ok: false, error: 'text too long (8000 char cap)' });
      if (!state.gimleReachable) return send(503, { ok: false, error: 'Gimle unreachable — cannot send' });
      // Optional explicit target (verification / future session picker);
      // default is the live current session.
      const sid = (typeof parsed.sessionId === 'string' && parsed.sessionId.trim())
        || (state.session && state.session.id);
      if (!sid) return send(409, { ok: false, error: 'no current Loki session' });
      const result = startSendJob(sid, text);
      if (result.error) return send(409, { ok: false, error: result.error });
      return send(200, { ok: true, jobId: result.jobId });
    });
    return undefined;
  }
  return send(404, { ok: false, error: 'not found' });
});

// ── atoll presentation ───────────────────────────────────────────────────────
const client = new AtollClient({ bundleIdentifier: BUNDLE_ID });

function buildHtml() {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src http://127.0.0.1:${PORT}; img-src data:; base-uri 'none'">
<style>
  :root { color-scheme: dark; }
  * { box-sizing: border-box; margin: 0; }
  body { font: 12px/1.45 -apple-system, "SF Pro Text", sans-serif; background: #0d242d; color: #e8eef1; height: 100vh; display: flex; flex-direction: column; overflow: hidden; }
  header { display: flex; align-items: center; gap: 6px; padding: 8px 12px 6px; border-bottom: 1px solid #1d3a45; flex: 0 0 auto; }
  .dot { width: 7px; height: 7px; border-radius: 50%; background: #5a6b72; flex: 0 0 auto; }
  .dot.ok { background: #34c759; } .dot.busy { background: #ff9f0a; } .dot.bad { background: #ff453a; }
  #title { font-weight: 600; font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  #meta { margin-left: auto; color: #7e9aa5; font-size: 10px; white-space: nowrap; }
  #feed { flex: 1 1 auto; overflow-y: auto; padding: 8px 12px; display: flex; flex-direction: column; gap: 8px; }
  .msg { border-left: 2px solid #27454f; padding: 2px 0 2px 8px; }
  .msg.user { border-left-color: #4fd8c4; }
  .msg .who { color: #7e9aa5; font-size: 10px; margin-bottom: 1px; }
  .msg .txt { white-space: pre-wrap; word-break: break-word; max-height: 120px; overflow: hidden; }
  #banner { flex: 0 0 auto; padding: 5px 12px; font-size: 11px; color: #ffb340; display: none; border-top: 1px solid #1d3a45; }
  #banner.err { color: #ff6b60; }
  footer { flex: 0 0 auto; display: flex; gap: 6px; padding: 8px 12px 10px; border-top: 1px solid #1d3a45; }
  #input { flex: 1 1 auto; background: #12303b; border: 1px solid #27454f; border-radius: 8px; color: #e8eef1; font: 12px -apple-system, sans-serif; padding: 6px 8px; outline: none; }
  #input:disabled { opacity: 0.5; }
  #send { flex: 0 0 auto; background: #1f6f63; border: none; border-radius: 8px; color: #eafffb; font: 600 12px -apple-system, sans-serif; padding: 6px 12px; cursor: pointer; }
  #send:disabled { opacity: 0.45; cursor: default; }
</style></head><body>
<header><span class="dot" id="dot"></span><span id="title">Loki console</span><span id="meta"></span></header>
<div id="feed"></div>
<div id="banner"></div>
<footer>
  <input id="input" type="text" placeholder="Message Loki…" autocomplete="off">
  <button id="send">Send</button>
</footer>
<script>
const API = 'http://127.0.0.1:${PORT}';
const HDR = { 'X-Loki-Console-Token': '${API_TOKEN}' };
const $ = (id) => document.getElementById(id);
let lastKey = '';
function esc(s) { const d = document.createElement('div'); d.textContent = String(s ?? ''); return d.innerHTML; }
function hhmm(ts) { try { return new Date(ts * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }); } catch { return ''; } }
function render(s) {
  const dot = $('dot'), title = $('title'), meta = $('meta'), banner = $('banner');
  const busy = s.job && s.job.status === 'running';
  dot.className = 'dot ' + (!s.gimleReachable ? 'bad' : busy ? 'busy' : 'ok');
  if (s.session) { title.textContent = s.session.title || '(untitled)'; }
  else { title.textContent = s.gimleReachable ? 'No Loki session' : 'Loki console'; }
  meta.textContent = s.session
    ? [s.session.source, s.session.model].filter(Boolean).join(' · ') + (s.apiReachable === false ? ' · api down' : '')
    : (s.gimleReachable ? '' : 'gimle unreachable');
  const msgs = (s.messages || []).map((m) =>
    '<div class="msg ' + (m.role === 'user' ? 'user' : '') + '"><div class="who">' +
    (m.role === 'user' ? 'You' : 'Loki') + ' · ' + hhmm(m.ts) + '</div><div class="txt">' + esc(m.content) + '</div></div>').join('');
  const feed = $('feed');
  feed.innerHTML = msgs || '<div class="msg"><div class="txt" style="color:#7e9aa5">No recent messages in this session.</div></div>';
  feed.scrollTop = feed.scrollHeight;
  banner.style.display = 'block';
  if (busy) { banner.className = ''; banner.textContent = '↪ delivered — Loki is thinking (real work; turns can take minutes)…'; }
  else if (s.job && s.job.status === 'failed') { banner.className = 'err'; banner.textContent = '✗ ' + (s.job.detail || 'send failed'); }
  else if (s.job && s.job.status === 'timeout') { banner.className = 'err'; banner.textContent = '⏱ ' + (s.job.detail || 'timed out'); }
  else if (!s.gimleReachable) { banner.className = 'err'; banner.textContent = '⚠ gimle unreachable — showing last known state'; }
  else { banner.style.display = 'none'; }
  $('input').disabled = busy || !s.gimleReachable || !s.session;
  $('send').disabled = $('input').disabled;
}
async function tick() {
  try {
    const s = await (await fetch(API + '/state', { headers: HDR })).json();
    const key = JSON.stringify([s.session && s.session.id, s.messages && s.messages.length, s.messages && s.messages[s.messages.length - 1], s.job && s.job.id, s.job && s.job.status, s.gimleReachable, s.apiReachable]);
    if (key !== lastKey) { lastKey = key; render(s); }
  } catch { /* sidecar restarting; keep last render */ }
}
async function send() {
  const input = $('input');
  const text = input.value.trim();
  if (!text) return;
  $('send').disabled = true;
  try {
    const r = await fetch(API + '/send', { method: 'POST', headers: Object.assign({ 'Content-Type': 'application/json' }, HDR), body: JSON.stringify({ text }) });
    const j = await r.json();
    if (!j.ok) { $('banner').style.display = 'block'; $('banner').className = 'err'; $('banner').textContent = '✗ ' + (j.error || 'send failed'); }
    else { input.value = ''; }
  } catch (e) { $('banner').style.display = 'block'; $('banner').className = 'err'; $('banner').textContent = '✗ sidecar unreachable'; }
  tick();
}
$('send').addEventListener('click', send);
$('input').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); send(); } });
setInterval(tick, 2000); tick();
</script></body></html>`;
}

function buildExperience() {
  return createNotchExperience({
    id: EXPERIENCE_ID,
    priority: AtollLiveActivityPriority.High,
    accentColor: createColor(0.31, 0.85, 0.77, 1),
    metadata: { source: 'loki-console', target: SSH_HOST },
    tab: {
      title: 'Loki',
      iconSymbolName: 'bubble.left.and.bubble.right',
      preferredHeight: 320, // was 360 — oversized panel clipped the composer
      sections: [],
      allowWebInteraction: true,
      contentLayout: 'contentOnly',
      webContent: {
        html: buildHtml(),
        preferredHeight: 300, // was 340 — 340 overflowed the expanded notch and cut off the composer
        isTransparent: false,
        allowLocalhostRequests: true,
        allowRemoteRequests: false,
      },
    },
  });
}

async function present() {
  try {
    await client.presentNotchExperience(buildExperience());
    log('presented loki-console tab');
  } catch (e) {
    log('present failed:', e && e.message);
  }
}

function buildActivity() {
  const s = state.session;
  return createLiveActivity({
    id: ACTIVITY_ID,
    title: 'Loki',
    subtitle: s ? (s.title || '(untitled)') : 'connecting\u2026',
    leadingIcon: symbolIcon('bubble.left.and.bubble.right', 20),
    priority: AtollLiveActivityPriority.High,
    accentColor: createColor(0.31, 0.85, 0.77, 1),
    // Ride the music wing when Spotifast plays so the closed notch keeps the
    // Loki indicator visible instead of compressing it (matches hermes-atoll).
    allowsMusicCoexistence: true,
  });
}

let activityPresented = false;

async function presentActivity() {
  const desc = buildActivity();
  if (activityPresented) {
    try {
      await client.updateLiveActivity(desc);
      log('updated loki-console activity');
      return;
    } catch (e) {
      // Activity lost (e.g. Atoll restart) — fall through to a fresh present.
    }
  }
  try {
    await client.presentLiveActivity(desc);
    activityPresented = true;
    log('presented loki-console activity');
  } catch (e) {
    log('activity present failed:', e && e.message);
  }
}

client.on('connected', async () => {
  atollConnected = true;
  log('connected to Atoll');
  try {
    const ok = await client.requestAuthorization();
    log('authorized:', ok);
    await present();
    await presentActivity();
  } catch (e) {
    log('post-connect error:', e && e.message);
  }
});
client.on('disconnected', () => { atollConnected = false; log('disconnected from Atoll'); });
client.on('error', (e) => log('client error:', e && e.message));

// ── main ─────────────────────────────────────────────────────────────────────
server.listen(PORT, '127.0.0.1', () => log(`loki-console http on 127.0.0.1:${PORT}`));
setInterval(() => { pollState().catch((e) => log('poll error:', e && e.message)); }, POLL_MS);
setInterval(() => { pollJob().catch((e) => log('job poll error:', e && e.message)); }, JOB_POLL_MS);
setInterval(() => { ensureApi().catch(() => {}); }, API_CYCLE_MS);
setInterval(() => { if (atollConnected) { present(); presentActivity(); } }, REPRESHENT_MS);
// reconnect watchdog (the SDK gives up after a few attempts)
setInterval(() => {
  if (!atollConnected) {
    client.connect().catch((e) => log('watchdog connect failed:', e && e.message));
  }
}, 15000);

pollState().catch(() => {});
// Establish the API forward after the first state poll has the ControlMaster up.
setTimeout(() => { ensureApi().then(() => log(`gateway api reachable: ${apiReachable}`)).catch(() => {}); }, 3000);
client.connect().catch((e) => log('initial connect failed:', e && e.message));