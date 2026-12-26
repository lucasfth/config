# Gimle Qwen

Gimle's private optional inference endpoint is `http://127.0.0.1:18789/v1`. It serves **Qwen4 35B-A3B, native 4-bit MLX with the RadixArk DFlash2 draft**, through Splash 1.9.2 (1.7.6 → 1.9.1 on 2026-12-23 after a single-stream A/B → 1.9.2 on 2026-12-26; the 1.7.6 and 1.9.1 release directories are retained for rollback). It is not a public or multi-tenant service. Neither Huginn's default provider/model nor Loki's Mimer default changes.

## Serving contract

| Setting | Value |
| --- | --- |
| Announced model | `qwen4-35b-a3b` |
| Accepted compatibility IDs | `default_model`, `qwen3.5-9b-4bit` (both serve Qwen4; neither switches models) |
| Context | 262,144 tokens, including output |
| Concurrency | Two active requests, not two model workers |
| Memory and cache | Splash `--max-memory 34G` planner budget, not an OS hard cap; disk cache disabled |
| Access | Loopback; existing bearer key required for `GET /health`, `GET /v1/models`, and `POST /v1/chat/completions`. No other routes are served. |

Text only. Leave room for output and client token-estimation margins. The Gimle frontend allows one completion per request, caps output at 16,384 tokens (raised from 4,096 on 2026-12-17), and rejects request-side model, draft, adapter and template overrides. Message fields use the legacy allowlist; fields inside tool calls and tool schemas are parsed by Splash. Stock Splash 1.9.2 alone does not enforce the Gimle route and request contract. Do not expose its unwrapped server.

## Optional Pi and Loki clients

- **Huginn (Pi):** In a fresh session select `gimle/qwen4-35b-a3b`. The configured Gimle loopback route advertises 262,144 tokens on either host. The server still accepts the old Qwen3.5 ID for older clients, but Huginn no longer lists it.
- **Loki (Hermes):** From the updated checkout, run `scripts/gimle-qwen-loki` on Gimle or `scripts/gimle-qwen-loki --client` on the MacBook Pro using Python with PyYAML. Select `qwen4-35b-a3b` under `gimle-qwen`. The helper updates only that optional provider in `~/.hermes/config.yaml`, sets its window to 262,144 tokens, and keeps a prior-bytes backup (on the private runtime on Gimle, next to the config in client mode). Hermes reads the existing private key through `key_cmd`; the generated provider does not embed it. Credential resolution from a generated fixture was verified with Hermes 0.23.6. No default changes.
- **MacBook Pro:** Both clients reuse the existing `dk.huginn.gimle-qwen-tunnel` and private client descriptor at `~/.local/share/gimle-qwen/client.json`. No Splash install, new bind, credential transfer, or tunnel setup is part of this update. The helper requires an existing default Hermes config and refuses an unexpected descriptor or custom-provider layout.

## Gimle-only provisioning

[`nix/common/gimle-qwen.nix`](../../nix/common/gimle-qwen.nix) owns `dk.gimle.qwen` and points it at the store-backed `splash-serve.sh`. This keeps the next approved rebuild from restoring the old gateway. The generated job preserves the login-domain `RunAtLoad=true`, `KeepAlive=false`, 60-second throttle, main-volume preparation marker and Python 3.12 readiness checks used by the deployed cutover. The 3.12 venv is only a boot prerequisite; Splash uses its bundled Python. This is not unattended-boot qualification.

Provision explicitly on **Gimle only**, outside Nix and before activation. Do not overwrite assets used by a running service. A prepared tree already in place can be reused after verifying the pins and links. On a fresh setup, create private `home` and `data` directories beneath `$HOME/loki-data/gimle-qwen/splash` (mode 0700):

| Asset | Pin | Directory under `splash/` |
| --- | --- | --- |
| [Splash Apple Silicon / macOS 26 tarball](https://github.com/incoai/splash/releases/download/1.9.2/splash-1.9.2-arm64-macos26.tar.gz) | SHA-256 `1fd96f5e4d5b213935544f7e42aefe32bd24be57c0cc1a780292638e532b419c` | `splash-1.9.2-arm64-macos26/` |
| [Native MLX target](https://huggingface.co/mlx-community/Qwen4-35B-A3B-4bit/tree/8f55c0174eea7d6ee46ccaefdc1b59b219800209) | `mlx-community/Qwen4-35B-A3B-4bit` @ `8f55c0174eea7d6ee46ccaefdc1b59b219800209` | `mlx/` |
| [DFlash2 draft](https://huggingface.co/RadixArk/Qwen4-35B-A3B-Dflash2/tree/162f0a55c9d0649a91eaf7d4514df15f6c5c95c8) | `RadixArk/Qwen4-35B-A3B-Dflash2` @ `162f0a55c9d0649a91eaf7d4514df15f6c5c95c8` | `draft/` |

Verify the archive before extraction. Download the target config, tokenizer/template and all seven safetensors shards plus their index at the exact revision. Compare each download with the pinned Hub tree (LFS SHA-256 or Git blob ID). The draft needs `config.json` (SHA-256 `62812584d0cb5a1824a8141d7996cd546a97df952fe785a8e6e0c07e96a0801f`) and `model.safetensors` (SHA-256 `50dd263ecee4e8e8ec26c1a7c3d3b9630450305483c35cad2f4b60cb7ad3dc9d`). There is no GGUF dependency.

After verification, prepare the local text-only assembly in its final private location. Run this only for an unprovisioned tree, with no Splash service using that tree:

```sh
umask 077
splash="$HOME/loki-data/gimle-qwen/splash"
cd "$splash/splash-1.9.2-arm64-macos26" || exit 1
prepared=$(env -i HOME="$splash/home" TMPDIR="$splash" PATH=/usr/bin:/bin \
  SPLASH_DATA_DIR="$splash/data" HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 \
  ./python/bin/python3 - "$splash" <<'PY'
import sys
from pathlib import Path
from install.local import prepare_local_model

root = Path(sys.argv[1])
print(prepare_local_model(root / 'mlx', root / 'draft', language_only=True))
PY
) || exit 1
[ -f "$prepared/model.json" ] || exit 1
(set -C; printf '%s\n' "$prepared" > "$splash/prepared-model")
```

`prepared-model` contains the absolute path of the assembly beneath `data/models/.resolved/`. Splash's manifest links to the weights and records their sizes and timestamps; re-prepare after moving or replacing files, not by copying the resolved directory. The launcher checks those links and metadata without rehashing all the weights at login. Missing runtime, assembly or valid existing mode-0600 `api-key` in the parent directory prevents startup. No downloads or fallback to the old gateway. The bearer key stays private; it is not in the plist, command arguments, or Nix store. Do not copy private runtime state or credentials into the repository.

## Verification and operations

- The deployed cutover reached text-only 256K readiness on two launches in the Gimle login domain. The deployed cutover checker covered authentication, both compatibility IDs, parallel short requests, and a tool call. That is not quality or reliability proof at 262,144 input tokens, two simultaneous maximum-context prompts, or 512K; those are not qualified here.
- Run `nix build --no-link .#darwinConfigurations.gimle.system` before an approved service update. Inspect the built `dk.gimle.qwen.plist`. Its logs are `~/Library/Logs/gimle-qwen.log` and `~/Library/Logs/gimle-qwen-error.log`; launchd can open them before the private volume mounts. `splash/service.log` is from the prior manual cutover, not the generated job.
- After approved activation on Gimle, verify the loaded job and loopback listener, then check authenticated `/v1/models` for ID `qwen4-35b-a3b` and `context_length: 262144`, confirm 401 without auth, and smoke a short completion. A build or isolated smoke is not activation evidence.
- Isolated acceptance on port 18891: `configs/pi/integration-gimle.mjs` verifies native Pi streamed tool-result continuation and HTTP rejections. `configs/gimle-qwen/accept_splash_hermes.py` verifies two successful streamed turn requests and a matching tool-call/result ID through Hermes 0.23.6 `AIAgent`. Run these only with disposable profiles and a synthetic mode-0600 fixture key. This checks the client engines, not the Loki gateway or the MacBook's real tunnel.
- Preserve the immediately preceding working **Splash** plist and private assets for rollback. Do not restore an older gateway plist unless its runtime and weights are independently known to be available. The retained `llama-swap` helper, registry, snapshots and gateway code are legacy recovery material; `llama-swap` does not switch Splash. Do not use the historical `scripts/gimle-qwen-install` to provision this service. No Mimer or Loki gateway rollback is required for a Splash-only change.

The legacy gateway's opt-in `qwen4-35b-a3b-q5` profile requires both pinned GGUF shards provisioned under its model directory. It does not change the default or the Splash service. The shard checks and worker arguments are covered by fixtures; inference, memory headroom, and 256K serving are not qualified for this profile.
