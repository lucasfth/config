# Tests

This directory contains focused regression checks for repository scripts and
Nix configuration. They are not a single uniform test suite; inspect each
script's setup and prerequisites before running it. Tests may require Nix,
macOS-specific tools, or temporary local services/mocks.

- `muninn-refresh.py` exercises refresh, rollback, trust, local-edit refusal,
  and interrupted-run behavior using isolated temporary repositories.
- `configs/nook/`: `go test ./...` checks that the stdio bridge relays Muninn tool discovery and calls without touching the live vault.
- `gyroflow-install.py` checks isolated first/repeat installs, upgrades without
  old store sources, backups, signature/running/unmanaged refusal and rollback
  after marker failure. It mocks macOS tools, never touches the live plugin path.
- `asciify-ofx.py` checks checksum/unmanaged/symlink/running refusal and launch
  environment/argv policy. Add `--archive /path/to/asciify-ofx-macos-universal-v1.0.6.zip`
  on macOS for real offline checksum, signature, notarization, staging, repeat
  install, modified-bundle refusal, failure cleanup and uninstall checks in a
  temporary HOME (process guard mocked only for those isolated fixtures).
  It never launches Resolve; mock launch assertions are not host-discovery proof.
- `resolve-studio.py` checks Studio/free metadata and downgrade refusal.
  `resolve-activation.py` evaluates both real Darwin module branches and tests
  Resolve-open deferral versus closed installation with isolated command stubs.
- `corridorkey-bridge.py` checks input size/colour/frame metadata and path/profile
  refusal, single-clip selection, cutout-only import and failure propagation.
  `corridorkey-menu.py` checks orchestration, project-change refusal and restoring
  the previous bin. These isolated mocks do not prove live menu/render acceptance.
- Native CorridorKey: `corridorkey-ofx-install.py` covers read-only staging,
  idempotence, backups/rollback and signature/running/unmanaged refusal without
  touching live OFX paths. `corridorkey-ofx-worker.py` checks headers and the
  uint16 BGRA-to-host pixel boundary (requires the private runtime venv).
  `corridorkey-ofx-inference.py --fixture-root /path/to/fixture-root` runs the real
  persistent model and compares four frames; fixtures/models are not bundled.
  `corridorkey-ofx-host.cpp` dynamically loads the built OFX binary and checks
  adapter-to-worker consistency against frame-0 batch reference, both row strides,
  image release and unsupported-property/size/scale errors. This is not Resolve
  acceptance. `corridorkey-ofx-stdout-cache.py`, `corridorkey-ofx-kill.py`, and the
  transport/failure/sigpipe C++ tests cover logging isolation, cache count and
  child failure/cancellation outside Resolve. See the [native guide](../configs/davinci-resolve/native/README.md).
  `corridorkey-temporal.py` covers four-frame scheduling/bounds/protocol and bundling.
  `corridorkey-temporal-transport.cpp` uses the isolated temporal echo worker.
  `corridorkey-temporal-host.cpp BINARY FRAME_DIR REFERENCE_DIR` checks real requests
  against separate upstream single-window references; synthetic no-reference mode
  requires an echo-worker bundle, not production MLX. The opt-in
  `corridorkey-temporal-inference.py --models ROOT --frames FOUR_PNG_DIR --reference CUTOUT_DIR`
  checks real v3 worker pixels and out-of-order determinism, not whole-clip equivalence.
  `corridorkey-single-setup.py` and `corridorkey-matte-menu.py` test the automatic
  wrapper text/menu and stateful mock rollback; these do not qualify the UI alone.
- `sioyek-install.py` tests read-only app upgrades, retained backups, copy/final
  move rollback and dry-run preservation in temporary fixtures, never /Applications.
- `spotifast-config.py` checks isolated appearance restoration, fresh profiles,
  repeat application, preservation of unrelated state, and refusal while running
  or when local settings are invalid. Run with `python3 tests/spotifast-config.py`.
- `sigyn-screen.sh` and `sigyn-vnc.sh` exercise the Sigyn helpers with mock
  commands and temporary credentials.
- `sigyn-chat.py` exercises the experimental chat helper's prompt/response bounds,
  privacy errors, fixed SSH commands, bounded stream capture, receipts, timeouts
  and cancellation cleanup with local subprocess fixtures. Run
  `python3 tests/sigyn-chat.py`; it never opens SSH or runs inference. It does not
  prove installed agent access, device guards under load, or public-service safety.
- `nix-health.sh` checks the Nix health helper.
- `rebuild.zsh` checks macOS/Linux rebuild command selection, strict shell reload, and failure propagation without invoking real sudo or activating a system. It sources `interactive.zsh` directly; it does not cover generated `.zshrc` startup ordering or prove that a deployed shell has loaded the fix.
- `herdr-host-summary.sh` checks summary ownership plus isolated concurrent collector starts, stop/restart, per-socket locks and unrelated-PID safety. It launches only its own temporary collectors, not a Herdr server or GUI client.
- `fleet-shell.py` exercises isolated installation, repeated preservation,
  private backups, approved/unapproved startup symlinks, actual launchers and
  plain-SSH identity, canonical commands/OMZ alias parity and reloadable Nix startup
  hooks, including minimal installation without awk or gzip. Local Nix, Zsh and
  the checksum-pinned OMZ archive/cache are required; remotes need no Nix.
  Run with `python3 tests/fleet-shell.py`; it never touches a live remote host.
- `nix-recovery-config.sh` and `setup-efficiency.sh` inspect evaluated Nix
  configuration and activation settings.
- `gimle-config.py` evaluates the Mac mini identity, host-isolation boundaries and retained MacBook integrations. Run with `python3 tests/gimle-config.py`; it does not activate either host.
- `loki-service-run.py` checks native service gates and safe auxiliary commands.
  `gimle-auxiliary-activate.py` checks managed-link readability and rollback refusal.
- `gimle-boot-launch.py` tests delayed/missing Nix runtime execution using evaluated
  `GIMLE_BOOT_JOBS` JSON; `gimle-boot-recover.py` checks scoped plist rewriting and
  dry-run preservation. Export jobs with `nix eval --json
  '.#darwinConfigurations.gimle.config.launchd.daemons' --apply
  'jobs: builtins.mapAttrs (_: job: job.serviceConfig) jobs' > /tmp/gimle-boot-jobs.json`,
  then set `GIMLE_BOOT_JOBS=/tmp/gimle-boot-jobs.json` when running these tests.
  `gimle-login-start.py` checks lock-before-app ordering without locking the host;
  `loki-dashboard-run.py` checks encrypted-home and account gates.
  `gimle-next-boot-install.py` requires `GIMLE_NEXT_BOOT_PAYLOAD` containing the two
  reviewed, embedded-runner plist dictionaries (omit null Nix option fields).
  Its tests otherwise skip; no test installs or reloads a live job.
- `configs/cli-proxy-capture/`: `go test -race ./... -count=1` and `go vet ./...`
  exercise capture, scrub, spool and archive fixtures. The pinned upstream build
  helper separately compiles/tests the actual Gin integration; see its README.
- `loki-readcode-transport.py` checks the fixed vault-only vendor path under isolated
  Python, missing-dependency refusal, and Company-worker isolation.
  `loki-readcode-vendor.py` checks exact versions/RECORD hashes and refuses overwrite.
- `gimle-adoption-activate.py` and `gimle-adoption-failures.py` check permanent
  retirement of the consumed adoption apply path and read-only consistency guards.
  `gimle-etc-repair.py` checks the exact two-link repair and owned-link rollback.
  `gimle-tts-activate.py` checks operator gates and profile-before-activation ordering.
  These tests never activate a host.
- `configs/pi/`: run `npm run typecheck`, `npm test` and `npm run verify:integration` there. These retain isolated loopback provider, RPC, normal-shell PTY and renderer checks. `pi update` runs them before reporting success; they do not prove live Freyr/Muninn/Herdr integrations.

Run an individual script from the repository root, for example:

```sh
python3 tests/muninn-refresh.py
bash tests/sigyn-screen.sh
bash tests/sigyn-vnc.sh
zsh tests/rebuild.zsh
```

Some checks require a working flake evaluation and are tied to the current host
or macOS. Follow each script's prerequisites; these tests do not activate a
configuration or replace operational verification of a deployed system.