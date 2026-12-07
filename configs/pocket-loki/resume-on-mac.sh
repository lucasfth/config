#!/bin/sh
# Print the latest saved run. Never execute content from the handoff.
set -eu
ssh -o BatchMode=yes -o ConnectTimeout=4 gimle /bin/sh <<'REMOTE' | python3 -c '
import json, re, sys
try:
    card = json.load(sys.stdin)
    run = card["id"]
    if not re.fullmatch(r"[1-9][0-9]{0,17}", run):
        raise ValueError()
except (ValueError, KeyError, TypeError):
    sys.exit("No readable resume card. Press Y on a run in Pocket Loki first.")
print("https://github.com/lucasfth/config/actions/runs/" + run)
'
set -eu
[ "$(hostname -s):$(id -un):$HOME" = gimle:gimle:/Users/gimle ]
cat "$HOME/.local/share/pocket-loki-chat/resume.json"
REMOTE
