#!/bin/bash
# Run on the Docker host, from the existing OneShelf checkout.
set -euo pipefail
cd "$(dirname "$0")"

check_tunnel() {
    docker compose exec -T noorbook-warp curl -fsS --max-time 15 \
        --proxy socks5h://127.0.0.1:40000 https://www.cloudflare.com/cdn-cgi/trace |
        grep -Ex 'warp=(on|plus)' || { echo 'تعذر تأكيد اتصال WARP.' >&2; return 1; }
}

check_search() {
    docker compose exec -T oneshelf python - <<'PY'
from oneshelf.config import Config
from oneshelf.sources.base import SourceError
from oneshelf.sources.registry import build_registry

config = Config.from_env()
if not (config.warp_auto or config.noorbook_warp or config.warp_sources):
    raise SystemExit("لم تُفعّل أي مسارات WARP في OneShelf.")
print("التحويل التلقائي مفعّل" if config.warp_auto else "التحويل التلقائي معطّل")
registry = build_registry(config)
try:
    noor = registry.get("noorbook")
    books = noor.search("الليالي البيضاء", 1, languages=["ar"]).items
    if not books:
        raise SystemExit("لم يرجع البحث أي كتب. تحقق من استجابة نور بوك.")
    print(f"عدد نتائج نور بوك {len(books)}")
    print(noor.get_work(books[0].source_key).title)
    print("مسار نور بوك في هذا الفحص", "WARP" if noor._stack.http.using_warp else "direct")
except SourceError as exc:
    raise SystemExit(f"تعذر الوصول إلى نور بوك ({exc.code}, {exc.detail})") from None
finally:
    registry.close()
PY
}

case ${1:-} in
    check) check_tunnel; check_search; exit ;;
    enable) ;;
    *) echo "Usage: bash $0 enable|check" >&2; exit 2 ;;
esac

docker compose version
# An installation created by this helper can be updated without appending duplicate settings.
if [[ -z ${COMPOSE_FILE:-} && ! -f compose.override.yml && ! -f compose.override.yaml ]] &&
   grep -qxF 'COMPOSE_FILE=compose.yaml:compose.noorbook.yaml' .env 2>/dev/null &&
   grep -qxF 'WARP_ACCEPT_TOS=yes' .env; then
    docker compose up -d --build --wait --wait-timeout 120 noorbook-warp oneshelf
    check_tunnel
    check_search
    exit
fi
if [[ -n ${COMPOSE_FILE:-} || -f compose.override.yml || -f compose.override.yaml ]] ||
   grep -Eq '^[[:space:]]*(export[[:space:]]+)?(COMPOSE_FILE|WARP_ACCEPT_TOS)[[:space:]]*=' .env 2>/dev/null; then
    echo 'إعداد Compose مخصص أو مفعّل مسبقاً. راجع README أو استعمل check.' >&2
    exit 1
fi
echo 'سيُسجّل هذا الخادم في Cloudflare WARP المجاني ويعيد بناء OneShelf.'
echo 'عند تعذر الاتصال بمصدر، قد تمر طلباته وفحص DNS عبر Cloudflare. يبدأ كل مصدر بالاتصال المباشر ما لم تثبّت مساره.'
echo 'https://www.cloudflare.com/application/terms/'
read -r -p 'إذا وافقت على الشروط والتفعيل، اكتب yes ثم اضغط Enter: ' answer
[[ $answer == yes ]] || exit 1

# Start the tunnel first. A failed registration leaves the running library and .env untouched.
export COMPOSE_FILE=compose.yaml:compose.noorbook.yaml WARP_ACCEPT_TOS=yes
docker compose up -d --build --wait --wait-timeout 120 noorbook-warp
check_tunnel
umask 077
printf '\nCOMPOSE_FILE=%s\nWARP_ACCEPT_TOS=yes\n' "$COMPOSE_FILE" >> .env
docker compose up -d --build --wait --wait-timeout 120 oneshelf
check_search
