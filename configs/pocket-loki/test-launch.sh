#!/bin/sh
set -eu
cd "$(dirname "$0")"
app=$PWD/launch.sh
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
export POCKET_LOKI_DIR=$scratch POCKET_LOKI_BIN=$scratch LOG=$scratch/log
cat > "$scratch/infoPanel" <<'EOF'
#!/bin/sh
printf '%s\n' "$*" >> "$LOG"
case "$*" in
    *'A: Get briefing'*)
        [ "$(grep -c 'A: Get briefing' "$LOG")" -eq 1 ] || exit 255
        exit "${PANEL_STATUS:-0}" ;;
esac
EOF
cat > "$scratch/curl" <<'EOF'
#!/bin/sh
printf 'request\n' >> "$LOG"
[ "${FAIL:-0}" = 0 ] || exit 7
printf '%s\n' "${REPLY:-Fixture briefing.}"
EOF
chmod +x "$scratch/infoPanel" "$scratch/curl"
cat > "$scratch/native.sh" <<'EOF'
#!/bin/sh
echo native-entry "$@"
EOF
[ "$(sh "$app" --smoke)" = 'native-entry --smoke' ]
run() { sh "$app" --briefing; }
run
grep -q 'not configured' "$LOG"
printf '%s\n' 'https://briefing.example.test/' > "$scratch/briefing.url"
: > "$LOG"
PANEL_STATUS=255 run
! grep -q '^request$' "$LOG" || exit 1
: > "$LOG"
run
grep -q '^request$' "$LOG"
grep -q 'Fixture briefing.' "$LOG"
[ "$(grep -c 'A: Get briefing' "$LOG")" -eq 2 ]
: > "$LOG"
REPLY='Lucas, pick one loose end you can finish in 10 minutes. Give it your full attention and leave the rest for later.' run
grep -Fq 'loose end you\n' "$LOG"
grep -Fq 'for later.' "$LOG"
: > "$LOG"
FAIL=1 run
grep -q 'could not reach' "$LOG"
printf 'Pocket Loki: unconfigured, cancel, reply, and connection error passed\n'
