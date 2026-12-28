# OneShelf v2 · رَفّ

**العربية أولاً · English follows each section's commands.**

مكتبة قراءة منزلية تعمل على جهازك أنت: مانغا وكوميكس تُقرأ كصفحات صور، وكتب تُقرأ بصيغة EPUB أو PDF (تُحوَّل صفحاتها
على الخادم). لكل فرد من العائلة ملفّه الشخصي (مثل نتفليكس) بلا كلمة مرور، إلا إذا شغّل المالك «حساب لكل شخص»؛ المالك وحده له رمز PIN، وهو الذي يحدد
مرشّح المحتوى لكل ملف. من المصادر: MangaDex، مشروع غوتنبرغ، 3asq (العاشق)، نور بوك، WEBTOON، Tapas، صفحات (هنداوي)، Standard Ebooks؛ والقائمة الكاملة في `docs/source-ledger.md`.

A self-hosted reading library for one household on a home LAN. Netflix-style profiles without passwords; only the
owner profile has a PIN, and the owner sets each profile's content filter. Optionally, an account per person: a
username and password each, and a friend can add their own family without anyone else seeing them. Arabic first in the UI. Sources include MangaDex,
Project Gutenberg, 3asq, Noor Book, WEBTOON, Tapas, Safahat (Hindawi) and Standard Ebooks; the full list is `docs/source-ledger.md`.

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

### مصادر القراءة الداخلية

راجع [فهرس المصادر الجديدة وعينات البحث وفحص الاتصال من Docker](docs/collections.md).
البحث في عناوين مختارة من ٢٧ مصدرًا، مع قراءة EPUB في صفحات. تبقى اتصالاتها مباشرة افتراضيًا.
See [collections and per-source connectivity checks](docs/collections.md).

### VPN خاص بنور بوك · Dedicated Noor Book VPN

لخادم Linux مع Docker Compose v2 وBuildKit على amd64 أو arm64. استخدم Docker Engine 28 أو أحدث
أو [اعزل المنفذ بجدار الحماية](https://docs.docker.com/engine/network/port-publishing/) لمنع أجهزة الشبكة
المحلية من الوصول إليه في الإصدارات الأقدم. يشغّل Docker
[Wireproxy](https://github.com/windtf/wireproxy) داخل حاوية مستقلة دون صلاحية `NET_ADMIN` أو جهاز
`/dev/net/tun` في Proxmox. لا تتغير شبكة المضيف. يستخدم OneShelf هذا النفق لطلبات نور بوك فقط،
بما فيها فحص DNS والأغلفة والملفات المسموحة. إذا تعطل فلن يجرّب نور بوك الاتصال المباشر أو WARP.
تبقى إعدادات المصادر الأخرى كما هي، بما فيها التحويل التلقائي عبر WARP إن كان مفعّلًا.

1. أنشئ [حساب Proton VPN مجانيًا](https://protonvpn.com/free-vpn) أو استخدم حسابك. من
   [صفحة التنزيلات](https://account.protonvpn.com/downloads) أنشئ ملف WireGuard مخصصًا لـ OneShelf،
   واختر Linux وخادمًا متاحًا لخُطتك. اتبع [تعليمات Proton](https://protonvpn.com/support/wireguard-configurations).
   يمكن أيضًا استخدام مزوّد موثوق آخر بملف WireGuard قياسي يتضمن DNS ونطاق `0.0.0.0/0` للنفق.
2. انقل الملف بأمان إلى جهاز Linux الذي يشغّل Docker، مثل `/root/noor.conf`. احفظه خارج المشروع
   بصلاحية `600` لأنه يتضمّن مفتاحًا خاصًا. لا تنسخ محتواه إلى المحادثات أو إلى Git أو إلى `.env`.
3. من جذر المشروع على ذلك الجهاز شغّل الأمر التالي مرة واحدة. ستُعاد عملية بناء OneShelf وتشغيله.

```sh
bash deploy/noorbook-vpn.sh enable /root/noor.conf
```

تُحفظ نسخة الملف محليًا في `deploy/.noorbook-vpn/wg.conf` بصلاحية `600`، وتُركّب للقراءة فقط
داخل حاوية النفق. ينشر Docker منفذ SOCKS على `127.0.0.1:41081` فقط. استخدمه على مضيف موثوق،
إذ تستطيع العمليات المحلية الاتصال بهذا المنفذ. يبقى WARP في حال وجوده على المنفذ المنفصل `41080`.

يتحقق الأمر من اتصال HTTPS عبر النفق ويعرض رمز الدولة من Cloudflare قبل حفظ إعدادات Compose في
`deploy/.env`. بعد التشغيل يختبر البحث عن «الليالي البيضاء». قد يظل الموقع يطلب التحقق ويردّ بـ
`403` حتى مع نجاح النفق. لا يحل التطبيق تحديات الموقع. اختبار صحة الحاوية المحلي يفحص منفذ الوكيل،
وللتأكد من الاتصال والبحث استخدم أمر الفحص أدناه.

```sh
bash deploy/noorbook-vpn.sh check
```

يعمل النفق بعد إعادة تشغيل Docker بفضل `restart: unless-stopped`، بشرط بدء جهاز Proxmox الضيف
وتشغيل Docker وعدم إيقاف الحاوية يدويًا. لا حاجة إلى تشغيل السكربت عند كل إقلاع.
للتحديث أعد تشغيل `enable` دون مسار، أو أضف مسار الملف الجديد لتغييره.
لإرجاع نور بوك إلى إعداداته السابقة شغّل `bash deploy/noorbook-vpn.sh disable`. تبقى نسخة الملف الخاصة
على الخادم. احذفها بنفسك وألغِ المفتاح من حساب المزوّد عندما تستغني عنه.

For a custom Compose stack, install the profile as `deploy/.noorbook-vpn/wg.conf` with mode 600 inside
a private directory (700). Set `NOORBOOK_VPN_UID` to the numeric file owner in the container (default 0).
Append `compose.noorbook-vpn.yaml` to the list of Compose files and rebuild both services. The overlay
sets `ONESHELF_NOORBOOK_VPN=1` on OneShelf. This takes precedence over either WARP mode for Noor Book.
Keep the VPN profile private. Server routing does not change how your browser opens external links.

### التحويل التلقائي إلى WARP عند تعطل الاتصال · Automatic WARP failover

يعمل OneShelf باتصال مباشر افتراضيًا. لتفعيل التحويل التلقائي لنور بوك وبقية المصادر، حدّث الكود في مجلد
المشروع الذي يشغّل مكتبتك، ثم نفّذ الأمر التالي داخل جهاز لينكس المشغّل لـ Docker. في Proxmox استخدم
وحدة تحكم الحاوية أو الجهاز الافتراضي الذي يشغّل Docker. لا يتغير توجيه شبكة المضيف.

```sh
bash deploy/noorbook-warp.sh enable
```

- يلزم Docker Compose v2 مع `--wait` ومنفذ محلي متاح `41080`. عند التفعيل لأول مرة اقرأ
  [شروط Cloudflare](https://www.cloudflare.com/application/terms/) قبل كتابة `yes`.
  يحفظ Docker تسجيل WARP في وحدة تخزين منفصلة. يتحقق الأمر من النفق قبل إضافة إعدادات Compose إلى
  `deploy/.env`. إذا سبق أن فعّلت النفق بهذا السكربت، فالأمر نفسه يعيد بناء الحاويتين ويحدّث الإعدادات.
- تبقى حاوية WARP جاهزة. يبدأ كل مصدر بالاتصال المباشر. عند فشل DNS أو الاتصال أو انتهاء مهلة الشبكة
  يجرب OneShelf الطلب القابل للتكرار عبر WARP مرة واحدة. إذا نجح يستخدم النفق لهذا المصدر وحده.
  بعد ١٥ دقيقة يجرب الاتصال المباشر بأول طلب مناسب. إذا نجح يعود إليه، وإذا بقي العطل يجرب النفق مجددًا.
  لا يوجد فحص في الخلفية للمصادر الخاملة. يحفظ الخادم الاختيار في الذاكرة ويبدأ من جديد عند إعادة التشغيل.
- إذا تعطل النفق أثناء استخدامه يجرّب التطبيق الاتصال المباشر فورًا. تفحص حاوية النفق حالته كل ٣٠ ثانية،
  وتطلب إعادة الاتصال بعد فشلين متتاليين، ويعيد Docker تشغيلها إذا استمر العطل لأربعة فحوص.
  لا يؤدي رفض الموقع أو اشتراط الدخول أو خطأ شهادة المصدر أو تحديد معدل الطلبات إلى التحويل.
- يشمل المسار المختار طلبات المصدر من الخادم، بما فيها الأغلفة والملفات المسموحة وفحص DNS.
  المتصفح وخدمات المضيف الأخرى تحتفظ بمساراتها. قد تمر طلبات المصادر المتعطلة عبر Cloudflare.
  لا يتيح WARP اختيار بلد محدد ولا يضمن توفر كتاب أو موقع.
- افحص النفق والبحث عن «الليالي البيضاء» بالأمر `bash deploy/noorbook-warp.sh check`.
  يعرض الفحص مساره الخاص. لمتابعة التحويلات في التطبيق شغّل من مجلد `deploy`
  الأمر `docker compose logs -f oneshelf | grep 'switched to'`.
- الوضع التلقائي هو إعداد ملف Compose الإضافي. لتعطيله استخدم `ONESHELF_WARP_AUTO=0` في `deploy/.env`.
  لفرض النفق دائمًا لنور بوك استخدم `ONESHELF_NOORBOOK_WARP=1`، وللمجموعات المحددة استخدم
  [قائمة المصادر](docs/collections.md) في `ONESHELF_WARP_SOURCES`. للتثبيت اليدوي أولوية على التحويل،
  وتتوقف طلبات المصادر المثبّتة إذا انقطع النفق. طبّق أي تعديل من `deploy` بأمر `docker compose up -d oneshelf`.
- للإلغاء الكامل نفّذ `docker compose stop noorbook-warp` من `deploy` واحذف الإعدادات الخاصة بـ WARP
  وسطر `COMPOSE_FILE` الذي أضافه السكربت من `.env` ثم شغّل `docker compose up -d oneshelf`.

Run `bash deploy/noorbook-warp.sh enable` in the existing Linux Docker Compose checkout. Review Cloudflare's
terms before first activation. The optional overlay keeps the local proxy ready. Each remote source starts
direct and switches to WARP only after a successful connectivity retry. After 15 minutes one safe request
tries direct again. WARP-only pins override automatic routing. Use `check` to verify the tunnel and a search.
For custom Compose stacks keep existing overrides and append `compose.noorbook.yaml` last. Set
`WARP_ACCEPT_TOS=yes` only after accepting the terms. Rebuild both services with that list.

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

### المرحلة 3: التنزيلات والنسخ الليلي والاستعادة · Phase 3: downloads, nightly backup, restore

- `/content` يحمل التنزيلات والملفات المستوردة؛ `/backup` يحمل النسخ الليلية (`oneshelf-YYYYMMDD-HHMMSS.db` مع ملف
  `.json` جانبي). كل قرص فيه ملف علامة `.oneshelf-root`؛ قرص غير متصل يظهر في الإعدادات «غير متصل» ولا يُحذف منه شيء.
  · Each root has a marker file; a disk that is not mounted shows as unavailable and nothing on it is deleted.
- إن لم يكن قرص `/data` متصلاً وبدأ الخادم بقاعدة جديدة بجانب قرص محتوى يخص تثبيتاً آخر، يرفض الإعداد الأول
  (`503 STORAGE_UNAVAILABLE`, `reason=data_root`) ولا ينشئ مكتبة فارغة. ركّب القرص ثم أعد التشغيل.
- استبدال قرص محتوى فارغ: «اعتماد هذا القرص» في الإعدادات (أو `adopt-root content`). يُرفض (`files_on_missing_disk`) ما دام
  في القاعدة ملفات مسجّلة: صِل القرص الأصلي بدلاً من ذلك؛ والقرص الأصلي أو نسخة منه يُعتمد مجدداً ولو لم يكن فارغاً.

**الاستعادة · Restore** (من حاوية أو جهاز آخر؛ الأوامر لا تلمس `/data` الحي):

```sh
# 1) افحص النسخة (لا يغيّر شيئاً) · check a backup, read-only
podman exec -it oneshelf python -m oneshelf.cli verify-backup /backup/oneshelf-20260101-043000.db

# 2) نسخة تجريبية للاطلاع فقط · a scratch copy to look at (never the live disks)
podman exec -it oneshelf python -m oneshelf.cli restore-backup /backup/oneshelf-20260101-043000.db --into /tmp/scratch
#    الأمر يطبع سطر التشغيل. النسخة التجريبية تأخذ هوية جديدة ولا تتبنّى أقراص المحتوى والنسخ الحيّة، فلا تعيد تشغيل
#    عمليات ولا تنظّف ولا تحذف شيئاً منها. شغّلها بمجلدات محتوى ونسخ خاصة بها:
ONESHELF_DATA_DIR=/tmp/scratch ONESHELF_CONTENT_DIR=/tmp/scratch/content ONESHELF_BACKUP_DIR=/tmp/scratch/backup \
  ONESHELF_PORT=8421 python -m oneshelf

# 3) استبدال القاعدة الحيّة (بعد فقدانها): أوقف الحاوية أولاً · replace the live database: stop the container FIRST
podman stop oneshelf
cp /mnt/backup/oneshelf-20260101-043000.db /mnt/disk1/oneshelf/oneshelf.db
rm -f /mnt/disk1/oneshelf/oneshelf.db-wal /mnt/disk1/oneshelf/oneshelf.db-shm
podman start oneshelf
```

· The scratch copy gets a new install id, forgets the storage roots, drops pending file ops and cancels active jobs
(`RESTORED_COPY`), so started inside the container it still treats the live `/content` and `/backup` as another
install's disks (unavailable). Always give it its own `ONESHELF_CONTENT_DIR` / `ONESHELF_BACKUP_DIR`. Swapping the live
`oneshelf.db` is the byte-exact copy above, done only with the container stopped.

## 4. المصادر · The nine sources

| المصدر | ماذا يفعل | ملاحظات صادقة |
|---|---|---|
| MangaDex | بحث، فصول، قراءة | واجهة رسمية؛ مرشّح المحتوى حسب كل ملف (الافتراضي: آمن + إيحائي) |
| غوتنبرغ | بحث في فهرس محلي، قراءة EPUB | الفهرس يُبنى مرة ثم يُحدَّث أسبوعياً |
| 3asq (العاشق) | بحث، قائمة فصول تصل تدريجياً، قراءة، صف «جديد في 3asq» | لا يوفّر تصنيف محتوى، فيراه كل الملفات |
| نور بوك | بحث وصفحة الكتاب | ثلاث حالات صادقة: **قابل للقراءة** (إن وُجد رابط PDF عام وسمح robots)، أو **خارجي فقط** (زر «افتح في نور بوك»)، أو **غير متاح من هذه الشبكة** (يظهر السبب). لا انتحال متصفح ولا تجاوز CAPTCHA |
| WEBTOON | الصق رابط مسلسل؛ العنوان والغلاف؛ (حسب المستوى) قائمة الحلقات | **لا بحث** (robots يمنعه). الافتراضي «رابط فقط». شروط الموقع تقيّد الجلب الآلي، فقراءة الحلقات داخل OneShelf **غير مكتوبة** حتى يختارها المالك (O-11) |
| Tapas | الصق رابط مسلسل؛ العنوان والغلاف؛ قائمة الحلقات؛ قراءة الحلقات المجانية | **لا بحث** و`/mature` ممنوعة في robots. الحلقات المدفوعة أو «انتظر لتصبح مجانية» تُفتح دائماً في Tapas ولا تُجلب أبداً. الافتراضي «رابط فقط» (O-12) |
| صفحات (هنداوي) | بحث عربي وقراءة داخلية لملفات EPUB العامة | تظهر الكتب بلا ملف متاح على أنها غير متاحة |
| Standard Ebooks | بحث، قراءة EPUB إنجليزي حر الملكية | موقع عام بلا حساب ولا بيانات اعتماد، وطلب واحد لكل إجراء من المستخدم (O-14). OPDS لأعضاء Patrons Circle فقط ولا نستعمله |

التطبيق يحترم `robots.txt` لكل طلب ويلتزم بحدود المعدّل لكل مضيف؛ التفاصيل في `docs/source-ledger/` (والفهرس `docs/source-ledger.md`).
· Every request obeys robots.txt and the per-host-class budgets; verdicts, quotes and bench numbers are in `docs/source-ledger/`.

### مستويات الوصول: رابط / فهرس / قراءة · Access levels: link / catalog / read (WEBTOON, Tapas)

يختارها **المالك** لكل مصدر في الإعدادات ← المصادر، ويراها بقية الأعضاء للقراءة فقط. تغييرها يسري فوراً على ما هو مخزَّن.

| المستوى | ماذا يعني |
|---|---|
| `link` · رابط فقط (الافتراضي) | تلصق رابط المسلسل فيظهر العنوان والغلاف وزر «افتح في المصدر». لا قائمة حلقات ولا أي طلب لصفحات الحلقات |
| `catalog` · قائمة الفصول | نفس السابق مع قائمة الحلقات؛ كل حلقة تُفتح في الموقع الأصلي |
| `read` · القراءة داخل OneShelf | الحلقات **المجانية** تُفتح هنا كصفحات صور بوتيرة يسمح بها المصدر؛ المقفلة أو المدفوعة تبقى «افتح في المصدر». **Tapas فقط الآن**: كود `read` لـ WEBTOON غير موجود حتى يقرّر المالك (O-11) |

Access levels are chosen by the owner per source (Settings > Sources): `link` = paste a URL, title/cover, open on the
source; `catalog` = also the episode list (each opens on the source); `read` = free episodes read inside OneShelf (Tapas
today; WEBTOON `read` is not built until the owner asks, O-11). Locked and paid episodes are never fetched.

### مصادر مخفيّة لكل ملف · Hidden sources per profile (O-8)

3asq ونور بوك والمصادر الجديدة بلا تصنيف محتوى، فلا يستطيع مرشّح المحتوى التأثير عليها. يستطيع المالك **إخفاء مصدر كامل** عن
ملف معيّن (مثلاً ملف طفل): الإعدادات ← الملفات ← «مصادر {الاسم}». المصدر المخفي لا يظهر في القائمة ولا في البحث ولا في «تابع
القراءة»، وأعماله تردّ 404 لذلك الملف. · The owner can hide whole sources from one profile; hidden means absent (404), not greyed out.

### المجموعة المفضّلة (MangaDex) · Preferred scanlation group (MangaDex)

في صفحة العمل (مسار MangaDex) يختار كل ملف مجموعة ترجمة مفضّلة لذلك المسار: قائمة الفصول و«ابدأ» و«السابق/التالي» تتبعها، وإن
غابت المجموعة عن فصل ما رجع إلى الرفع المتوفر دون تخطّي فصل. لا تؤثر على ملفات أخرى. · Per profile and track; lists, Start and
previous/next follow it; a chapter without that group falls back to another upload and navigation never skips a chapter.

### «جديد في 3asq» · "New on 3asq" row

صف في الرئيسية من صفحة «الأحدث» في 3asq (`/manga/page/{n}/?m_orderby=latest`)، يُخزَّن 10 دقائق ويظهر فقط إن كان المصدر متاحاً
وسمح robots بالمسار (فحص V-6). · Shown on Home only when 3asq is reachable and robots allows that path; cached 10 minutes.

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
podman exec -it oneshelf python -m oneshelf.cli reset-owner-password # once accounts are on
```

## 6. الفحوص والقياس · Checks, smoke, bench

بيئة التطوير (من `backend/` و`frontend/`):

```sh
cd backend && uv sync && uv run ruff check . && uv run ruff format --check . && uv run mypy oneshelf && uv run pytest
cd frontend && npm ci && npm run lint && npm run typecheck && npm test && npm run build
ONESHELF_DATA_DIR=.dev-data ONESHELF_FAKE_SOURCES=1 uv run python -m oneshelf   # http://127.0.0.1:8420 (من backend/)
```

**اختبارات السرعة المحلية** (بلا شبكة؛ أرقام تُطبع مع `-s`): `uv run pytest tests/integration/test_phase2_speed.py tests/integration/reader/test_reader_speed.py -s`
(مصدر كل رقم موضّح في `docs/source-ledger/*.md` القسم 7). · Offline speed tests print their numbers with `-s`.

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

**`bench_open.py`**: يقيس زمن فتح أول صفحة (طلبات E29 ← E30 ← E31) إلى آخر بايت (وللـ EPUB: E29 ← E32 ← E33). لا يأخذ PIN كوسيط: إن كان الملف المحدد
محميّاً يسأل في الطرفية (أو `ONESHELF_BENCH_PIN`). يكتب الفصول التي فتحها في `.bench-open-state.json`.

| الهدف | الأمر | الحد |
|---|---|---|
| S-1 MangaDex بارد | `python scripts/bench_open.py --base http://server:8420` | الوسيط وكل تشغيل ≤ 2.0 ث |
| S-1a 3asq بارد | `... --source 3asq` | الوسيط ≤ 2.5 ث (HTML على `site` ثم أول صورة على `uploads`) |
| S-2 كاش RAM | `... --cached` | ≤ 150 مللي ث، وكل E31 `ram` |
| S-6 القرص (HDD) | أعد تشغيل الخادم ثم `... --cached --cold-ram` | ≤ 400 مللي ث، وكل E31 `disk` |
| S-7 PDF نور بوك | `... --source noorbook` | زمن التنزيل منفصل؛ ثم أول صفحة من القرص ≤ 400 م ث ومن RAM ≤ 150 م ث |
| S-1b WEBTOON / Tapas بارد | `... --source tapas --url https://tapas.io/series/<id>/info` (يرفض إن كان المستوى ليس `read`) | الوسيط ≤ 2.5 ث (HTML الحلقة على `site` ثم أول صورة على `images`) |
| S-8 EPUB (صفحات، Standard Ebooks) | `... --source safahat` / `... --source standardebooks` | يطبع التنزيل والتحليل وأول عنصر spine منفصلة؛ الزمن بعد التنزيل ≤ 1 ث لكل تشغيل. `--cached [--cold-ram]` لـ S-3/S-6 |
| S-9 أول إجابة بحث | `... --source standardebooks --search-timing --search-query sherlock` | الوسيط البارد ≤ 3 ث؛ والتكرار من كاش 10 دقائق. WEBTOON وTapas بلا بحث |

لقياس القرص بلا كاش نظام التشغيل (اختياري، root على المضيف): `sync; echo 3 > /proc/sys/vm/drop_caches` ثم أعد التشغيل. لا يرفع أي
ميزانية لتحقيق هدف؛ إن فُوِّت الهدف يُقاس (`Server-Timing`, `py-spy`, `iostat -x`) ويُسجَّل. · Never raise a budget to pass a target.

**`soak_rss.py`**: يفتح ~200 فصل ويقيس RSS لعملية الخادم (معرّف العملية بايثون لا `uv`)؛ يجب أن يستقر ≤ حجم كاش RAM + 1GiB:

```sh
python scripts/soak_rss.py --base http://server:8420 --pid $(pgrep -f "python -m oneshelf" | head -1) --chapters 200
```

داخل الحاوية PID هو 1 في مساحة الحاوية؛ شغّل السكربت على المضيف مع `--pid $(podman inspect -f '{{.State.Pid}}' oneshelf)`.

## 7. قائمة فحص الخادم المنزلي · Home-server checklist, phase 1 (open items)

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

## 8. قائمة فحص الخادم المنزلي للمرحلة الثانية · Phase-2 home-server checklist (V-1 … V-6)

جلسة واحدة على الخادم المنزلي (الشبكة المنزلية، لا بيئة الـ cloud التي تحجب مواقع المصادر). بعد كل خطوة الصق النتائج في القسم المذكور
من ledger المصدر؛ ولا ترفع أي ميزانية لتنجح الأرقام. المرجع الموحّد: `docs/source-ledger.md` («Phase-2 home-server session»).
· One session on the LAN server; paste results into each ledger; never raise a budget to pass.

```sh
cd backend
export ONESHELF_LIVE=1          # كل أوامر -m live تحتاجه
# V-1 WEBTOON (docs/source-ledger/webtoon.md §6c) + V-2 Tapas (§7a)
ONESHELF_LIVE_REPORT=/tmp/webtoon-live.json uv run pytest -m live tests/live/test_live_webtoon.py -s
uv run pytest -m live tests/live/test_live_tapas.py -s
# V-3 صفحات (§6c): الأول بلا ONESHELF_SAFAHAT_EPUB، ثم بعد موافقة المالك على طلب EPUB واحد:
ONESHELF_LIVE_REPORT=/tmp/safahat-live.json uv run pytest -m live tests/live/test_live_safahat.py -s
ONESHELF_SAFAHAT_EPUB=1 uv run pytest -m live tests/live/test_live_safahat.py -s
# V-5 Standard Ebooks (§6b)
uv run pytest -m live tests/live/test_live_standardebooks.py -s
# V-6 3asq latest + بقية بنود المرحلة الأولى (المقطع 7 أعلاه)
uv run pytest -m live tests/live/test_live_arabic_sources.py -s
```

| # | الفحص | إن نجح | إن فشل |
|---|---|---|---|
| V-1 | robots الفعلي لـ `www.`/`m.webtoons.com` ومضيفات الصور؛ حقل قفل الحلقات؛ شكل رابط العمل؛ بوابة العمر | يبقى المستوى كما اختاره المالك (الافتراضي `link`) | مسار ممنوع = القدرة غائبة وتُسجَّل في ledger |
| V-2 | robots الفعلي لـ `tapas.io` والـ CDN؛ علامات القفل الأربع؛ مضيف صور آخر غير `us-a.tapas.io` | كما فوق | مضيف جديد يُضاف عبر المراجع إلى `TAPAS_HOSTS` |
| V-3 | robots لـ `downloads.hindawi.org` وطلب GET عادي بلا كوكي لملف `.epub` يعيد بايتات تبدأ بـ `PK` | القراءة الداخلية مفعّلة | افحص اتصال الخادم ومضيف الملفات |
| V-5 | شكل ترقيم صفحات البحث؛ رابط «Compatible epub»؛ هل GET عادي يعيد `PK`؟ | لا شيء | يحتاج سكربت/توكن/كوكي = الوحدات «افتح في Standard Ebooks» ويُبلَّغ المراجع |
| V-6 | robots يسمح بـ `/manga/page/{n}/?m_orderby=latest` على 3asq | صف «جديد في 3asq» يظهر | الصف يختفي وتُسجَّل القدرة غائبة |

**أعلام التفعيل** (ثابت في `backend/oneshelf/settings/defaults.py`، يقلبه المراجع بتغيير مُراجَع ثم إعادة بناء الصورة؛ ليس متغيّر بيئة
عمداً حتى لا يتغيّر بلا أثر في Git):

- `SAFAHAT_BOOK_FILES_ENABLED` مفعّل بعد فحص ملفات EPUB من دون حساب.

بعد الفحوص الحيّة، على الخادم نفسه (يحفظ كل أمر أرقامه في القسم 7 من ledger المصدر):

```sh
python scripts/bench_open.py --base http://server:8420 --source tapas --url https://tapas.io/series/<id>/info   # بعد أن يضبط المالك access=read
python scripts/bench_open.py --base http://server:8420 --source standardebooks
python scripts/bench_open.py --base http://server:8420 --source safahat          # فقط بعد قلب العلم
python scripts/bench_open.py --base http://server:8420 --source standardebooks --search-timing --search-query sherlock
```

قرارات المالك المؤقتة (O-8، O-11…O-15) مسجّلة في `docs/ARCHITECTURE.md` §15؛ يستطيع المالك تغييرها بعد الفحص.
· Provisional owner decisions O-8, O-11…O-15 are in ARCHITECTURE §15 and may be changed after these checks.

## 9. الرخصة والمحتوى · Licence and content

الكود مفتوح المصدر برخصة [GNU AGPL v3.0](LICENSE): استعمله وعدّله وانشره كما تشاء، ومن يوزّع نسخة معدّلة أو يشغّلها لغيره عبر
الشبكة ينشر كودها بالرخصة نفسها. الرخصة تشمل كود OneShelf فقط، ولا تشمل الكتب ولا المانغا ولا الأغلفة ولا أسماء المواقع:
هذه لأصحابها. المستودع لا يحمل أي مكتبة محتوى، و`backend/tests/fixtures/` فيه عيّنات قصيرة من ردود المواقع للاختبار فقط.
OneShelf غير تابع لأي من هذه المصادر، ومن يشغّله مسؤول عن الالتزام بشروط كل موقع وبقوانين بلده.

The code is free software under the [GNU AGPL v3.0](LICENSE): use, change and share it; if you distribute a modified
version or run one for others over a network, publish its source under the same licence. The licence covers OneShelf's
code only, not books, manga, covers or site names, which belong to their owners. This repository ships no content
library; `backend/tests/fixtures/` holds short samples of site responses for tests only. OneShelf is not affiliated with
any of its sources, and whoever runs it is responsible for following each site's terms and local law.
