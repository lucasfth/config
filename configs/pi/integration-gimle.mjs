// Opt-in acceptance against an isolated Splash listener. Never uses the live service.
import assert from 'node:assert/strict';
import { randomUUID } from 'node:crypto';
import { mkdtemp, readFile, writeFile, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { Type } from '@sinclair/typebox';
import { streamSimple } from './node_modules/@earendil-works/pi-ai/dist/api/openai-completions.js';
import { createAgentSession, DefaultResourceLoader, SessionManager, ModelRuntime } from '@earendil-works/pi-coding-agent';
import { prepareRuntime } from './runtime.mjs';

const baseUrl = 'http://127.0.0.1:18891/v1';
assert.equal(process.env.GIMLE_QWEN_BASE_URL, baseUrl, 'Use the isolated Splash listener');
assert.ok(process.env.GIMLE_QWEN_KEY_FILE, 'Set the isolated fixture key path explicitly');
const dir = await mkdtemp(path.join(os.tmpdir(), 'pi-gimle-acceptance-'));
try {
  await prepareRuntime({ agentDir: dir, env: { ...process.env, NEO_PROXY_URL: process.env.NEO_PROXY_URL || 'http://127.0.0.1:1/v1' } });
  const settings = JSON.parse(await readFile(path.join(dir, 'settings.json'), 'utf8'));
  Object.assign(settings, { extensions: [], packages: [], skills: [], prompts: [], compaction: { enabled: false } });
  await writeFile(path.join(dir, 'settings.json'), JSON.stringify(settings));
  await writeFile(path.join(dir, 'mcp.json'), '{"mcpServers":{}}');
  const runtime = await ModelRuntime.create({ modelsPath: path.join(dir, 'models.json'), authPath: path.join(dir, 'auth.json') });
  const modelId = process.env.GIMLE_QWEN_TEST_MODEL || 'qwen4-35b-a3b';
  assert.ok(['qwen3.5-9b-4bit', 'qwen4-35b-a3b'].includes(modelId));
  const model = runtime.getModel('gimle', modelId);
  assert.ok(model, 'Native model registry loads Gimle');
  assert.equal(model.baseUrl, baseUrl);
  assert.equal(model.contextWindow, 262144);
  const auth = await runtime.getAuth(model);
  assert.ok(auth?.auth.apiKey);
  const options = { apiKey: auth.auth.apiKey, maxTokens: 256,
    signal: AbortSignal.timeout(180000), temperature: 0 };
  const tool = { name: 'gimle_probe', description: 'Return a synthetic test receipt without side effects.', parameters: Type.Object({ value: Type.String() }) };
  const messages = [
    { role: 'system', content: 'Follow the user instructions. Use only the supplied synthetic tool.', toolsAdded: [tool], timestamp: 0 },
    { role: 'user', content: [{ type: 'text', text: 'Call gimle_probe once with value VERIFIED, then reply with the exact returned receipt.' }], timestamp: Date.now() },
  ];
  let textEvents = 0;
  const firstStream = streamSimple(model, { messages }, options);
  for await (const event of firstStream) if (event.type.endsWith('delta')) textEvents++;
  const first = await firstStream.result();
  assert.equal(first.stopReason, 'toolUse', first.errorMessage);
  const call = first.content.find(p => p.type === 'toolCall');
  assert.equal(call?.name, 'gimle_probe');
  assert.equal(call.arguments.value, 'VERIFIED');
  const receipt = randomUUID();
  messages.push(first, { role: 'toolResult', toolCallId: call.id, toolName: call.name, content: [{ type: 'text', text: receipt }], isError: false, timestamp: Date.now() });
  const final = await streamSimple(model, { messages }, options).result();
  assert.equal(final.stopReason, 'stop', final.errorMessage);
  assert.ok(final.content.some(p => p.type === 'text' && p.text.includes(receipt)));
  assert.ok(textEvents > 0, 'Received actual streamed deltas');
  const payload = { model: modelId, messages: [{ role: 'user', content: 'Say OK' }], max_tokens: 8 };
  const probe = (route, key, body) => fetch(baseUrl + route, {
    method: body === undefined ? 'GET' : 'POST',
    headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(10000),
  });
  const denied = await probe('/chat/completions', 'invalid-test-key', payload);
  assert.equal(denied.status, 401);
  await denied.body.cancel();
  const rejected = {};
  for (const [field, value] of Object.entries({ adapters: ['/tmp/untrusted'], draft_model: 'remote/model',
    chat_template: 'fixture', chat_template_kwargs: {}, max_completion_tokens: 8, max_tokens: 5000, n: 2,
    messages: [{ ...payload.messages[0], unexpected_fixture_field: true }] })) {
    const response = await probe('/chat/completions', auth.auth.apiKey, { ...payload, [field]: value });
    assert.equal(response.status, 400, `Unsafe ${field} must return HTTP 400`);
    rejected[field] = response.status;
    await response.body.cancel();
  }
  const unlisted = await probe('/responses', auth.auth.apiKey, payload);
  assert.equal(unlisted.status, 404);
  await unlisted.body.cancel();
  const calls = [];
  const nativeReceipt = randomUUID();
  const resourceLoader = new DefaultResourceLoader({ cwd: dir, agentDir: dir, noExtensions: true, noSkills: true,
    noPromptTemplates: true, noThemes: true, agentsFilesOverride: () => ({ agentsFiles: [] }) });
  await resourceLoader.reload();
  const { session } = await createAgentSession({ cwd: dir, agentDir: dir, modelRuntime: runtime, model, resourceLoader,
    thinkingLevel: 'off', tools: [tool.name], sessionManager: SessionManager.inMemory(),
    customTools: [{ ...tool, label: 'Synthetic probe', execute: async (_id, params) => {
      calls.push(params);
      return { content: [{ type: 'text', text: nativeReceipt }], details: {} };
    } }] });
  let sessionDeltas = 0;
  const unsubscribe = session.subscribe(event => {
    if (event.type === 'message_update' && event.assistantMessageEvent?.type === 'text_delta') sessionDeltas++;
  });
  const timer = setTimeout(() => session.abort(), 120000);
  try {
    await session.prompt('Call gimle_probe once with value VERIFIED. Then reply with the exact returned receipt.');
    assert.deepEqual(calls, [{ value: 'VERIFIED' }]);
    assert.ok(session.getLastAssistantText()?.includes(nativeReceipt), 'Session did not use the tool result');
    assert.ok(sessionDeltas > 0, 'Session produced no text deltas');
  } finally { clearTimeout(timer); unsubscribe(); session.dispose(); }
  console.log(JSON.stringify({ provider: 'gimle', model: modelId, streamedDeltas: textEvents, sessionDeltas,
    tool: call.name, toolResultContinuation: true, nativeSession: true, unauthorizedStatus: denied.status, rejected, unlisted: unlisted.status }));
} finally { await rm(dir, { recursive: true, force: true }); }
