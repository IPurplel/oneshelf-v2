# Shared by the two deployment helpers. Runs in the live application container.
check_search() {
    docker compose exec -T oneshelf python - <<'PY'
from oneshelf.config import Config
from oneshelf.sources.base import SourceError
from oneshelf.sources.registry import build_registry

config = Config.from_env()
vpn = getattr(config, "noorbook_vpn", False)
if not (vpn or config.warp_auto or config.noorbook_warp or config.warp_sources):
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
    route = "WireGuard" if vpn else "WARP" if noor._stack.http.using_warp else "direct"
    print("مسار نور بوك في هذا الفحص", route)
except SourceError as exc:
    if exc.detail == "HTTP 403":
        raise SystemExit("رفض نور بوك الطلب (HTTP 403). قد يطلب الموقع تحققًا إضافيًا.") from None
    raise SystemExit(f"تعذر الوصول إلى نور بوك ({exc.code}, {exc.detail})") from None
finally:
    registry.close()
PY
}
