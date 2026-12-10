#!@bash@
set -euo pipefail

proxy_url=${NEO_PROXY_URL:-}
if [[ -z $proxy_url && -r $HOME/config/nix_secrets ]]; then
  proxy_url=$(source "$HOME/config/nix_secrets" >/dev/null; printf '%s' "${NEO_PROXY_URL:-}")
fi
# Trust only this explicit HTTPS hostname; never add a subnet or wildcard.
if [[ ! $proxy_url =~ ^https://([a-zA-Z0-9][a-zA-Z0-9.-]*)(:[0-9]+)?(/[^[:space:]?#]*)?$ ]]; then
  printf '%s\n' 'open-design: set NEO_PROXY_URL to your HTTPS CLIProxyAPI endpoint.' >&2
  exit 1
fi
export OD_ALLOWED_INTERNAL_HOSTS=${BASH_REMATCH[1]}
export OD_UPDATE_ENABLED=0
exec '@app@/Contents/MacOS/Open Design' "$@"
