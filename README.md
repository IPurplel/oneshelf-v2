# OneShelf v2 · رَفّ

**العربية أولاً · English follows each section's commands.**

مكتبة قراءة منزلية تعمل على جهازك أنت: مانغا وكوميكس تُقرأ كصفحات صور، وكتب تُقرأ بصيغة EPUB أو PDF (تُحوَّل صفحاتها
على الخادم). لكل فرد من العائلة ملفّه الشخصي (مثل نتفليكس) بلا كلمة مرور؛ المالك وحده له رمز PIN، وهو الذي يحدد
مرشّح المحتوى لكل ملف. المصادر في المرحلة الأولى: MangaDex، مشروع غوتنبرغ، 3asq (العاشق)، ونور بوك.

A self-hosted reading library for one household on a home LAN. Netflix-style profiles without passwords; only the
owner profile has a PIN, and the owner sets each profile's content filter. Arabic first in the UI. Sources in phase 1:
MangaDex, Project Gutenberg, 3asq, Noor Book.

> **للشبكة المنزلية أو Tailscale فقط. لا تفتحه على الإنترنت أبداً** · **LAN / Tailscale only. Never expose it to the internet.**
> الخادم لا يقبل إلا الأجهزة في الشبكات الخاصة (`192.168.x.x`, `10.x.x.x`, `172.16-31.x.x`, الحلقة المحلية) ويردّ 403 على غيرها،
> وليس فيه TLS. لا تفعل port-forwarding على الراوتر. · It answers only private-network peers (403 otherwise) and has no TLS.

## 1. التثبيت على الخادم · Install on the server

المتطلبات: Podman أو Docker مع `compose`، ومجلدان على قرصين مختلفين (انظر القسم 2).

```sh
git clone https://github.com/IPurplel/oneshelf-v2 && cd oneshelf-v2/deploy
cp .env.example .env            # عدّل المسارات؛ لا يوجد PIN في هذا الملف
mkdir -p /mnt/disk1/oneshelf /mnt/disk2/oneshelf-cache
sudo chown 10001:10001 /mnt/disk1/oneshelf /mnt/disk2/oneshelf-cache   # Docker; Podman rootless: see note
podman compose up -d --build     # أو: docker compose up -d --build
podman logs -f oneshelf
```

ثم افتح `http://<عنوان-الخادم>:8420` من هاتفك أو حاسوبك على نفس الشبكة. **أول شاشة تطلب منك اختيار رمز PIN** (4–8 أرقام)
وإنشاء ملف المالك. لا يوجد PIN افتراضي في أي مكان. · First screen asks you to choose the owner PIN; there is no default PIN.

- Podman بدون root: أضف `:U` إلى مسار الحاويات في `compose.yaml` أو استخدم `podman unshare chown 10001:10001 <dir>`.
- الحاوية تعمل بمستخدم غير root (uid 10001)، وبدون صلاحيات إضافية، وبشبكة المضيف (`network_mode: host`) حتى يرى التطبيق
  عنوان كل جهاز ويطبّق فحص الشبكة الموثوقة. · Non-root, no capabilities, host network so real client addresses are visible.
- الاستماع: `ONESHELF_BIND` (الافتراضي `0.0.0.0`) و`ONESHELF_PORT` (8420). لتشديد أكثر ضع عنوان الخادم في الشبكة المنزلية
  أو عنوان Tailscale. · Set `ONESHELF_BIND` to the LAN or Tailscale address for a tighter bind.
- ملاحظة: لم يُبنَ الـ image في بيئة التطوير التي كُتبت فيها هذه الملفات (لا يوجد daemon)؛ تحقّق من البناء على الخادم أول مرة.
  · The image was not built in the authoring environment (no container daemon): build once on the server and watch for errors.

### فتحه من الهاتف أو من خارج البيت · Phone and remote use

داخل البيت: العنوان `http://192.168.x.x:8420` يكفي (أضفه للشاشة الرئيسية). من خارج البيت استعمل **Tailscale** (لا
port-forwarding). عناوين Tailscale (`100.64.0.0/10`) ليست ضمن الشبكات الموثوقة افتراضياً، وأسماء MagicDNS مرفوضة
افتراضياً، لذلك أضفها في `.env` (القيمة تُحلّ محل الافتراضية فاكتبها كلها):

```sh
ONESHELF_TRUSTED_NETWORKS=127.0.0.0/8,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7,fe80::/10,100.64.0.0/10
ONESHELF_ALLOWED_HOSTS=homeserver.my-tailnet.ts.net      # الأسماء التي تكتبها في المتصفح غير عناوين IP
```

استعمل `http://` لا `https://` (لا يوجد TLS؛ وخدمة TLS عبر وكيل عكسي مؤجلة للمرحلة 8). · Use plain `http://`; a TLS-terminating proxy is phase 8.

## 2. أين تُخزَّن البيانات · Where data lives (three HDDs, no SSD)

الخادم بلا SSD (قرصان 500GB وقرص 1TB، كلها HDD، وذاكرة 64GB). الفتح السريع يأتي من **ذاكرة RAM** لا من القرص، والقرص لا
يُكتب عليه أثناء القراءة. توزيع الأقراص الموصى به (ليس إلزامياً؛ قرص واحد يعمل أيضاً مع تنافس أكثر):

| المسار في الحاوية | ماذا فيه | أي قرص | لماذا |
|---|---|---|---|
| `/data` | قاعدة البيانات، اللقطات، فهرس غوتنبرغ | القرص الأول 500GB | كتابات صغيرة عشوائية، كل واحدة تنتظر `fsync` |
| `/cache` | كاش الصفحات والكتب (يُمسح بأمان) | القرص الثاني 500GB | آلاف الملفات الصغيرة؛ حتى لا تنتظر خلف `fsync` القاعدة |
| `/content` (المرحلة 3) | التنزيلات الدائمة | قرص 1TB | كتابات تسلسلية كبيرة. لا يستعمله شيء الآن |

- ركّب الأقراص بخيار `noatime` (أو `relatime` الافتراضي) حتى لا تتحول كل قراءة إلى كتابة. · Mount with `noatime`.
- SSD رخيص (120–256GB) تحسين اختياري مستقبلاً: تنقل نقاط الربط فقط ولا يتغير التصميم. · A cheap SSD later only moves mount points.
- **كاش RAM**: `ONESHELF_RAM_CACHE_MIB` (الافتراضي 2048 = 2GiB ≈ 50–100 فصل مانغا). مع 64GB يمكنك رفعه إلى 8192 أو أكثر؛
  `0` يعطّله (لقياس القرص). يُفرَّغ عند إعادة التشغيل، ويُعاد ملء جزء منه تلقائياً. إن وضعت حدّ ذاكرة للحاوية
  (`mem_limit`) فليكن **حجم الكاش + 1GiB على الأقل**. · Container memory limit must be ≥ RAM cache + 1 GiB.

## 3. التحديث والنسخ الاحتياطي · Update and backup

```sh
cd oneshelf-v2 && git pull
cd deploy && podman compose up -d --build        # الترحيلات تعمل تلقائياً، وتؤخذ لقطة قبلها في /data/snapshots
```

**النسخ الاحتياطي**: القيمة الحقيقية الوحيدة هي قاعدة البيانات (الملفات الشخصية، الرفوف، تقدّم القراءة). الكاش يُعاد بناؤه.
أوقف الحاوية ثم انسخ المجلد: · Stop the container, then copy the data directory (not the cache):

```sh
podman stop oneshelf && cp -a /mnt/disk1/oneshelf /mnt/backup/oneshelf-$(date +%F) && podman start oneshelf
```

(النسخ الليلي الآلي يأتي في المرحلة 3. اللقطات التي تسبق كل ترحيل موجودة في `data/snapshots/`.)

## 4. المصادر · The four sources

| المصدر | ماذا يفعل | ملاحظات صادقة |
|---|---|---|
| MangaDex | بحث، فصول، قراءة | واجهة رسمية؛ مرشّح المحتوى حسب كل ملف (الافتراضي: آمن + إيحائي) |
| غوتنبرغ | بحث في فهرس محلي، قراءة EPUB | الفهرس يُبنى مرة ثم يُحدَّث أسبوعياً |
| 3asq (العاشق) | بحث، قائمة فصول تصل تدريجياً، قراءة | لا يوفّر تصنيف محتوى، فيراه كل الملفات |
| نور بوك | بحث وصفحة الكتاب | ثلاث حالات صادقة: **قابل للقراءة** (إن وُجد رابط PDF عام وسمح robots)، أو **خارجي فقط** (زر «افتح في نور بوك»)، أو **غير متاح من هذه الشبكة** (يظهر السبب). لا انتحال متصفح ولا تجاوز CAPTCHA |

التطبيق يحترم `robots.txt` لكل طلب ويلتزم بحدود المعدّل لكل مضيف؛ التفاصيل في `docs/source-ledger/`.

## 5. رمز المالك PIN · The owner PIN

- يُختار في الشاشة الأولى، ويُخزَّن **مجزَّأً فقط** (scrypt) في القاعدة؛ لا يوجد في ملف إعداد ولا متغير بيئة ولا سجلّات.
- يحمي: الدخول إلى ملف المالك، وإدارة الملفات الشخصية، ومرشّحات المحتوى، وإعدادات المصادر. يُسأل من جديد بعد 12 ساعة خمول،
  وبعد 5 محاولات خاطئة من جهاز يُقفل ذلك الجهاز مؤقتاً.
- **الملفات الشخصية الأخرى ليست حاجز أمان**: أي شخص على الشبكة يستطيع اختيار ملف طفل. الـ PIN يحمي المالك فقط.
  · Other profiles are not a security boundary; the PIN protects only the owner profile and admin actions.

### نسيت رمز المالك؟ · Forgot the owner PIN?

يتطلب الدخول إلى طرفية الخادم (من يملك الطرفية يملك الخادم). الأمر يسأل عن رمز جديد مرتين دون إظهاره، ويكتبه مجزَّأً، ويقفل
جلسات المالك الحالية. · Needs console access to the server. Prompts twice, never echoes, never takes the PIN as an argument.

```sh
podman exec -it oneshelf python -m oneshelf.cli reset-owner-pin      # Docker: docker exec -it oneshelf ...
```

## 6. الفحوص والقياس · Checks, smoke, bench

بيئة التطوير (من `backend/` و`frontend/`):

```sh
cd backend && uv sync && uv run ruff check . && uv run ruff format --check . && uv run mypy oneshelf && uv run pytest
cd frontend && npm ci && npm run lint && npm run typecheck && npm test && npm run build
ONESHELF_DATA_DIR=.dev-data ONESHELF_FAKE_SOURCES=1 uv run python -m oneshelf   # http://127.0.0.1:8420 (من backend/)
```

**Smoke** (مصادر وهمية، قاعدة بيانات فارغة؛ يولّد PIN عشوائياً ولا يطبعه):

```sh
ONESHELF_DATA_DIR=/tmp/smoke ONESHELF_FAKE_SOURCES=1 ONESHELF_BIND=127.0.0.1 uv run python -m oneshelf &
uv run python scripts/smoke.py --base http://127.0.0.1:8420
```

**فحوص حيّة** (على الخادم المنزلي فقط؛ تتصل بالمواقع الحقيقية بحدودها المعتادة):

```sh
cd backend && ONESHELF_LIVE=1 uv run pytest -m live tests/live -s
ONESHELF_LIVE=1 ONESHELF_LIVE_REPORT=/tmp/arabic-live.json uv run pytest -m live tests/live/test_live_arabic_sources.py -s
```

**`bench_open.py`**: يقيس زمن فتح أول صفحة (طلبات E29 ← E30 ← E31) إلى آخر بايت. لا يأخذ PIN كوسيط: إن كان الملف المحدد
محميّاً يسأل في الطرفية (أو `ONESHELF_BENCH_PIN`). يكتب الفصول التي فتحها في `.bench-open-state.json`.

| الهدف | الأمر | الحد |
|---|---|---|
| S-1 MangaDex بارد | `python scripts/bench_open.py --base http://server:8420` | الوسيط وكل تشغيل ≤ 2.0 ث |
| S-1a 3asq بارد | `... --source 3asq` | الوسيط ≤ 2.5 ث (HTML على `site` ثم أول صورة على `uploads`) |
| S-2 كاش RAM | `... --cached` | ≤ 150 مللي ث، وكل E31 `ram` |
| S-6 القرص (HDD) | أعد تشغيل الخادم ثم `... --cached --cold-ram` | ≤ 400 مللي ث، وكل E31 `disk` |
| S-7 PDF نور بوك | `... --source noorbook` | زمن التنزيل منفصل؛ ثم أول صفحة من القرص ≤ 400 م ث ومن RAM ≤ 150 م ث |

لقياس القرص بلا كاش نظام التشغيل (اختياري، root على المضيف): `sync; echo 3 > /proc/sys/vm/drop_caches` ثم أعد التشغيل. لا يرفع أي
ميزانية لتحقيق هدف؛ إن فُوِّت الهدف يُقاس (`Server-Timing`, `py-spy`, `iostat -x`) ويُسجَّل. · Never raise a budget to pass a target.

**`soak_rss.py`**: يفتح ~200 فصل ويقيس RSS لعملية الخادم (معرّف العملية بايثون لا `uv`)؛ يجب أن يستقر ≤ حجم كاش RAM + 1GiB:

```sh
python scripts/soak_rss.py --base http://server:8420 --pid $(pgrep -f "python -m oneshelf" | head -1) --chapters 200
```

داخل الحاوية PID هو 1 في مساحة الحاوية؛ شغّل السكربت على المضيف مع `--pid $(podman inspect -f '{{.State.Pid}}' oneshelf)`.

## 7. قائمة فحص الخادم المنزلي · Home-server checklist (open items)

لم تُنفَّذ هذه البنود بعد (بيئة التطوير لا تصل إلى المواقع). سجّل النتائج في `docs/source-ledger/<source>.md`:

1. **robots.txt** لـ `3asq.online` و`www.noor-book.com` (O-9) وللمضيفات الأربعة لـ MangaDex (O-5): الحالة والنص الكامل، و`Crawl-delay`.
   إن كان غير مقروء (صفحة تحدٍّ/403) فالتطبيق يمنع المضيف كله: توقف وأبلغ.
2. **MangaDex** (O-4): الحدود الرسمية وقاعدة تقرير at-home والترويسات المطلوبة؛ ثم `bench_open.py` (S-1) مع قياس زمن robots لعقدة
   `*.mangadex.network` الجديدة.
3. **غوتنبرغ** (O-6): نص صفحة سياسة الوصول الآلي في السجل.
4. **نور بوك** (O-7): هل يعمل طلب TLS عادي من هذه الشبكة؟ إن لم يعمل يظهر المصدر «غير متاح» ويُرفع القرار للمالك (لا انتحال ولا ECH دون قرار).
5. **نور بوك** (O-10): هل في صفحة الكتاب رابط PDF يُحمَّل بطلب عادي بلا CAPTCHA/تسجيل دخول وسمح به robots؟ إن وُجد فضع مضيف الملف
   (سيحتاج تغييراً من المراجع في قائمة المضيفات) ثم `ONESHELF_NOORBOOK_FILE_HOSTS=<host>` للخادم. (اختبارات live تستعمل
   `ONESHELF_NOORBOOK_FILE_HOST` بصيغة المفرد.)
6. أرقام S-1 وS-1a وS-2 وS-6 وS-7، وزمن commit على HDD (`tests/unit/db/test_commit_timing.py` مع مجلد على `/data`)، و`iostat -x` أثناء القياس،
   ونسخة HTTP لكل مضيف؛ وافتح فصلاً من MangaDex وآخر من 3asq على الهاتف مع `localStorage['oneshelf.debug']='1'` وسجّل `reader:first-page`.

التصميم النهائي: لقطات المراجعة في `docs/design-review/phase-1/`.
