#!/bin/bash
# WARP's proxy mode keeps routing and DNS on the Docker host unchanged.
set -euo pipefail
if [[ ${WARP_ACCEPT_TOS:-} != yes ]]; then
    echo 'Review the Cloudflare consumer terms before enabling Noor Book WARP.' >&2
    exit 1
fi

mkdir -p /run/dbus /run/cloudflare-warp /var/log/cloudflare-warp
dbus-daemon --system --nopidfile
warp-svc &
daemon=$!
warp() { warp-cli --accept-tos --no-ansi "$@"; }

for i in {1..30}; do
    kill -0 "$daemon"
    if [[ -S /run/cloudflare-warp/warp_service ]] && warp settings >/dev/null 2>&1; then
        break
    fi
    sleep 1
done
warp settings >/dev/null
if ! warp registration show >/dev/null 2>&1; then
    warp registration new
fi
warp mode proxy
warp proxy port 40000
warp connect

# The official daemon listens only on container loopback. Docker publishes this relay on host loopback.
socat -T60 TCP4-LISTEN:41080,reuseaddr,fork TCP4:127.0.0.1:40000,connect-timeout=5 &
# If either process exits, restart the container. WARP itself reconnects after network interruptions.
wait -n "$daemon" "$!"
