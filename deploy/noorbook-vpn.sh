#!/bin/bash
# Run on the Linux Docker host. Only the VPN container mounts the private profile.
set -euo pipefail
umask 077
profile=${2:-}
if [[ -n $profile ]]; then profile=$(realpath -- "$profile"); fi
cd "$(dirname "$0")"
source ./noorbook-check.sh

fail() { echo "$1" >&2; exit 1; }

probe() {
    docker compose "$@" oneshelf python - <<'PY'
import httpx
from oneshelf.config import Config
from oneshelf.settings.defaults import NOORBOOK_VPN_PROXY

if not Config.from_env().noorbook_vpn:
    raise SystemExit("لم يُفعّل مسار WireGuard في OneShelf.")
try:
    with httpx.Client(proxy=NOORBOOK_VPN_PROXY, trust_env=False, timeout=15) as c:
        r = c.get("https://www.cloudflare.com/cdn-cgi/trace")
        r.raise_for_status()
        loc = next(line[4:] for line in r.text.splitlines() if line.startswith("loc="))
        if len(loc) != 2 or not loc.isalpha():
            raise ValueError()
        print("WireGuard OK · دولة الخروج", loc)
except Exception as e:
    raise SystemExit(f"تعذر تأكيد الاتصال عبر WireGuard ({type(e).__name__}). تحقق من الملف واتصال UDP.") from None
PY
}

case ${1:-} in
    check) probe exec -T; check_search; exit ;;
    enable|disable) ;;
    *) fail "Usage: bash $0 enable [profile.conf] | check | disable" ;;
esac

# Keep the WARP overlay and all unrelated settings. Never silently replace custom stacks.
[[ -z ${COMPOSE_FILE:-} && ! -e compose.override.yml && ! -e compose.override.yaml && ! -L .env ]] ||
    fail 'إعداد Compose مخصص. راجع README للربط اليدوي.'
files=compose.yaml
if [[ -f .env ]]; then
    entries=$(grep -E '^[[:space:]]*(export[[:space:]]+)?COMPOSE_FILE[[:space:]]*=' .env || true)
    if [[ -n $entries ]]; then files=${entries#COMPOSE_FILE=}; fi
fi
overlay=:compose.noorbook-vpn.yaml
base=${files%"$overlay"}
[[ $base == compose.yaml || $base == compose.yaml:compose.noorbook.yaml ]] ||
    fail 'إعداد Compose مخصص. راجع README للربط اليدوي.'

write_env() {
    local tmp
    tmp=$(mktemp .env.XXXXXX)
    if [[ -f .env ]]; then awk '!/^(COMPOSE_FILE|NOORBOOK_VPN_UID)=/' .env > "$tmp"; fi
    if [[ $1 != compose.yaml ]]; then printf 'COMPOSE_FILE=%s\n' "$1" >> "$tmp"; fi
    if [[ $1 == *"$overlay" ]]; then printf 'NOORBOOK_VPN_UID=%s\n' "$NOORBOOK_VPN_UID" >> "$tmp"; fi
    mv -f "$tmp" .env
}

if [[ $1 == disable ]]; then
    [[ $files == *"$overlay" ]] || fail 'مسار WireGuard غير مفعّل.'
    docker compose stop noorbook-vpn
    write_env "$base"
    docker compose up -d --wait oneshelf
    exit
fi

secret=.noorbook-vpn/wg.conf
[[ ! -L .noorbook-vpn && ! -L $secret ]] || fail 'ملف الاتصال يجب أن يكون ملفًا محليًا.'
if [[ -n $profile ]]; then
    [[ -f $profile && -r $profile ]] || fail 'لم أجد ملف WireGuard.'
elif [[ ! -f $secret ]]; then
    fail "ضع ملف WireGuard على الخادم ثم نفّذ bash deploy/noorbook-vpn.sh enable /root/noor.conf"
fi
export COMPOSE_FILE="$base$overlay"
docker compose build noorbook-vpn oneshelf
install -d -m 700 .noorbook-vpn
stage=$(mktemp -d .noorbook-vpn/install.XXXXXX)
if [[ -n $profile ]]; then
    install -m 600 -- "$profile" "$stage/new"
    if [[ -f $secret ]]; then ln "$secret" "$stage/previous"; fi
    mv -f "$stage/new" "$secret"
fi
NOORBOOK_VPN_UID=$(stat -c %u "$secret")
export NOORBOOK_VPN_UID
# Test with the new image before switching the running library. Keep the old key on failed rotations.
if ! docker compose up -d --force-recreate --wait --wait-timeout 60 noorbook-vpn ||
   ! probe run --rm --no-deps -T; then
    if [[ -f $stage/previous ]]; then mv -f "$stage/previous" "$secret"; fi
    rmdir "$stage"
    if [[ $files == *"$overlay" ]]; then
        NOORBOOK_VPN_UID=$(stat -c %u "$secret")
        docker compose up -d --force-recreate noorbook-vpn
    else
        docker compose stop noorbook-vpn
    fi
    fail 'لم تتغير إعدادات Compose. راجع ملف VPN ثم أعد التفعيل.'
fi
if [[ -f $stage/previous ]]; then unlink "$stage/previous"; fi
rmdir "$stage"
write_env "$COMPOSE_FILE"
docker compose up -d --wait --wait-timeout 150 oneshelf
echo 'تم تفعيل VPN لنور بوك. جارٍ اختبار البحث.'
check_search
