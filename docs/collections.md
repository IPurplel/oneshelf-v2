# القراءة داخل OneShelf

الفهرس المرفق يضم ٤٠٣ إدخالات من ٢٧ مصدرًا جديدًا. بعض الأعمال متاحة بأكثر من لغة أو على أكثر من موقع.
ابحث باسم المصدر لعرض مجموعته، أو اكتب العنوان أو اسم المؤلف إن كان متوفرًا. البحث محلي في عناوين مختارة
من كل مصدر. لا يشمل تلقائيًا أي عناوين جديدة ينشرها الموقع. تُجلب الملفات والصور والنصوص عند فتحها.
يعرض قارئ النص الفقرات والأبيات، وقد تختلف الزخارف والصور المضمنة عن نسخة الموقع.
المصادر الجديدة غير مصنّفة عمريًا وتتبع فلتر الملف الشخصي. الحفظ الدائم لها معطّل افتراضيًا.

فُعّلت أيضًا قراءة EPUB في مصدر «صفحات» الموجود. جرّب البحث عن «جريمة قتل في بيكاديلي».
إن غاب رابط EPUB المسموح به يظهر الكتاب غير متاح. لن يتحول القارئ إلى صفحة خارجية.
لم تتغير سياسات الوصول للمصادر القديمة الأخرى.

## اختبار شبكة الخادم

من مجلد المشروع في جهاز لينكس الذي يشغّل Docker، وبعد تحديث الكود مع إبقاء ملف `deploy/.env`
ومجلدات البيانات في أماكنها، نفّذ الأوامر التالية. استخدم إعدادات Compose نفسها التي تشغل مكتبتك الحالية.

```sh
cd deploy
docker compose up -d --build oneshelf
docker compose exec -T oneshelf python -m oneshelf.sources.check_collections --route direct adab starzmanga safahat
```

كل سطر ناجح يعرض عدد الوحدات ونوع المحتوى. يحاول الفحص البحث عن أول عنوان في الجدول لكل مصدر وفتح أول وحدة،
ثم يقرأ بنية EPUB أو يرسم الصفحة الأولى من PDF أو يتحقق من أول صورة وآخر صورة. يحذف ملفات الاختبار المؤقتة.
اكتب معرّفات أخرى من الجدول أو احذف الأسماء لفحص جميع المصادر المضافة وصفحات. قد يستغرق ذلك عدة دقائق ويستهلك بيانات.

ظهور `FAIL` لا يثبت حجبًا جغرافيًا. قد يكون السبب مهلة أو ملفًا محذوفًا أو رفضًا من الموقع.
إذا كان نفق WARP يعمل بالفعل حسب تعليمات README، أعد اختبار المصدر الذي فشل وحده، مثلًا

```sh
docker compose exec -T oneshelf python -m oneshelf.sources.check_collections --route warp starzmanga
```

الخياران `direct` و`warp` يثبّتان المسار لعملية الفحص فقط، حتى لو كان التحويل التلقائي مفعّلًا.
عند حذف الخيار يتبع الفحص الإعداد الحالي ويبدأ بذاكرة مستقلة. يفعّل ملف Compose الإضافي التحويل التلقائي لجميع
المصادر عند فشل الاتصال. لا تحتاج إلى إدراج المصادر يدويًا. لفرض النفق دائمًا لمصدر محدد، أضف
السطر الآتي إلى ملف `.env` داخل `deploy`، ثم تشغيل `docker compose up -d oneshelf` من ذلك المجلد.

```dotenv
ONESHELF_WARP_SOURCES=starzmanga
```

افصل المعرّفات بفواصل. يقبل الإعداد معرّفات الجدول و`safahat` فقط. اتركه فارغًا لتتبع المصادر الوضع العام.
يمكن تثبيت نور بوك على النفق بالأمر `ONESHELF_NOORBOOK_WARP=1`. احذف الاختيارات الإضافية عند إيقاف النفق.
يشمل التوجيه فحص DNS ومضيفات الصور والملفات المسموح بها للمصدر المختار. تعطل النفق يوقف طلبات المصدر المثبّت يدويًا فقط.
لا يضمن WARP بلد خروج محددًا. لا يُستخدم لتجاوز تسجيل الدخول أو الاشتراك.

## الفهرس وعينات البحث

| رقم الملف | المصدر | المعرّف | الإدخالات | القراءة | عينة |
|---|---|---|---:|---|---|
| 7 | MangaPark | `mangapark` | 1 | صور | Wúmiǎn zhī Yā |
| 20 | مانجا ستار | `starzmanga` | 10 | صور | Lord Of The Truth Fan Webtoon |
| 27 | WuxiaBox | `wuxiabox` | 3 | نص في قارئ EPUB | My Profession Can Be Infinitely Upgraded |
| 28 | WuxiaSpot | `wuxiaspot` | 5 | نص في قارئ EPUB | In the universe online game, I can specify the drop |
| 35 | رواياتي | `rwayati` | 8 | نص في قارئ EPUB | الساعة 12 |
| 47 | الديوان | `aldiwan` | 39 | نص في قارئ EPUB | يا رب إن عظمت ذنوبي كثرة |
| 54 | أدب | `adab` | 40 | نص في قارئ EPUB | الليل |
| 62 | ناشري | `nashiri` | 18 | PDF | آيات "قُل" في القرآن الكريم المعنى والدلالة (دراسة تداولية) |
| 78 | إصدارات مكتبة الإسكندرية | `bibalex` | 11 | PDF | أمن الطاقة في منطقة الشرق الأوسط وشمال إفريقيا: بين تحديات الواقع وخيارات المستقبل |
| 80 | السمندل · Samandal | `samandal` | 10 | PDF | Samandal Comics - السمندل - Issue#01 |
| 81 | كوميكس الويبو · WIPO Comics | `wipocomics` | 2 | PDF | Patents Comic Book |
| 82 | بي إتش ويل · BH WELL | `bhwell` | 16 | PDF | [Issue 1] When Nicotine Attacks: Fight the Crave |
| 103 | American Literature | `americanlit` | 41 | نص في قارئ EPUB | The Monkey's Paw |
| 106 | Harry Potter and the Methods of Rationality | `hpmor` | 1 | نص في قارئ EPUB | Harry Potter and the Methods of Rationality |
| 107 | The Wandering Inn | `wanderinginn` | 1 | نص في قارئ EPUB | The Wandering Inn |
| 108 | Worm · Parahumans | `worm` | 1 | نص في قارئ EPUB | Worm |
| 109 | Scribble Hub | `scribblehub` | 4 | نص في قارئ EPUB | The Deep Breath |
| 110 | Honeyfeed | `honeyfeed` | 11 | نص في قارئ EPUB | My Sister's Royal Ending: Volume 1 |
| 120 | Planet eBook | `planetebook` | 81 | EPUB | Adventures of Huckleberry Finn, The |
| 122 | Read Paper Republic | `paperrepublic` | 38 | نص في قارئ EPUB | Four Poems by 玉珍 Yu Zhen |
| 127 | East of the Web | `eastweb` | 14 | نص في قارئ EPUB | Wild Weeds |
| 137 | Global Grey | `globalgrey` | 23 | EPUB | Christmas in Ritual and Tradition |
| 161 | The Abominable Charles Christopher | `charles` | 1 | صور | The Abominable Charles Christopher |
| 168 | JICA Manga | `jica` | 5 | PDF | South Sudan – Sports |
| 179 | What is Humanosphere? | `humanosphere` | 2 | PDF | What is Humanosphere? – Vol. 1 |
| 181 | Yanmar History Comics | `yanmar` | 3 | صور | Chapter 1 Magokichi Yamaoka and the Beginning of Yanmar. |
| 182 | مانجا IEEE Women in Engineering | `ieeewie` | 14 | PDF | Riko-chan and Bruno: Barking Up The STEM Tree |

## نطاق التحقق والصيانة

- اختُبرت عينات الجدول عبر عميل OneShelf في بيئة تطوير سحابية تستخدم وسيط الشبكة الخاص بها. لم يُختبر اتصال السعودية.
- يتضمن `backend/oneshelf/settings/collections.json` بيانات وصفية فقط. كل معرّف عمل ثابت ومشتق من عنوانه عند الإدراج.
  قبل إضافة عمل، تحقق من مسار القراءة واسم المضيف واللغة وحقوق الاستخدام، وأعد تشغيل الفحص. لا تضف روابط صفحات تسجيل الدخول.
- تُقرأ فهارس الفصول عند تحديث العمل، باستثناء WuxiaBox وWuxiaSpot حيث ثُبّت عدد الفصول بعد التحقق من تسلسل روابط صفحات الفهرس.
  مجموعتا MangaPark وScribble Hub محدودتان بأعمال ظهرت بدايتها في الفهرس. فحص عينة لا يضمن استمرار كل فصل أو صفحة.
- تحفظ OneShelf الملفات الأصلية في ذاكرة التخزين المؤقت للقراءة. يُحوَّل النص العام إلى EPUB عند الطلب بعد استبعاد السكربتات
  وتشفير النص كـ XML. لا تتضمن حزمة الكود الكتب أو صور الفصول أو ملفات تعريف الارتباط.
- لكل مصدر قائمة مستقلة بالمضيفات المسموحة. تمر الطلبات عبر فحص عناوين الشبكة وملف robots.txt مع طلب واحد متزامن
  وبحد أقصى طلب كل ثانيتين لكل مضيف أو أبطأ إذا تطلب الموقع ذلك. تظل حقوق المحتوى لأصحابه.
