#!/bin/sh
set -eu
umask 077
export LC_ALL=C

fail() { printf 'Gimle Qwen: %s\n' "$1" >&2; exit 78; }
: "${GIMLE_QWEN_ROOT:?}"
root="$GIMLE_QWEN_ROOT/splash"
release="$root/splash-1.7.6-arm64-macos26"
port=${2:-18789}
case "$port" in 18789|18891) ;; *) fail 'invalid listener port' ;; esac

[ -x "$release/python/bin/python3" ] && [ -x "$release/engine/splash" ] \
  && [ -f "$release/server/server.py" ] || fail 'provision the pinned Splash 1.7.6 release'
[ -d "$root/home" ] && [ -d "$root/data" ] || fail 'Splash home or data directory is missing'
target=$(/bin/cat "$root/prepared-model") || fail 'provision the prepared Splash model'
case "$target" in
  "$root/data/models/.resolved/"*) ;;
  *) fail 'prepared-model must name a local Splash assembly' ;;
esac
[ -f "$target/model.json" ] || fail 'prepared Splash model is missing'

key_file="$GIMLE_QWEN_ROOT/api-key"
[ ! -L "$key_file" ] && [ -f "$key_file" ] && [ -O "$key_file" ] \
  && [ "$(/usr/bin/stat -f '%Lp' "$key_file")" = 600 ] || fail 'API key must be an owned mode-0600 file'
key=$(/bin/cat "$key_file") || fail 'cannot read API key'
case "$key" in *[![:graph:]]*) fail 'invalid API key' ;; esac
[ "${#key}" -ge 32 ] || fail 'invalid API key'

# Preserve the deployed sandbox. The only TCP listener is loopback;
# model assets are local, and all writable state stays in the private Splash tree.
profile='(version 1)
(allow default)
(deny network-outbound)
(deny network-inbound)
(allow network-bind network-inbound (local ip (param "LISTENER")))
(allow network* (local unix-socket (subpath (param "SPLASH_ROOT"))))
(deny file-write*)
(allow file-write* (subpath (param "SPLASH_ROOT")))
(deny file-read* (subpath (param "USER_HOME")))
(allow file-read-metadata)
(allow file-read* (subpath (param "SPLASH_ROOT")))'

frontend=${1:-}
[ -f "$frontend" ] || fail 'Gimle HTTP frontend is missing'
cd "$release"
# Hand off the key on a private fd, not in command arguments or the plist.
exec /usr/bin/env -i PATH=/usr/bin:/bin /usr/bin/sandbox-exec \
  -D "LISTENER=localhost:$port" -D "SPLASH_ROOT=$root" -D "USER_HOME=$HOME" -p "$profile" \
  /usr/bin/env HOME="$root/home" TMPDIR="$root" SPLASH_DATA_DIR="$root/data" \
  HF_HUB_OFFLINE=1 PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 /bin/sh -eu -c '
    "$1/python/bin/python3" - "$2" 3<&- <<"PY"
import json
import sys
from pathlib import Path

from install.assembly import verify

target = Path(sys.argv[1])
record = verify(target)
with (target / "config.json").open() as config:
    quantization = json.load(config).get("quantization", {})
profile = record["family"], record["target_format"], record["vision_format"], quantization.get("bits")
draft = {"draft/config.json", "draft/model.safetensors"}
if profile != ("Qwen4-35B-A3B", "mlx-affine", "none", 4) or not draft <= record["files"].keys():
    raise SystemExit("Gimle Qwen: expected the text-only 4-bit Qwen4 MLX assembly with DFlash2")
PY
    IFS= read -r SPLASH_API_KEY <&3
    exec 3<&-
    export SPLASH_API_KEY
    exec "$1/python/bin/python3" "$4" "$2" --model local/qwen4 --binary "$1/engine/splash" \
      --served-model-name qwen4-35b-a3b --served-model-name default_model --served-model-name qwen3.5-9b-4bit \
      --announce-served-name --host 127.0.0.1 --port "$3" --max-context 256K --max-memory 34G \
      --max-concurrent-requests 2 --max-cache-disk 0 --no-webui
  ' splash "$release" "$target" "$port" "$frontend" 3<<EOF
$key
EOF
