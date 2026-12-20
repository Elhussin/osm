# R10 — مسار البيع النقدي

2026-11-16 — ADR0064/T145: أغلقت R10-M07 وR10 في نطاق البيع والمحاسبة والمخزون المحلي وفق فصل ADR0056. نجحت18 حالة مختلفة ذات صلة (16 PostgreSQL و2 متصفح، منها4 جديدة و14 انحدار)، مع العميل والوصفة دون صورة، خصمي البند والإجمالي، الحجز والتحصيل الجزئي والكامل ومنع الزيادة والتسليم الجزئي والكامل والمرتجع ورد النقد وتصحيحه والجرد المطابق. مثال القبول186.30 ريال، مرتجع93.15 وجرد193.15 شامل عهدة100؛ ذمة صفر ومطابقة المخزون والقيود، وثبات جرد الوردية السابقة عند الرد من وردية لاحقة. راجعت4 صور سطح1440 وهاتف390 دون JS. إنشاء المصدر المالي في الاختبار فقط بعزل بوابة الإصدار مع إثبات رفضها افتراضيًا؛ لا دورة إصدار إنتاجية أو اعتماد هيئة. حاوية8100 القائمة سليمة دون تغيير تطبيق أو ترحيلات أو بيانات تشغيل. التالي R11 لتحديد مراحل المشتريات والجملة والآجل والتحصيل؛ R13 والربط الرسمي وR14 للتحقق المستضاف باقية غير مكتملة.

2026-11-15 — ADR0063/T144: اكتملت واجهة اعتماد المرتجع ورد النقد معًا وتصحيح آخر مرتجع نافذ، مع سجل وتفاصيل مرتبطة بالأصل ومطابقة الصندوق. تأكيد صريح ومعاينة موقعة لمدة15 دقيقة؛ تغيّر المرتجعات يستلزم معاينة جديدة، واسترجاع الطلب الناجح لا يكرر الأثر حتى بعد الإغلاق/التصحيح. نجحت22 حالة مختلفة ذات صلة (18 PostgreSQL و4 متصفح، منها12 جديدة و10 انحدار)، مع CSRF والعزل وسحب الصلاحية وسجل20 بالصفحة وإخفاء بيانات التدقيق وفصل الدفتر؛ راجعت6 صور للهاتف390 دون JS وسطح1440. المحاولة الفاشلة T143 محفوظة. حاوية8100 محدثة وسليمة دون ترحيلات أو بيانات تشغيل تجريبية. أغلق return_posting_ui وlinked_partial_returns؛ التالي complete_local_cash_sale، وتبقى M07 وR10 مفتوحتين وبوابات R13 الرسمية مغلقة.

2026-11-15 — ADR0062/T142: اكتملت النواة الداخلية للمرتجع والرد النقدي معًا ذريًا، مع سجل تصحيح مستقل لآخر مرتجع نافذ، وربط المخزون بهوية التسليم وقيد بالمصدر وجرد الوردية. النطاق الحالي تحصيل كامل من صندوق واحد، وصالح للبيع فقط؛ يمنع التكرار والعكس العام الذي يضاعف المخزون/الرد. صححت قيمة البند لتطابق requested_gross بعد الخصومات، وكشف الاختبار خللًا أقدم في قيد الفاتورة مع التقريب السالب؛ أصلحه ترحيل أمامي0039 دون تعديل0007 أو إغلاق فجوة SDK. نجحت41 حالة مختلفة (9 حسابات خالصة،30 PostgreSQL،2 متصفح)، مع التزامن والتراجع والمنح والترحيل والدفعات/التسلسلات والصفرية والجرد التاريخي؛ المحاولات الفاشلة T139–T141 محفوظة. طبقت sales0037–0039/finance0012/inventory0005 والمنح وحاوية8100 سليمة دون بيانات بيع تشغيل تجريبية. التالي واجهة اعتماد/تصحيح المرتجع ورد النقد؛ linked_partial_returns وM07 وR10 مفتوحة والبوابات الرسمية R13 مغلقة.

2026-11-15 — ADR0061/T138: اكتملت مراجعة المرتجع الجزئي من التسليم الأصلي فقط: اختيار الكميات ومعاينة الصافي بعد الخصومات وضريبة المجموعات والتقريب ورصيد العميل القابل للرد أو الذمة بعد المقاصة. الحساب بالهللات ويغلق توزيع الأجزاء على الأصل، ولا يستخدم line_vat قبل خصم المستند أو يولد ردًا وهميًا بعد عكس التحصيل. نجحت16 حالة مختلفة (8 حسابات خالصة،6 PostgreSQL،2 متصفح) وراجعت صورتَي الهاتف390 دون JS وسطح1440. اختار المستخدم اعتماد المرتجع ورد المبلغ معًا ذريًا وللأصناف الصالحة للبيع فقط؛ التالف مؤجل. المعاينة لا تعتمد أو تحفظ مرتجعًا ولا تغير المخزون/الصندوق. حاوية8100 سليمة؛ التالي كاتب الاعتماد/المخزون/القيد/الرد الموحد واختبار عكسه، ثم واجهته ودورة البيع. linked_partial_returns وM07 وR10 لا تزال غير مكتملة، والبوابات الرسمية R13 مغلقة.

2026-11-15 — ADR0060/T137: اكتملت شاشة التسليم من الفاتورة مع حالة السداد والكميات المباعة والمسلّمة والمصححة والمتبقية، وتفاصيل الأصل والتصحيح وسجل20 عملية بالصفحة. الصلاحيات قبل الجمع والعد، وPOST يعيد فحص المصدر والكميات ويسترجع العملية السابقة دون تكرار حتى بعد التصحيح/رد النقد/العكس المالي. التصحيح بتأكيد صريح ولا يرد المبلغ أو يعيد حجز الكمية. نجحت16 حالة مختلفة ذات صلة (12 HTTP/PostgreSQL و4 متصفح، منها12 جديدة و4 انحدار)، مع CSRF وعزل وصلاحيات وهاتف390 دون JS وسطح1440؛ راجعت6 صور. حاوية8100 محدثة وسليمة وبياناتها محفوظة؛ لا ترحيلات أو تفعيل فوترة أو بيانات بيع تشغيل تجريبية. M07 وR10 مفتوحتان؛ التالي المرتجعات الجزئية المرتبطة بالأصل ثم اختبار دورة البيع المحلية كاملة.

2026-11-15 — ADR0059/T136: اكتملت نواة التسليم الجزئي والكامل بعد السداد الكامل حسب اختيار المستخدم، بربط كل صرف بحجز الطلب وهويته المخزنية، وتوثيق تسليم الخدمات دون مخزون وهمي. التصحيح اللوجستي الكامل سجل مستقل يعيد المخزون دون إعادة حجز أو فتح الكمية للتسليم مجددًا؛ ليس مرتجعًا ماليًا أو رد مبلغ. حراس PostgreSQL تمنع تجاوز المباع والسجلات الناقصة وتعديل/إلحاق بنود بعد الإغلاق والصرف المنفصل عن تسليم الطلب. نجحت22 حالة ذات صلة (14 جديدة و8 انحدار)، مع عزل وصلاحيات وتزامن وتراجع ومنح وترحيل محافظ. المحاولتان الفاشلتان T134/T135 محفوظتان. طبقت0035/0036 والمنح وحاوية8100 سليمة دون بيانات تشغيل تجريبية. M07 وR10 مفتوحتان؛ التالي شاشة التسليم، ثم المرتجعات الجزئية واختبار الدورة المحلية كاملة. بوابات الفوترة الرسمية باقية R13.

2026-11-15 — ADR0058/T133: اكتملت مطابقة الصندوق للوردية مع المقبوضات والردود والقيود المرتبطة والجرد المحفوظ وتاريخ التسليم. تفاصيل الدفتر لصلاحيتها فقط، والقيود الأخرى في الفرع للمراجعة دون إضافتها للمتوقع. ثبت عدم تغير الجرد الأصلي عند رد المبلغ من وردية لاحقة وثبات نافذة المراجعة عند وقت الجرد، مع اعتماد فرق صريح دون قيد تلقائي. نجحت50 حالة مختلفة ذات صلة (46 PostgreSQL و4 متصفح، منها14 جديدة و36 انحدار)، وراجعت صور الهاتف390 دون JS وسطح1440. حاوية8100 محدثة وسليمة وبياناتها محفوظة؛ لا ترحيلات أو فتح فوترة/إرسال رسمي. أغلقت M06 محليًا بأدلة T126–T128/T132/T133؛ التالي M07 التسليم والمرتجعات واختبار دورة البيع كاملة، وR10 لا تزال in_progress.

2026-11-15 — ADR0057/T132: اكتملت شاشة التحصيل النقدي وسجل الدفعات والعكس الكامل، وسندا القبض والرد للقراءة والطباعة، مرتبطة بالمستند المالي المرحّل. الصلاحيات والاختيارات مقيدة بالفرع والعهدة، وإعادة الطلب تسترجع السند بعد إغلاق الوردية دون تكرار. السند يخفي البيانات الطبية والشخصية وأسباب التدقيق والحسابات، والمستند المعكوس يظهر رصيد تحصيل صفرًا. نجحت14 حالة مختلفة ذات صلة (10 HTTP/PostgreSQL و4 متصفح)، مع هاتف390 دون JS وسطح1440 ومعاينة الطباعة؛ الصور راجعت بصريًا والمحاولات الفاشلة في تجهيز المتصفح محفوظة T129–T131. حاوية8100 محدثة وسليمة؛ لا ترحيلات أو فتح إنشاء/إصدار الفواتير أو بيانات تشغيل تجريبية. التالي مطابقة الصندوق؛ M06 لا تزال مفتوحة.

2026-11-15 — T126–T128: اكتملت النواة الداخلية للتحصيل النقدي والعكس مع63 حالة PostgreSQL مختلفة ناجحة (14 جديدة و49 انحدار)، وترحيلات ومنح وحاوية8100 سليمة. تبقى M06 مفتوحة لشاشة الدفع والإيصال ومطابقة الوردية؛ الإصدار والإرسال والتصحيح الرسمي لم تُفعّل. لا دفعات أو قيود فعلية أضيفت إلى بيانات التشغيل أثناء الاختبار.

2026-11-15 ADR0056: M05 local invoice/accounting core accepted using retained T066/regressions. Unfinished official_validation/final_artifact_atomic_completion moved intact to R13-M01; fiscal gates unchanged. M06 in_progress: internal partial/full cash collection and full reversal, explicit JE payment source, cash/receivable lines and shift-derived expected cash under atomic services/SQL. Dedicated payment UI/receipts and reconciliation workflow remain pending; do not claim complete M06 or operational fiscal selling from internal fixtures.

### نواة الفاتورة والقيد — مكتملة داخليًا وفق ADR0023 وT066؛ الإصدار مغلق وM05 مستمرة

- فاتورة ثابتة واحدة لكل طلب مؤكد، بأصل الطلب وإصداره ومعاينته وملف البائع وإعداد الفرع والفترة ولقطة مالية ومبالغ وبصمة داخلية؛ لا بيانات وصفة أو صورة أو ملف عميل شخصي.
- مصدر JournalEntry.invoice صريح، مع Invoice وJE والأسطر والعملية والتدقيق وعدادي INV/JE في معاملة واحدة؛ rollback كامل عند فشل الكتابة/التدقيق، وتكرار وتنافس دون استهلاك ترقيم إضافي. التسلسل المحاسبي والفاتورة مستقلان، ولا يدعي أي منهما EGS.
- PostgreSQL يرفض الفاتورة بلا قيد أو مصدرًا مختلطًا أو عدم مطابقة المصدر/المجاميع/حسابات الأسطر، حتى بعد flush سابق في معاملة خارجية. منح runtime تمنع تعديل/حذف المستندات أو هوية العداد. ترحيل إضافي يحفظ القيود اليدوية والطلبات السابقة والعزل عن public.
- عكس محاسبي كامل أحادي مرتبط بالأصل بقيد جديد ولقطات مقلوبة، مع فترة مفتوحة وحسابات أصلية ولو عطلت. رفض العكس العام لقيد الفاتورة وإلغاء طلبها حتى بعد العكس؛ لا تحرير مخزون أو حذف أو بديل تلقائي.
- قراءة مالية تاريخية بصلاحية الفرع دون ملف طبي، وإخفاء الحسابات عن الكاشير، وHTTP GET فقط وCSRF ومتصفح RTL. الإصدار والتصحيح مغلقان افتراضيًا، ولا مفاتيح UI/بيئة لتجاوزهما؛ اختبارات النواة تعزل البوابة فقط ولا تثبت الامتثال.
- تبقى هوية الفاتورة الضريبية ونوعها وحقول مشتريها وXML وSDK الإيجابي/السلبي وQR والشهادات والبيئة والربط والإشعارات في بواباتها. لا يغلق M05 أو يفعل إصدارًا فعليًا نجاح هذه النواة وحده.

### قبول الجزء الأول من M05 — إعداد الترحيل ومعاينته مكتمل محليًا وفق T064؛ M05 مستمرة

- إعداد لكل فرع بإصدارات وتاريخ بدء وسبب ومفتاح طلب، مع حسابات ذمم وإيراد وضريبة وتقريب صريحة، وتصنيف وطبيعة وأجداد نشطة. لا حساب صندوق بدل الذمم أو إعدادات مفترضة؛ الحظر لا يرجع لإعداد قديم.
- تفويض مركب وإعادة تفويض قبل replay، ومنع الإصدار القديم والتنافس والتكرار وrollback عند فشل التدقيق، وقيود PostgreSQL ومنح تمنع تعديل/حذف الإعداد تحت runtime. ترحيل إضافي يحفظ الطلبات ولا يضيف الجدول إلى public.
- إسقاط مالي محدود للطلب المؤكد دون تحميل بيانات الوصفة أو الصورة؛ نطاق الشركة والفرع ورابط العميل الحالي. الحسابات تظهر مع ledger.read فقط، دون توسيع قوالب الأدوار.
- حساب من لقطة السعر المؤكد دون إعادة تسعير، وتاريخ المعاينة اليوم ولو تأكد الطلب سابقًا. رفض مستقبل أو ملف/تصنيف متغير أو فترة مغلقة أو حجز ناقص أو حساب معطل، ومطابقة رؤوس المبالغ وإعادة الحساب. التقريب الموجب دائن والسالب مدين، والمستند الصفري مرفوض لهذا المسار.
- المعاينة لا تكتب قيدًا أو حركة أو فاتورة، وcan_issue_invoice/can_submit_to_zatca=false. HTML/CSRF وواجهة RTL للهاتف وسطح المكتب دون JavaScript. تبقى الفاتورة الثابتة والترحيل الذري والترقيم والعكس وXML والتحقق الرسمي بقية M05؛ لا تغلق المرحلة بهذه المعاينة.

### قبول M04 — مكتملة وفق ADR0021 وT060/T061
- يختار العميل من ملفه حتى بلا وثيقة/معرف خارجي؛ الفرع والعميل والوردية ثابتة للطلب. المسودة بتاريخ اليوم ومن معاينة M03 مرتبطة بالعميل، ولا تحجز أو تقبض أو ترحل.
- لقطة عميل وإصدار وصفة من العميل والفرع نفسيهما؛ الصورة اختيارية، وعدسة التصنيع تحتاج قياسات فعلية. لا كشف لتاريخ وصفة عند سحب prescription.read ولو حذف الربط من إصدار أحدث.
- التأكيد بعهدة الوردية المفتوحة دون تسليم معلق وصلاحية invoice.confirm، ويعيد مراجعة البيانات والتسعير والتصنيف والفحص. التغيير يرفض حتى مسودة جديدة، ويحمي إصدار التعديل عبر مراحل التسعير والمراجعة.
- حجز جميع البنود المخزنية بكمية ووحدة ودفعة/تسلسل عند الحاجة أو rollback لكل أثر. الخدمة/التصنيع بلا رصيد وهمي؛ صرف المخزني وتنفيذ غير المخزني يثبتان في M07. لا صلاحيات مخزون عامة ضمنية للكاشير؛ الخدمات اليدوية لا تغير الحجز المرتبط.
- إلغاء محفوظ يحرر الحجز الكامل ولا يحتاج وردية مفتوحة، ويرفض صرفًا/تغييرًا سابقًا. يضاف منع إلغاء فاتورة مرحّلة عند M05؛ المرتجع المالي ليس هذا الإلغاء.
- تكرار وإصدار وتنافس آخر كمية وتأكيد متكرر، ومفاتيح فرعية لا تتبنى عمليات قديمة، وrollback عند فشل التدقيق، وقيود PostgreSQL ومنح runtime وترحيل إضافي يحفظ تاريخ M03.
- نطاق شركة وفرع وعميل ووصفة قبل العدد والصفحات وlookup، وCSRF وحقول مزورة، ومتصفح سطح مكتب وهاتف دون JavaScript. لا إغلاق قبل نجاح الأدلة المطلوبة.

اكتملت M03 التقنية بتاريخ2026-11-11 وفق ADR0020 وT057/T058:347 حالة شاملة على CI42977551766 للكود c19ec3f. قرار الخصم هو البند ثم الإجمالي، على السعر النهائي الشامل عند الانطباق. التنفيذ الحالي تصنيفات بإصدارات ومعاينات ثابتة وشاشاتها دون إصدار فاتورة أو ترحيل. القواعد المختارة وحدود الدعم في zatca/CALCULATION_RULES.md، والدليل الفعلي في TEST_LOG. لا إغلاق Z01/Z02 أو اعتماد قانوني من اختبارات الحساب.

قبول M03 التقني: أمثلة الحساب الرسمية والحدود والتقريب وتوزيع الخصم، مصادر مثبتة البصمة وربط حقول المبالغ، تصنيف صريح وتاريخي وحظر المجهول للمنشأة المسجلة، حفظ اللقطة رغم تغييرات لاحقة، صلاحيات الشركة/الفرع/العميل وreplay والتزامن وrollback ومنح PostgreSQL وترحيل إضافي، وHTML/CSRF ومتصفح سطح المكتب وهاتف دون JavaScript. رفض السلة إذا تجاوز فرق السعر النهائي ±هللة واحدة حد دعم معلن؛ الفوترة وSDK والتحقق الكامل والبيئة والمصفوفة الفعلية بوابات لاحقة.

بدأت2026-11-11 بعد اكتمال R09 وفق T050. لا يغلق R10 بتعريف صندوق أو تشغيل وردية فقط. العمل متصل بالإنترنت أولًا؛ الأجهزة Q03/Q04 مؤجلة، ونموذج Q05 محسوم: وردية للصندوق بعهدة كاشير وتسليم موثق.

اكتملت M01 وفق T051/T052 وM02 وفق T054/T055 وM03 وفق T057/T058 وM04 وفق T060/T061. التالي M05؛ تبقى M05–M07 معلقة وR10 in_progress. أحدث تحقق كامل368 حالة على CI42997368170 للـcommit266bbebcd46114f605d84dd947a9ba2270ff14cd.

| الخطوة | المخرج | التبعيات |
|---|---|---|
| R10-M01 | تعريف صناديق البيع وربط الفرع والحساب النقدي وتاريخ الإعداد | R09 |
| R10-M02 | فتح وردية للصندوق وعهدة الكاشير وتسليم مقبول من الطرف الآخر وإغلاق وجرد وفروقات | M01 |
| R10-M03 | مصفوفة تصنيف ضريبي ومبالغ وتقريب وخصومات ولقطات بيانات الفوترة وفق المصادر الرسمية | M01 |
| R10-M04 | طلب نقدي بعميل ووصفة ثابتة وتسعير وحجز ومراجعة قبل التأكيد | M02, M03 |
| R10-M05 | إصدار فاتورة محلية ثابتة وترحيل محاسبي أحادي وبوابات استعداد ZATCA | M04 |
| R10-M06 | دفعات جزئية ووسائل تحصيل وربط الوردية وقيود وإيصالات ومنع زيادة التحصيل | M05 |
| R10-M07 | تسليم وصرف ومرتجع وإشعار وعكس ومطابقة مسار الكاشير كاملًا | M06 |

## قبول M01 — مكتملة وفق ADR 0018 وT051/T052
- صندوق داخل مخطط الشركة؛ فرع ورمز وحساب نقدي ثابتة. الرمز فريد داخل الفرع، والحساب مخصص لصندوق واحد حتى بعد تعطيله؛ لا تبديل صامت لعهدة قديمة.
- الحساب أصل بطبيعة مدينة، حساب ترحيل نشط وأجداده نشطة؛ لا حساب بمجرد تشابه رقم أو اسم، ولا seed مالي من legacy. SAR إعداد العملة الحالية؛ لا توليد رصيد أو قيد أو فاتورة من تعريف الصندوق.
- إدارة الإعداد تحتاج company.manage وledger.read وledger.post مع payment.read ووصول صريح للفرع. قوالب الأدوار لا تتغير؛ company_admin أو accountant منفردًا أو superuser لا يكفي.
- قوائم وبحث وعد وصفحات وlookup مقيدة بالفروع قبل أي حد؛ لا فرع أو شركة أخرى من حقول مزورة. اختيارات الفرع من النطاق المصرح، والحساب يبحث برمز بدل تحميل كامل الدليل.
- تغيير الاسم والتفعيل والتعطيل بإصدار متوقع وسبب ومفتاح طلب وتاريخ ثابت قبل/بعد؛ إعادة تفويض حتى replay، ورفض اختلاف المحتوى والتكرار والتنافس وrollback عند فشل التدقيق.
- PostgreSQL يثبت الوحدانية وقيود السجل والمنح التي تمنع تعديل الهوية/الحذف وتغيير العمليات؛ ترحيل إضافي يحفظ التاريخ الحالي ولا ينشئ جداول في public. HTML/CSRF ومتصفح RTL لسطح المكتب والهاتف دون JavaScript.

## البوابات التالية
M02 يعيد فحص إعداد الصندوق والحساب والأجداد قبل الفتح والتسليم، ويمنع تعطيل صندوق ذي وردية open/review أو تسليم معلق؛ التنفيذ والدليل في ADR0019 وTEST_LOG. لا تعد M01 السابقة وحدها إثبات هذه الحماية أو تنفيذ وردية أو تحصيل.

### قبول M02 — مكتملة وفق ADR0019 وT054/T055
- وردية مفتوحة واحدة لكل صندوق، بعهدة موظف مخول في الفرع. فتح بمبلغ عهدة مضبوط وسجل ثابت؛ لا إنشاء إيراد أو رصيد دفتر بالحدس من الجرد الفعلي.
- التسليم طلب محفوظ من الحائز إلى موظف صالح، ثم قبول المستلم بعد إعادة التفويض. تبقى هوية الطرفين والوقت والمبالغ والجرد محفوظة، ولا يعيّن المتصفح كاشيرًا أو فرعًا غير مخول.
- الإغلاق يجمد المتوقع والمعدود والفرق بتاريخ محفوظ؛ المتطابق يغلق مباشرة والفارق ينتظر اعتماد مشرف بـpayment.reverse مع القراءة/التسجيل في الفرع. يستطيع المشرف إلغاء تسليم معلق وتقديم الجرد عند سحب صلاحية الحائز دون تقمصه. الاعتماد مستقل حتى لو كان الحائز مخولًا؛ لا فصل إلزامي لشخصين في هذه النسخة ولا تسوية دفتر تلقائية.
- ذرية وتكرار وإصدار وتنافس الفتح/التعطيل والتسليم/الإغلاق، ومنع حذف وردية أو محو عهدة. PostgreSQL وHTTP ومتصفح للكاشير والمدير والعزل والهاتف دون JavaScript. ربط دفعات البيع بالوردية وإعادة المطابقة مع التحصيل يثبت مجددًا في M06.

حسم Q10 إدخال سعر التجزئة النهائي شاملًا للضريبة عند انطباقها، وخصم البند ثم الإجمالي. اكتملت معاينة الحساب التقنية في M03 ضمن القواعد والحدود الموثقة؛ تبقى Z01/Z02/Z04 لاعتماد الفوترة والتصنيف الفعلي والتحقق الرسمي، ولا نسبة موحدة مفترضة للبصريات أو التأمين. البيانات الفعلية للمنشأة والشهادات والبيئة والإرسال تحتاج بوابات مستقلة؛ الاختبار المحلي ليس امتثالًا أو اتصالًا بالهيئة.

M04–M07 تحتاج لقطات ثابتة وفشل وتنافس ومنع تكرار وعكس محفوظ، ومطابقة المخزون والدفتر والتحصيل والوردية في تدفق متصفح كامل. لا استدعاء شبكة داخل قفل قاعدة أو آثار مالية في save(). الحسابات الوسيطة والإيراد/الضريبة/المرتجعات تعين صراحة قبل الترحيل ولا تستنتج من رموز قديمة.

### معايير M03–M07 وحالة تحققها
بدأ التحضير بتنزيل ملفي XML Standard وData Dictionary وتثبيت بصمتيهما؛ ثم ربطت قواعد مختارة واختباراتها في M03 وفق CALCULATION_RULES وT057/T058، وأغلقت M04 وفق T060/T061. لا SDK من هذا العمل؛ Z01 جزئية إلى تحقق المستند الكامل، وM05–M07 لم تنفذ بعد.

- M03 — مكتملة تقنيًا وفق T057/T058: تثبيت المصادر وخريطة قواعد وأمثلة مختارة، وتصنيف صريح بإصدارات، ومبالغ Decimal وتوزيع خصم وتقريب قابل لإعادة الحساب، ومنع معاينة المنشأة المسجلة بتصنيف مجهول. سعر التجزئة المدخل نهائي شامل الضريبة عند انطباقها؛ تفصل مكوناته دون إعادة تفسير أسعار الكتالوج الصافية. اختبرت الأسعار والتصنيفات والتحويل والخصمين والتقريب ضمن ADR0020، وبقي اعتماد المصفوفة الفعلية وXML/SDK والفوترة بوابات مستقلة.
- M04 — مكتملة وفق T060/T061: طلب بإصدارات يربط العميل المصرح ووصفة بإصدارها وصورتها الاختيارية دون اشتراط الصورة؛ لقطة الصنف والوحدة والسعر والتصنيف. تأكيد يعيد التسعير والتفويض وتوفر المخزون، وحجز صحيح أو rollback كامل، وإلغاء يحرر المتبقي دون محو التاريخ. لا حجز وهمي للخدمة أو التصنيع، ولا صلاحية مخزون عامة للكاشير، ولا تبنٍّ لمفتاح تابع قديم.
- M05: ترحيل واحد للفاتورة ومحاسبتها ومراجع أصل الطلب، ورفض فترة مغلقة أو إعداد ضريبي/محاسبي ناقص؛ بيانات ومبالغ ثابتة لا تعاد كتابتها بعد الإصدار. أرقام الفاتورة والقيود ومعرفات EGS منفصلة؛ بوابات الربط/SDK/البيئة محفوظة ولا تتحول المحاكاة إلى إرسال فعلي.
- M06: دفعات جزئية متعددة لا تتجاوز المستحق، ومفتاح يمنع تحصيلًا أو قيدًا مكررًا، وربط النقد بالوردية والعهدة الصحيحة. تصحيح بعكس محفوظ وصلاحية صريحة؛ فشل التدقيق أو الترحيل يلغي المعاملة كاملة، ولا حذف لتحصيل سابق. مطابقة مستقلة للفواتير والدفعات والدفتر والوردية.
- M07: تسليم على المحجوز وصرف هوية الدفعة/التسلسل المطلوبة، ورفض المنتهي أو تجاوز المتاح. مرتجع جزئي مرتبط بالأصل لا يتجاوز المسلم/المدفوع القابل للرد، مع مستند عكسي وحركات وقيود محفوظة. تدفق متصفح نقدي كامل يشمل الفشل والتكرار والتزامن، ومطابقة الرصيد والذمم والمخزون والجرد قبل إغلاق R10؛ قبول الجهاز الفعلي مستقل عند حسم Q03/Q04.
# متابعة M05 — تعريف المستند ومرشح XML، 2026-11-11

قبول ADR0053/T120 مكتمل في نطاق القيم الخالص: رأس ومصدر ومرشح ومطالبة ثابتة، نية طلب لا تضم الرأس المتحرك، CAS منفصل، استرجاع ملف مطابق عند فقد الرد حتى بعد رأس لاحق/مستنفد، ورفض تناقض الرأس/الحجز/الهوية/المطالبة دون إصلاح صامت أو عداد جديد.30 حالة مختلفة ناجحة على Windows/Linux، منها14 جديدة وتوافق XML افتراضي للمستند الثاني؛ لا DB أو SDK أو صلاحيات/تزامن أو تثبيت فعلي من هذا الاختبار. نقاط الإكمال الرسمية حسب النوع غير معتمدة وجميع أعلام السلطة false. التالي تخزين إضافي وربط مصدر مفوض وحراس PostgreSQL مع إثبات فعلي قبل تحرير الحجز؛ التفاصيل zatca/FINAL_ARTIFACT_LIFECYCLE.md.

متابعة2026-11-14 — ADR0052/T119: اكتمل نطاق قابلية التحقق المحلي بمحلل وفحص مثبتين و60 حالة مختلفة منها5 PostgreSQL، مع تشغيل Windows/native Linux. اختار المستخدم المحلي الآن؛ CI الكامل وموارده مؤجلان R14-M01 ولا يحتسبان نجاحًا. التالي عقد دورة الملف النهائي والمطالبة والسلسلة، دون تخفيف شروط التوافق/الثقة الرسمية أو فتح إصدار/إرسال. تفاصيل التحقق في verification/README.md؛ لا تعديل لكود الأعمال أو ترحيل جديد.

متابعة التدقيق2026-11-14: اكتملت المراجعة المحلية T117 بتغطية521 حالة مختلفة (518 نجاحًا في الإعادة الكاملة و3 مهلات سكون أعيدت ونجحت T116)، و46 متصفحًا و48 سياسة T111؛ ليست تشغيلًا واحدًا ناجحًا بلا انقطاع أو CI. حد shm512MB وخادم audit-db المستقل يعالجان مورد الاختبار وعزله، ولا يغلقان اعتماد الهيئة أو lifecycle/ICV/PIH. التالي قابلية إعادة التحقق على checkout نظيف وفق VALIDATION_AUDIT.md ثم بوابات الملف النهائي والأدلة الرسمية؛ M05 in_progress وM06 pending دون تخفيف شروط الإغلاق.

قبول مرحلة الحجز ADR0032: حجز دائم واحد لوحدة اختبار ومطالبة أولى لازمة، واستئناف بإصدارات محفوظة وCAS ورفض العامل القديم في SQL، ومنع abandonment ومرشح counter/PIH اليدوي بعد الحجز؛ تفويض وتكرار وتزامن وrollback وحراس ومنح وترحيل محفوظ. لا ICV/PIH أو release/finalization أو توقيع. عند إكمال المحرك يجب إتاحة التالي فقط بعد artifact ثابت وإثبات السلسلة، مع fence في معاملة التثبيت؛ الحجز وحده لا يغلق M05 أو T069.

قبول سجل المستند التحضيري ADR0031: UUID مستقل ونوع/بصمة ووقت ومصدر ووحدة متطابقة، سجل جارٍ واحد وخلف واحد بعد إلغاء تحضير ثابت ومفوض؛ لا تعديل الفاتورة أو القيد/الحجز أو استهلاك ICV. إثبات PostgreSQL للصلاحيات والتكرار والتنافس وrollback والحراس والمنح والترحيل، ومرشح XML تشخيصي ثابت يرفض التحضير الملغى. لا provider rejected بلا دليل، ولا إلغاء قبل توليد مسموح بعد بدء سلسلة مستقبلية؛ يجب إضافة حارس ذلك قبل تنفيذ محرك التوليد. لا HTTP/SDK/توقيع أو امتثال من هذا الجزء.

قبول سجل الإعداد ADR0030: مصدر شركة/فرع/ملف ضريبي مسجل وإصدار متوقع، هوية وserial تلقائيان ثابتان، وحدات متعددة ورمز فريد داخل الفرع والنطاق، provider.configure+invoice.read والكتابة company.manage، وتكرار/تزامن/rollback وإعادة تفويض، وحراس PostgreSQL ومنح runtime وترحيل إضافي بلا public أو تغيير تاريخ مالي. لا active/شهادة/سلسلة/HTTP أو إنتاج ضمن السجل. نتيجة التنفيذ الفعلية في TEST_LOG، وتبقى T069 وM05 مفتوحتين.

قبول العقد الخالص ADR0028: هوية وحدة مستقلة عن الصندوق والوردية، وسياق شركة/فرع/VAT ونطاق داخلي، وخطة UUID مستقلة عن المصدر المحاسبي ومرجع بديل مختلف ووقت صريح، ومسار واضح حسب النوع وflags مغلقة. هذا ليس سجل EGS أو تخصيص عداد/PIH أو تحقق عضوية وصلاحية actor؛ تتطلب قيود التوليد والتزامن والعزل PostgreSQL في الجزء التالي. تفصيل المصادر والحدود والتدرج في zatca/EGS_CONTRACT.md؛ T069 مستمرة.

معيار عرض التاريخ ADR0027: تفويض الفاتورة قبل العد والصفحات، عشر محاولات، حالات الفراغ والحالات الثلاث، تفاصيل محدودة مع بصمة ملتفة للهاتف وHTML دون JavaScript. لا عرض report/أسرار/سبب أو إجراء كتابة/SDK/اعتماد، وGET بلا آثار وPOST405. اختبارات PostgreSQL/HTTP ومتصفح فعلية قبل إغلاق هذا المعلَم وحده؛ تبقى فجوة T069.

معيار جزء الحفظ ADR0026: محاولة ثابتة ومفتاح طلب وبصمة وسياق تشخيصي وتدقيق، لا كتابة مالية أو مخزنية؛ SDK خارج القفل وإعادة تفويض قبل الحفظ، وتنافس يحفظ محاولة واحدة وrollback كامل، ورفض تعديل/حذف/ربط تقرير خاطئ وflags إنتاج في PostgreSQL، وترحيل يحفظ البيانات السابقة. لا اعتماد ضريبي أو تخصيص تسلسل EGS أو فتح إصدار من السجل. تتبع التحقق الفعلي في TEST_LOG.

جزء تابع وفق ADR0025: تقرير تشخيصي داخلي يربط الفحص ببصمة وحجم bytes القياسية ومعرف الفاتورة وإصدار وبصمات SDK؛ لا يقبل تقريرًا مستوردًا أو عينة توقيت معدلة. معيار القبول: التفويض قبل SDK، منع تشغيله داخل معاملة، ثبات التقرير، اختلاف البصمة بتغير سياق EGS، تمييز failed/blocked وعدم كتابة مالية/مخزنية. ليس تخزين اعتماد أو ربط تفعيل الإنتاج؛ تبقى بوابات T069 كما هي.

معايير الجزء الداخلي: اختيار صريح للأفراد أو المنشأة السعودية المسجلة؛ حقول المشتري التجاري وتاريخ التوريد ووسيلة السداد مطلوبة للنوع القياسي؛ إصدارات ثابتة وتكرار وتزامن وrollback وصلاحيات وCSRF؛ ربط آخر إصدار بالطلب والفاتورة مع حراس PostgreSQL؛ إبقاء التاريخ السابق دون إعادة تصنيف. XML حتمي من اللقطة المالية يعيد التحقق من الحسابات ويحفظ الخصومات والوحدة وكمية أساس السعر والتقريب السالب، ويرفض السياقات غير المدعومة والمدخلات غير المتسقة. لا كتابة مالية/مخزنية أو اتصال داخل الأقفال. تحقق محلي T068؛ القبول الرسمي لم يكتمل.

T069: الحزمة المحلية3.0.8 ترفض التقريب السالب، ولا يوقع signer وقت UTC بلاحقة Z. عينة التوافق المعدلة ليست الناتج القياسي أو شهادة هيئة. راجع zatca/SDK_COMPATIBILITY.md والتقريرين المنقحين. المستخدم لا يملك حزمة أحدث وطلب توثيق الفجوة؛ official_validation متعذر وM05 مستمرة، والإصدار والتصحيح والإرسال مغلقة. التالي تحقق المرشح القياسي بأداة مناسبة وربط نتيجة التحقق بالمستند قبل الإصدار؛ لا تقدم M06 بوصف M05 مكتملة.


قبول تثبيت مدخل التوليد ADR0034: XML غير موقع مشتق من المصدر والتحضير، مع ICV الأول وPIH الابتدائية دون مدخلات تسلسل من العميل، وتخصيص أحادي بحارس المطالبة الحية في معاملة الكتابة. إثبات التكرار والتعافي وثبات bytes وrollback والتنافس والصلاحيات وPostgreSQL/runtime والترحيل. لا ملف نهائي أو توقيع أو محرك أثناء القفل؛ يبقى الحجز الأحادي للوحدة ولا يتاح المستند التالي حتى إكمال دورة التثبيت. لا يغلق T069 أو M05.


قبول نتيجة البصمة ADR0035: نتيجة معيارية ثابتة أحادية للمدخل غير الموقع مع بصمة المصدر وبيانات المحرك؛ حساب خارج المعاملة وحارس المطالبة الحية وإعادة تفويض داخل معاملة الحفظ والتدقيق، وتكرار/تنافس/تعافٍ ورفض نتائج غير مرتبطة وفشل المحرك. PostgreSQL للصيغ والربط والمنح والعزل والترحيل، وحالة محرك فعلي لمسار الحفظ. لا artifact نهائي أو تقدم للسلسلة/توقيع من هذا السجل.


قبول مرحلة حفظ المرشحات ADR0036: bytes ثابتة من العامل الداخلي، مرتبطة بنتيجة hash محفوظة ومطالبة حية، وحساب فعلي خارج المعاملة وإعادة تفويض وحارس SQL مع الحفظ والتدقيق. اختلاف المحتوى المشمول يرفض؛ تطابق المحتوى مع QR/Signature مستبعدين لا يمنح اعتمادًا. سجل محاولات محفوظ، rollback/replay/تزامن وصلاحيات ومنح وترحيل وعزل PostgreSQL، دون HTTP أو إكمال/تقدم سلسلة. يلزم تحقق توقيع وشهادة ومخطط وQR مستقل مرتبط ببايتات المرشح قبل أي finalization.


قبول التشخيص الدقيق ADR0037: تقرير محدود immutable للـbytes المحفوظة دون إعادة توليد؛ PIH والنوع مشتقان، SDK خارج المعاملة والتفويض/المطالبة يعادان داخل معاملة الحفظ. passed محلي يحتاج المراحل الأساسية وQR/SIGNATURE للمبسطة، failed/blocked محفوظان دون تفسيرهما كنجاح. بوابات الثقة والإصدار والإرسال/finalization false تحت SQL أيضًا؛ اختبارات فعلية وحراس/منح/عزل/تكرار/تزامن/تعافٍ وترحيل، ولا تحرير للوحدة أو إغلاق T069.


قبول ADR0038: نواة ECDSA/SHA256 Prehashed مستقلة فقط مع منحنى متوقع صريح وفحص DER/PKCS8 وتطابق المفتاح وصلاحية واستخدام الشهادة، رفض التعديل والأخطاء دون مواد خام، وتحقق متبادل فعلي OpenSSL ومنحنيات الحاوية. لا SignedInfo/SignedProperties/XAdES أو QR أو PKIX/CRL/OCSP أو مخزن مفاتيح أو ربط عامل/تفويض توقيع أعمال؛ لا إغلاق T069 أو M05 أو تقدم للسلسلة.


قبول ADR0039: تحقق SignedInfo الرياضي فقط مع سياق namespace وC14N1.1 حقيقي وترميز XMLDSig raw64 وربط الشهادة المتوقعة؛ رفض duplicate IDs/خوارزميات/Type/URI غير مدعومة، واختبارات OpenSSL/SDK فعليين. لا يقبل كـcore validation كامل؛ مراجع digest والخصائص والـQR/الثقة/مخزن المفاتيح/ربط الفاعل لم تكتمل. T090 يثبت أن legacy SDK pass لا يكفي؛ T069/الإصدار والسلسلة تبقى مغلقة في نطاقها.


قبول ADR0040/T091: بصمتا Invoice وSignedProperties الصحيحتان وSignedInfo الحقيقي وربط leaf certificate/time مع منحنى صريح، ورفض تحويلات/namespace/hash غير مدعومة حتى بعد إعادة التوقيع. مقارنة xmlsec1 مستقلة2/2 لكلا المنحنيين، ورفض تعديل المصدر والتغطية الفارغة في التطبيق. لا تغطية policy/DataObjectFormat/QR/schema/trust أو مخزن مفاتيح/عامل أو finalization؛ لا يغلق غموض XPath // أو T069 أو M05.


قبول ADR0041/T093: سياسة صريحة تطابق HTTPS identifier وبصمة32bytes متوقعة من السياق، ووصف text/xml يشير إلى Id مرجع الفاتورة، دون URI fetch أو transforms. رفض استبدالات حتى مع توقيع ومراجع صحيحين، ومقارنة رياضية ومخطط ETSI201601 مستقل لـSignedProperties بكاش مثبت وcatalog/--nonet. لا إثبات قبول policy URI/hash لدى الهيئة أو full UBL/invoice schema/XAdES/QR/PKIX أو إكمال للسلسلة.


قبول ADR0042/T094: scaffold UBL وروابط expected IDs، فاتورة صناعية كاملة تحافظ على digest وUTC-Z مع غلاف/سياسة/مراجع رياضية صحيحة؛ فحص XSD فعلي offline بشجرة pinned snapshot. رفض بيانات/مكونات ناقصة وتغيير IDs/طرق/URI hints/cache/hash/path/compile/timeout/atomic، وتمييز أصل SDK الرافض V2 عن ملف QA منفصل محدث، بلا تعديل المصدر أو fallback. لا profile approval أو كامل XAdES/QR/PKIX/سير مفاتيح وتوقيع مفوض أو finalization/تقدم سلسلة.

ADR0043/T095: strict QR transport matches explicitly trusted expected byte fields against one root payload and exact source hash. No HTTP/roles/tenant DB access, no authorization or tenancy proof from pure tests. Tests cover malformed/truncated/duplicate/wrapped/missing/context-substituted payloads and false approval gates. Independent financial/signature/certificate derivation and protected live-claim integration remain unfinished; no finalization or chain advance.

ADR0044/T096: internal QR association rebuilds checked unsigned financial source and freshly verifies exact-byte signature/references before deriving tags. No imported proof or candidate-derived financial expectation. Trusted snapshot/context/certificate selection remains a future authorized live-claim service boundary; no HTTP/DB/roles or tenancy evidence added. Simplified and standard controls, two curves, altered source/financial content/QR/certificate/context/profile/encoding rejection passed. QR/provider/issuer-trust/finalization gates remain false.

ADR0045/T098: fresh exact-byte proof orchestration only, outside atomic; schema/policy/QR hashes, reference proofs and explicit profiles must agree. No HTTP/roles/DB/claim authorization added; pure controls are not tenancy proof. Actual complete signed invoice/whole-schema plus wrong policy/original schema/excluded QR failures and separate stitching/blocked/buffer/atomic boundary tests passed. Persistent evidence requires authorization and live-claim fencing after engine work. local_checks_passed never grants issuance/trust/provider approval.

ADR0046/T100: FiscalArtifactProof uses saved-candidate authorization (provider.configure + invoice.read/confirm and branch), current-claim/source checks before replay and after outside-transaction engines. Saved unsigned source must equal reconstructed immutable invoice/preparation context. SQL claim fence and append-only/report/source/false-gate guards plus runtime SELECT/INSERT-only permissions tested on PostgreSQL. Tests cover replay/concurrency/audit rollback, recovery/revoked role/cross-company denial, source-profile change, migrations/public absence/runtime denial, and actual signed exact-byte saved candidate. Failed/blocked throws without a success row; no new HTTP/roles/session behavior, candidate remains unverified. Deployment-selected expected certificates/profiles and protected signing context remain unfinished; no provider/issuer trust from local evidence.

ADR0047/T102: configured evidence worker selects a pinned deployment public context only after saved-candidate authorization, derives company/test EGS/time from tenant records, and reauthorizes/current-claim-checks after filesystem reads. No HTTP/role/superuser or model changes. Manifest duplicates/unknown-secret-fields/identity/scope/pins/cert expiry/engine tamper fail closed; PostgreSQL selection/replay/rotation conflict, wrong-unit/missing/stale-during-read/cross-company pre-engine denial and engine result mismatch tested. Manifest+engine pins participate in operation digest; low-level replay compatibility tested separately. Runtime has no actual configured manifest/key. Read-only deployment ownership and explicit claim renewal on rotation remain operator responsibilities; not ACL attestation/online revocation/issuer trust or protected private signing yet.

ADR0048/T104: protected-file provider reads bounded encrypted PKCS8/password only from derived company/test-unit/certificate paths outside application/repository, outside atomic. Authorized probe signs a fixed-domain source/context/claim challenge, not caller digest/XML or invoice. Public certificate signature independently reverified; access lock + reload/current-claim SQL fence and audit before return. Actual PostgreSQL recovery/revocation/cross-company/secret-missing/bad-response/audit-rollback controls passed with fresh synthetic material, no new proof/artifact/model/HTTP/roles. Both curves and actual Linux permission/root checks passed; Windows ACL/host attestation/zeroization/HSM/issuer trust unproven. Default roots/context empty, no actual deployment key. Repeated probes audit separately, never financial posting or issuance authority.

ADR0049/T105: protected signed worker accepts saved source-candidate/reservation/current-claim IDs and actor/operation/reason only; context and unsigned source derived under authorization. Key/process/full verification outside locks; final access lock + reload/current-source/claim SQL fences atomically persist candidate/proof/audits. Intent fingerprint precedes random ECDSA bytes; authorized replay skips re-signing, concurrent outputs yield one pair, unrelated child keys refused. Actual both-kind/two-curve complete composition/schema/math/QA QR and independent xmlsec2/2 controls plus PostgreSQL actual saved-source/replay/rollback/concurrency/recovery/revocation/cross-company controls passed. No role/HTTP/model changes or actual deployment secrets; local evidence never enables provider/issuer/full-XAdES/QR approval/finalization/chain progression.

ADR0050/T106: read-only candidate readiness uses existing worker permissions/branch/current-source/live-claim scope before counts, under shared access lock. Returns bounded IDs/fingerprint/counts/states/action codes only, no XML/raw report/certificate/actor/reason/operation/config/key values. Historical evidence after recovery is never current authorization; old-claim reads denied. SDK pass never enables finalize/advance/issue/submit/production. PostgreSQL statuses/recovery/no writes or tools/candidate isolation/superuser non-bypass/role+branch withdrawal/cross-company/unknown-ID controls passed; pure malformed binding/authority errors sanitized. No HTTP/roles/models/migrations/session behavior changes; no fresh SDK/crypto/compliance evidence from storage stubs.

ADR0051/T110: GET-only invoice-linked diagnostics UI repeats provider.configure + invoice.read/confirm/branch scope, filters current test/source/profile and abandonment/reversal before counts, selects latest claim server-side under shared access fence. Page10 redacted values only (no model/report/XML/config/key payload); failed evidence returns generic409, POST405. HTTP tests prove forged claim query ignored, pagination/redaction/no write/tool side effects, missing permission/link hiding, withdrawal/unknown/cross-company denial and obsolete-source empty scope; prior invoice-history regressions and actual desktop/phone-no-JS browser controls passed. Histories identify current/before-resumption without approving issuer/provider/QR/finalization/chain. No new grants/models/migrations or actual deployment secrets.
