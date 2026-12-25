#!/bin/bash
# Offline installation checks. Run from the repository root.
set -euo pipefail
validator=deploy/noorbook-vpn/validate-dns.awk
printf '[Interface]\nDNS = 10.1.1.1\n[Peer]\n' | awk -f "$validator"
for invalid in '[Interface]\n[Peer]\nDNS=10.1.1.1' '[Interface]\nDNS=' '[Interface]\nDNS=10.1.1.1\nDNS='; do
    if printf '%b\n' "$invalid" | awk -f "$validator"; then exit 1; fi
done
lab=$(mktemp -d)
trap 'rm -rf -- "$lab"' EXIT
cp deploy/noorbook-*.sh "$lab/"
cd "$lab"
export PATH="$lab:$PATH"
unset COMPOSE_FILE
cat > docker <<'MOCK'
#!/bin/bash
echo "$*" >> ops
if [[ $* == *"python -"* ]]; then
    python3 -c "import sys; compile(sys.stdin.read(), 'probe', 'exec')" || exit 2
    [[ ${FAIL_TUNNEL:-0} == 0 ]] || exit 1
fi
MOCK
chmod +x docker
cat > profile <<'PROFILE'
[Interface]
PrivateKey = sample-secret
DNS = 10.1.1.1
[Peer]
Endpoint = example.test:1234
PROFILE
for existing in '' 'COMPOSE_FILE=compose.yaml:compose.noorbook.yaml'; do
    printf 'TZ=UTC\n%s\n' "$existing" > .env
    cp .env original
    if FAIL_TUNNEL=1 bash noorbook-vpn.sh enable profile; then exit 1; fi
    cmp original .env
    ! grep -q 'up .* oneshelf$' ops || exit 1
    bash noorbook-vpn.sh enable profile
    bash noorbook-vpn.sh enable
    [[ $(grep -c '^COMPOSE_FILE=' .env) == 1 ]]
    grep -Fxq "${existing:-COMPOSE_FILE=compose.yaml}:compose.noorbook-vpn.yaml" .env
    [[ $(stat -c %a .noorbook-vpn/wg.conf) == 600 ]]
    if grep -q 'sample-secret' .env ops; then exit 1; fi
    echo "bad replacement" > invalid
    if FAIL_TUNNEL=1 bash noorbook-vpn.sh enable invalid; then exit 1; fi
    cmp profile .noorbook-vpn/wg.conf
    bash noorbook-vpn.sh check
    bash noorbook-vpn.sh disable
    grep -Fxq 'TZ=UTC' .env
    if [[ -n $existing ]]; then grep -Fxq "$existing" .env; fi
    if grep -q 'noorbook-vpn' .env; then exit 1; fi
    : > ops
done
echo 'COMPOSE_FILE=compose.yaml:custom.yaml' > .env
if bash noorbook-vpn.sh enable profile; then exit 1; fi
grep -Fxq 'COMPOSE_FILE=compose.yaml:custom.yaml' .env
echo 'VPN deployment tests passed'
