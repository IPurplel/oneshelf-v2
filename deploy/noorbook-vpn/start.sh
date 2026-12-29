#!/bin/sh
set -eu
# Wireproxy defaults to system DNS when no tunnel resolver is present.
# Suppress parser diagnostics because invalid keys can appear in them.
if ! awk -f /etc/wireproxy/validate-dns.awk /run/secrets/noorbook.conf ||
   ! wireproxy -n -c /etc/wireproxy/wireproxy.conf >/dev/null 2>&1; then
    echo 'Invalid WireGuard profile. Check the keys, Endpoint and tunnel DNS.' >&2
    exit 1
fi
exec wireproxy -s -c /etc/wireproxy/wireproxy.conf
