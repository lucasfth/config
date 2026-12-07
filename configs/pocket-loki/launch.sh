#!/bin/sh
dir=${POCKET_LOKI_DIR:-/mnt/SDCARD/App/PocketLoki}
bin=${POCKET_LOKI_BIN:-/mnt/SDCARD/.tmp_update/bin}

# Keep the entry point cached by Onion's Apps menu stable.
if [ "${1:-}" != --briefing ]; then
    exec /bin/sh "$dir/native.sh" "$@"
fi

panel() {
    "$bin/infoPanel" --title 'Pocket Loki' --message "$1"
}

url=
if [ -r "$dir/briefing.url" ]; then
    IFS= read -r url < "$dir/briefing.url" || true
fi

case "$url" in
    https://?*) ;;
    *) panel 'Private briefing endpoint\nis not configured.'; exit $? ;;
esac

show_reply() {
    # infoPanel centers text but does not wrap it to the screen.
    pages=$(printf '%s\n' "$1" | LC_ALL=C fold -s -w 30 | awk '
        { sub(/[ \t]+$/, ""); printf "%s%s", (NR % 5 == 1 ? "" : "\\n"), $0 }
        NR % 5 == 0 { print "" }
        END { if (NR % 5) print "" }
    ')
    while IFS= read -r page; do
        panel "$page" || break
    done <<EOF
$pages
EOF
}

while :; do
    rc=0
    panel 'A: Get briefing\nB: Back to Apps' || rc=$?
    case "$rc" in
        0) ;;
        255) exit 0 ;;
        *) exit "$rc" ;;
    esac

    if reply=$("$bin/curl" -q -fsS --noproxy '*' --proto '=https' \
        --cacert "$dir/briefing.pem" --header "@$dir/briefing.header" \
        --connect-timeout 4 --max-time 50 --max-filesize 384 -- "$url") && [ -n "$reply" ]; then
        show_reply "$reply"
    else
        panel 'Pocket Loki could not reach\nthe briefing service.' || true
    fi
done
