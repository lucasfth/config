# Atoll — smart notch integration

Atoll (Ebullioscopic/Atoll, GPL-3.0) replaces Boring Notch as the notch app on
lucas-macbook-pro. It is declared as the `atoll` cask from homebrew-cask core
(notarized Developer ID, Sparkle auto-updates) and excluded on gimle. Boring
Notch came out of the declarations on 2026-12-16; it uninstalls at the next
activation (`brew bundle cleanup`).

## Integrations

### Hermes (Loki)

- Plugin `hermes-atoll` (himanusia/hermes-notch-plugin, ISC) lives in
  `~/.hermes/plugins/hermes-atoll` and is enabled in `~/.hermes/config.yaml`.
- It reads `~/.hermes/state.db` read-only and presents session/turn status in
  Atoll over Atoll's loopback JSON-RPC (`ws://127.0.0.1:9020`).
- The monitor starts automatically with Hermes sessions (`on_session_start`);
  manage it with `hermes notch status|start|stop|restart`. Log:
  `~/.hermes/logs/notch/hermes-atoll.log`.
- `fswatch` (declared in `nix/darwin/homebrew/brews.nix`) makes state watching
  event-driven; without it the monitor falls back to polling every 15–60 s.

### Spotify (Spotifast)

- Atoll's media source is `mediaController = "Now Playing"` in
  `com.Ebullioscopic.Atoll` defaults — the generic system now-playing source
  that picks up Spotifast, the same mechanism Boring Notch used. No per-app
  Spotify controller is required.

### DisplayLink (external monitors)

`showRecordingIndicator = false` in `com.Ebullioscopic.Atoll` defaults. DisplayLink
Manager captures the screen continuously to drive two external QHD monitors;
Atoll's `CGSIsScreenWatcherPresent()` detection treats that ambient capture as
screen recording — the notch shows a recording badge and the recording HUD
hijacks the notch expansion (stop-button UI), so normal features are unusable.
Atoll cannot distinguish it from a real recording (system-wide flag; DisplayLink
is not a frontmost sharing app), so hiding the indicator is the fix. Trade-off:
real recordings (QuickTime/OBS) get no notch indicator either. The macOS
"DisplayLink Manager is capturing your screen" notification and the menu-bar
pill/dot are inherent to DisplayLink and unaffected by this setting.

## Managing Hermes plugins on the nix-packaged agent

The nix hermes-agent store ships no `uv.lock`, so plugin install/enable through
a bare env CLI is refused by PM. Use the packaged wrapper, which carries the
install stamp (`share/hermes-agent/install-stamp.json`) that switches PM to its
nix admission path:

```sh
# Locate the wrapper: the hermes-agent store path that has an install stamp.
for d in /nix/store/*-hermes-agent-0.0.0; do
  [ -f "$d/share/hermes-agent/install-stamp.json" ] && echo "$d/bin/hermes"
done

"$WRAPPER/bin/hermes" plugins install himanusia/hermes-notch-plugin --enable
"$WRAPPER/bin/hermes" plugins enable <plugin-key>
```

There is no `hermes` on PATH; Hermes Desktop pins its own copy via
`HERMES_DESKTOP_HERMES`. The wrapper store path changes with every hermes-agent
rebuild — re-run the locator after activation. Node dependencies declared by a
plugin (`package.json`) are skipped by the installer; run `npm install` inside
the plugin directory afterwards.

## Loki Console extension (notch ↔ Gimle Loki)

`extensions/loki-console/` is the working extension: it shows the current
(non-cron) Loki session from Gimle's `~/loki-data/live/hermes/state.db` in a
notch tab and sends messages back through the Gimle gateway's HTTP session API.

- **Read path:** SSH (`gimle`) + `sqlite3 -readonly` polling every 4 s —
  read-only, never creates turns.
- **Send path:** POST to the sidecar's localhost API → the gateway's own
  session REST API (`POST /api/sessions/{id}/chat`, one synchronous turn)
  over an SSH-forwarded loopback `127.0.0.1:18642` → Gimle `127.0.0.1:8642`,
  bearer `API_SERVER_KEY` fetched from Gimle's `~/.hermes/.env` at startup
  (held in memory, never logged). One turn at a time; a client-side timeout
  reports "may still complete" and never double-sends. If the API is
  unreachable (e.g. the documented silent socket death), sends fall back to
  the detached `hermes -r <id> chat -Q -q` CLI job over SSH (15-minute cap,
  liveness re-checked on transport errors). `/send` accepts an optional
  `sessionId` override (verification, future session pickers); the default
  target is the live current session.
- **Security:** the sidecar binds 127.0.0.1:39291. `/state` and `/send`
  require a per-startup token (logged once; override `LOKI_CONSOLE_TOKEN`)
  that exists only in the presented webview HTML, so a localhost website
  cannot read session state or inject prompts. `/health` stays open.
- **Install:** `npm install` in the extension directory; copy
  `dk.loki-console.plist` to `~/Library/LaunchAgents/`; `launchctl bootstrap
  gui/$(id -u) ~/Library/LaunchAgents/dk.loki-console.plist`. Logs:
  `~/.hermes/logs/notch/loki-console.{log,error.log}`.
- **Known boundaries:** the SSH fallback path can stall behind a desktop
  lease on a session the Desktop is actively using (observed 2026-12-16);
  the HTTP path goes through the gateway like Desktop/Conduit and spawns no
  CLI. A sidecar restart loses in-memory job state — the reply still lands
  in the session and appears via the state poll.

## Adding extensions

Atoll extensions are scripts. Two supported routes:

1. **Node + `@ebullioscopic/atoll-js`** (the route hermes-atoll uses): connect
   to `ws://127.0.0.1:9020`, request authorization, then
   `presentLiveActivity` / `presentNotchExperience` (rich web content is
   supported via `buildWebViewHTML`, `createWebViewContentFromSource/URL`).
   [`examples/hello-extension.js`](examples/hello-extension.js) is a working
   minimal extension. The full reference implementation is
   `~/.hermes/plugins/hermes-atoll/plugins/hermes-monitor.js`.
2. **Swift + AtollExtensionKit** (Ebullioscopic/AtollExtensionKit, LGPL, an SPM
   package): for standalone apps presenting live activities and lock-screen
   widgets; sample apps live in that repository.

## Verification (2026-12-16)

- `atoll` cask installed; Atoll running; RPC 9020 reachable;
  `mediaController = "Now Playing"`.
- `hermes-atoll` enabled; monitor running under fswatch; a one-shot Hermes
  session was presented in the notch (log: `PULSE - 1 finished` →
  `presented activity` → `updated experience`).
- `examples/hello-extension.js` presented and dismissed over RPC.
- Boring Notch quit; declarations switched. Activation (`nrs`) still pending.
- `loki-console` extension: tab presented; state tracks the live Gimle
  session; the send loop was verified with one labeled smoke message into
  "V5 Improvements" (Loki replied "ok"). After the review fixes the token
  gate was verified (401 without token on `/state` and `/send`; preflight
  allows the token header); no further messages were sent to live sessions.
- The send path was re-platformed to the gateway's HTTP session API and
  verified end-to-end on a throwaway `api_` session in under 5 s (reply
  preview in the job banner); the SSH+CLI path remains the fallback.