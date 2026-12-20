# معايير القبول والاختبارات

2026-11-16 — ADR0064/T145: أغلقت R10-M07 وR10 في نطاق البيع والمحاسبة والمخزون المحلي وفق فصل ADR0056. نجحت18 حالة مختلفة ذات صلة (16 PostgreSQL و2 متصفح، منها4 جديدة و14 انحدار)، مع العميل والوصفة دون صورة، خصمي البند والإجمالي، الحجز والتحصيل الجزئي والكامل ومنع الزيادة والتسليم الجزئي والكامل والمرتجع ورد النقد وتصحيحه والجرد المطابق. مثال القبول186.30 ريال، مرتجع93.15 وجرد193.15 شامل عهدة100؛ ذمة صفر ومطابقة المخزون والقيود، وثبات جرد الوردية السابقة عند الرد من وردية لاحقة. راجعت4 صور سطح1440 وهاتف390 دون JS. إنشاء المصدر المالي في الاختبار فقط بعزل بوابة الإصدار مع إثبات رفضها افتراضيًا؛ لا دورة إصدار إنتاجية أو اعتماد هيئة. حاوية8100 القائمة سليمة دون تغيير تطبيق أو ترحيلات أو بيانات تشغيل. التالي R11 لتحديد مراحل المشتريات والجملة والآجل والتحصيل؛ R13 والربط الرسمي وR14 للتحقق المستضاف باقية غير مكتملة.

2026-11-15 ADR0056/user choice: R10 accepts the complete local daily-sale/accounting/stock workflow separately from fiscal integration activation. Deferred official validation and final artifact writer retain unfinished status in R13-M01. Local acceptance never enables real tax issuance/submission/correction, which remain release-gated. M06 requires cash collection/reversal JE exactness, custody/cash balance, no overcollection/duplicate posting, audited reversal, concurrency/rollback/permissions/tenancy on PostgreSQL plus dedicated screens/receipts/reconciliation before completion.

## تعريف الإنجاز لكل مهمة
1. تحقق المخرجات المحددة في PLAN.md مع توثيق قراراتها.
2. إضافة اختبارات سلوك فعلية للنجاح والفشل والصلاحيات، وتشغيلها.
3. توثيق الأمر والبيئة والنتيجة والقيود في TEST_LOG.md وربط معرف الدليل بالمهمة.
4. تحديث STATUS.json والخطة وسجل التغيير. لا أدلة نجاح لشيء لم ينفذ.
5. تحديث CLEANUP.md عند الحذف وفحص المراجع المتبقية.

تفصيل R10 في R10_CHECKLIST وتبعيات M01–M07 في STATUS. قبول M01 وفق ADR0018: صندوق وحساب نقدية مخصص داخل الشركة، هوية ثابتة وتاريخ تغيير، إدارة بصلاحيات مركبة ووصول فرع حي حتى replay، قيود ووحدانية ومنح PostgreSQL وتنافس وrollback، وعزل HTTP/CSRF وشاشات سطح مكتب وهاتف دون JavaScript. لا يعد تعريف صندوق تنفيذ وردية أو تحصيل أو ضريبة أو فاتورة.

## بوابات الاختبار
قبول R10-M02 وفق ADR0019 وR10_CHECKLIST: عهدة ثابتة ووردية واحدة غير مغلقة لكل صندوق، وتسليم لا ينقل الحائز قبل قبول المستلم المخول، وجرد/فرق محفوظ واعتماد مستقل ومسار استعادة إداري عند تعطيل الحائز. PostgreSQL يثبت التزامن والتكرار والذرية والمنح والحالات النهائية وحدث كل إصدار ومنع تعطيل الصندوق، وHTTP/CSRF يثبت الفروع والشركات وعدم انتحال الفاعل وreplay بعد تغير الحالة. متصفح بحسابين مستقلين وهاتف دون JavaScript؛ المتوقع الافتتاحي فقط، وربط الدفعات وإعادة المطابقة M06.

| النوع | متى | ما الذي يثبت |
|---|---|---|
| فحص الخطة | كل تغيير | تبعيات المهام وأدلة الإنجاز والملفات المرجعية |
| وحدة | قواعد تحقق وحساب وحالات | المخرجات المتوقعة وحالات الحدود والرفض |
| PostgreSQL | أي نموذج أو خدمة تخزن بيانات | القيود والمعاملات والعزل؛ قاعدة اختبار مستقلة |
| تزامن | حجز وصرف ودفع وترقيم وترحيل | طلبان متزامنان لا يكرران الأثر ولا يتجاوزان الرصيد |
| متصفح | كل مسار مستخدم مكتمل | الاستخدام الفعلي، RTL، الصلاحيات، الأخطاء، لوحة المفاتيح |
| عقد تكامل | كل موصل | الطلب والاستجابة والتوقيع إن وجد والمهلة وإعادة المحاولة |
| sandbox | قبل اعتماد التكامل | نتيجة موثقة من بيئة المزود وإصدار مواصفاته |
| تشغيل | قبل الإصدار | الاستعادة والنقل والرجوع والحمل ومطابقة الأرصدة |

## سيناريوهات إلزامية للوحدات الحساسة
- العزل: شركتان وحسابان مستقلان حتى لو تشابه اسم الدخول، وفروع بصلاحيات مختلفة، وصول مباشر إلى معرف لا يملكه، صلاحية ملغاة. لا حساب متعدد الشركات حسب قرار المستخدم. حالات السياسة P01–P40 لا تعوض إثباتات PostgreSQL/HTTP في I01–I20 (ACCESS_VERIFICATION.md).
- المخزون: طلب آخر قطعة بالتزامن، تحرير حجز غير موجود، الإلغاء مرتين، التحويل الجزئي، before/after صحيحان.
- المال: حفظ دفعة موجودة، طلب دفع مكرر، تجاوز المبلغ، فشل منتصف المعاملة، عكس دفعة، منع ترحيل غير متوازن.
- التأمين: انتهاء أهلية، موافقة جزئية، رفض، مهلة بعد إرسال ناجح، استجابة مكررة، تسوية جزئية.

## دليل الاختبار
امتداد R09-M01 في R09_CHECKLIST وADR 0014: ملف ضريبي tenant-only بإصدارات ثابتة وإعادة تفويض قبل replay ورفض stale/التنافس وrollback وقيود ومنح PostgreSQL ومتصفح. اكتمال البيانات لا يفعّل إصدار فاتورة أو إرسالها ولا يثبت التسجيل. Z01–Z06 في zatca/REVIEW بوابات مستقلة؛ لا يغلق R09 قبل بقية النواة ولا يدعى توافق ZATCA من هذه الاختبارات.

امتداد R08-M04 محدد في R08_CHECKLIST وADR 0013: استلام الأصناف المخزنية، دفعة وصلاحية إلزاميتان للاصقة ووحدة تسلسلية فريدة للجهاز، وحجز/صرف/نقل/جرد وعكس للهوية نفسها. يلزم إثبات PostgreSQL للتزامن والتكرار والعكس والمنح والترحيل ومطابقة الإجمالي بالتفصيل، ومتصفح للدفعة والهاتف دون JavaScript وعزل سجل الحركة حسب فرعها التاريخي. الخدمة وRX خارج الرصيد، ولا تقييم أو ترحيل مالي ضمن R08.

لكل نتيجة: معرف مثل T000، معرّف المهمة، تاريخ، أمر قابل للتكرار، بيئة، passed/failed/blocked، ملخص النتيجة والقيود. يقرأ فحص الخطة معرفات النجاح بصيغة `## T000 | passed`؛ النص التفصيلي مسؤولية منفذ المهمة ومراجعتها، ولا يعد الفحص بديلًا عن تشغيل الاختبارات.

## امتداد R06 — الصورة الاختيارية
حفظ القياسات دون صورة مسار ناجح مستقل. الصورة المرفقة JPEG/PNG مقيدة الحجم والأبعاد ويعاد ترميزها وتزال metadata، مع رفض atomic للملف غير الصالح. القراءة والتنزيل يحتاجان الشركة والفرع وصلاحية الوصفة الحية؛ مشاركة العميل لا تكشف فحوص الفروع الأخرى. تصحيح الصورة أو إزالتها من إصدار جديد يبقي الأصل وتاريخه. صورة وحدها تظهر كتسجيل توثيقي دون قياسات جاهزة للبيع؛ ربط إصدار الوصفة واللقطة بطلب يُختبر في R10. تفاصيل الحدود والنتائج في ADR 0007 وR06_CHECKLIST وT015/T016.

## امتداد R07 — المتغيرات والأسعار
مخططات أنواع واضحة، ووحدانية المواصفات المطبعة وSKU/باركود داخل الشركة. وحدة البيع ثابتة ولا تحويل ضمني، والسعر الصفري مختلف عن غياب القاعدة. أولوية العميل ثم الفرع ثم العام وحد الكمية الأعلى داخل النطاق، مع قناة وفترة شاملة؛ رفض تداخل النطاق نفسه والتعادل، واختبار طلبين متزامنين. لا بيانات عملاء خاصة من دور قارئ الكتالوج، ولا معاينة دون صلاحية الفرع. اللقطة لا تتغير بتغيير الكتالوج ولا تمنح اعتماد بيع؛ إعادة التسعير والحفظ مع الطلب R10. الدليل T017/T018 والحدود ADR 0008.

## امتداد R08-M01 — مصفوفة العدسات
عرض SPH/CYL حسب عائلة الصنف ووحدته والفرع، وإضافة كميات بمعاينة دون حفظ ثم تأكيد يعيد التفويض، ومفتاح طلب يمنع التكرار. لا إنشاء ناقص دون catalog.manage أو لخلايا صفرية/فارغة، ولا حفظ جزئي عند خطأ. عكس مستقل يمنع السالب أو استهلاك المحجوز، وتبقى المستندات واللقطات. لصق وهاتف ولوحة مفاتيح وبدون JavaScript واختبارات تزامن وعزل وقيود DB. أدلة T020/T022 تغلق M01 فقط، ولا تغلق الحجز/الصرف والتحويل/الجرد والدفعات/التسلسلات في R08-M02–M04. يفحص سجل الخطة أدلة الخطوات ويمنع parent done مع خطوة معلقة.

## امتداد R08-M02 — الحجز والصرف
حجز وصرف وتحرير جزئي وإلغاء المتبقي دون فقد التاريخ أو تجاوز المتاح. عكس صرف للمالك مرة واحدة يعيد الكمية إلى المتاح ويحفظ الأصل. أحداث ثابتة وإصدار متوقع وإعادة تفويض ومفاتيح تمنع التكرار؛ PostgreSQL يثبت تنافس آخر وحدة والصرف مقابل التحرير وrollback وقيود الكميات والمنح. واجهة HTML تعمل مع وبدون JavaScript وعزل شركة/فرع وCSRF. تفاصيل القبول في R08_CHECKLIST والقرار ADR 0010؛ التحويل والجرد والدفعات ليست ضمن هذا الإثبات.

## امتداد R08-M03 — التحويل والجرد
صلاحية الطرفين قبل النقل والقراءة، وحركتان متوازنتان دون استهلاك المحجوز. الجرد قراءة مطلقة مع إصدار متوقع منذ فتح الشاشة، وصفر وقراءة مطابقة صالحان، ورفض snapshot قديمة أو أقل من المحجوز. عكس محفوظ أحادي، وعكس الجرد يرفض بعد حركة لاحقة. PostgreSQL يثبت التزامن والتكرار وrollback والترحيل التاريخي والمنح، وChromium يثبت التحويل/الجرد/العكس والهاتف دون JavaScript. التفاصيل R08_CHECKLIST وADR 0011؛ لا غلق M04 أو R08 كاملة بهذا النطاق.

## امتداد R08-M05 — ملصقات الباركود
معاينة وطباعة Code128 لقيمة الباركود المسجل أو SKU الثابت لكل متغير مخزني نشط، مع اسم المنتج والوحدة ومواصفات تمييز، وعدد1–120 وقالب A4 عادي/عريض يرفض قص أو ضغط الرمز. يرفض الالتباس بين SKU وباركود متغير آخر. catalog.read حي وعزل شركة وCSRF دون تعديل هوية/رصيد/سعر. قارئ مستقل يفك صورة الرمز الفعلية، ومتصفح مع print media يثبت المقاسات والصفحات وإخفاء الأدوات. الطابعة والقارئ الحقيقيان ينتظران اختيار الأجهزة، وتبقى M04 للتتبع غير منفذة بهذا الإثبات؛ التفاصيل ADR 0012 وR08_CHECKLIST.

## امتداد R09-M02
معايير دليل الحسابات والفترات في R09_CHECKLIST وADR 0015. PostgreSQL يثبت منع تداخل الفترات الشاملة حتى المغلقة، وعزل الشركة وقيود الشجرة في الخدمات والمنح التي تحمي الهويات والعمليات الثابتة. تكرار وإصدارات وتنافس وrollback وصلاحيات وواجهات HTML فعلية؛ لا يعتبر إغلاق فترة هنا إثباتًا لرفض ترحيل متزامن قبل بناء خدمة القيود M03.

## امتداد R09-M03
التفاصيل في ADR 0016 وR09_CHECKLIST: Decimal صارم، مسودة محفوظة بإصدارات، وترحيل ذري متوازن وأحادي، ورأس وأسطر ثابتة وعكس كامل يحفظ الأصل. PostgreSQL يثبت التوازن عند commit والمنح وحالات المسودة النهائية والفترة الملغاة والتزامن وrollback للعداد. يختبر عزل الشركة والفرع وCSRF وسحب الوصول وHTML دون JavaScript. لا يغلق R09 دون M04 للموازين والمطابقة، ولا يعد رقم JE أو قيد يدوي فاتورة ZATCA.

## امتداد R09-M04
ADR 0017 وR09_CHECKLIST يحددان افتتاحيًا قبل البداية وحركة ضمن حدين شاملين وختاميًا مطابقًا، من الأسطر المنشورة دون مسودات أو إسقاط الأصل المعكوس. إثبات مصروف نوفمبر وعكس ديسمبر، وحساب معطل وصفري بعد حركة، ومجاميع تتجاوز سعة مستند واحد تحت Decimal عالمي منخفض، وتصفية فروع قبل التجميع والعد والصفحات. مطابقة الرأس والأسطر بنفس لقطة PostgreSQL، ورصيد متتابع عبر صفحات الدفتر، ورفض الفلاتر المزورة وسحب الوصول وعدم تجاوز superuser، وقراءة تحت runtime دون كتابة. متصفح لسطح المكتب والهاتف دون JavaScript وروابط المصدر؛ لا ادعاء إقرار أو ربط ضريبي.


## Corrective R11-M05 count/public routing acceptance — ADR0104/ADR0105

Every count variance changing quantity or value needs an immutable reviewed request and a different currently authorized approver, including zero-value quantity changes and corrections. Matching counts can be recorded by one authorized person. Physical-only recording does not grant financial access; valued preparation/review requires explicit cost/ledger scope before snapshot lookup. Approval and stock/value/journal/audit commit together; exact replay, revoked scope, changed intent/snapshot/versions, same-request and competing independent connections, rollback, native missing/forged approval and immutable history, restricted runtime, conservative migration and HTTP/CSRF require PostgreSQL evidence. Corrections restore saved cost using unchanged saved post-count versions and a reviewed current period. Public transfers require caller-reviewed balance/tracking versions for both branches; typed source history owns recovery even after retirement. Do not compare a typed digest through the legacy request owner or refresh versions inside adapters. Browser/mobile/no-JS and composed operational capacity remain separate gates; no M05/production/provider closure from these corrections alone.

## R11-M05 capacity growth contract — ADR0106

The user-confirmed target is8 branches,4000–10000 shared products/12000–50000 derived variants and40–70 invoices per branch per day (320–560/company). [CAPACITY_TARGETS.json](CAPACITY_TARGETS.json) separates confirmed figures from unknown stock density/burst/retention/SLO assumptions. A catalogue variant does not imply a valued balance in every branch.

[ADR0106 C01–C13](decisions/0106-cost-book-segments.md) binds future implementation: continuous epoch/pool identity, linked immutable history segments and native source-derived verified progress; original-cost corrections across segments; retained inverse/version headroom; full fixed-head batched verification; additive protected migration/runtime/tenant/branch/concurrency/rollback proof; separate atomic large-opening/admission manifests. No capacity release from storage alone, cached flags, raised constants, source truncation or opening reversals used as rollover. Target-size and old-boundary acceptance remain pending; T284 is architecture/source-review evidence only, not implemented growth or production capacity.


2026-11-28 ADR0110: purchase_source_fence acceptance requires actual restricted-runtime old-source and same-transaction post-seal mutation denial, valid nested lot/serial/zero receipt and saved inverse, incomplete-source and late-failure rollback, independent duplicate requests, additive genuine old-source preservation without fabricated claims and refused lossy downgrade. T294 supplies9 distinct relevant PG passes. M06 functional implementation depends on accepted purchase core/workspace/source fence; Q17 must resolve payment source before its writer. Unfinished M05 scale/prefix/cutover remains required before release.


2026-11-28 ADR0111/T296/T298: supplier_invoice_workspace accepted for actual posted original/zero/full-correction invoices, per-supplier authorized branch scope before financial SELECT, current role/branch revocation and foreign tenant denial, exact Decimal totals over complete filtered results, three due boundaries, stable20-row pages within<65 service queries, escaped authenticated GET-only HTML, unchanged business/audit data and real desktop/phone-noJS navigation. Bank plus independent treasury selected; source configuration, dedicated payment authority/writer/allocations/reversals and returns remain required before M06 completion. Invoice totals are not paid/unpaid balances; no operational deployment or scale/cutover acceptance.


2026-11-28 ADR0112/T301: payment_source_configuration accepted (5 real PG/HTTP +1 Chromium desktop/phone-noJS case). Both source kinds/versioned history/replay/stale intent/rename review/blocking, explicit owner/accountant branch authority, native immutable/forged/inactive source/audit rollback/runtime/collision controls, independent same/competing requests, CSRF/read-only HTTP and additive genuine-purchase migration preservation/refused lossy downgrade. Source configuration creates no balance/payment/stock/JE/custody. Writer-specific availability/custody/allocated payment/correction acceptance remains required; M06/M05 scale/production gates not closed.


2026-11-29 ADR0113/T303/T304: supplier_payment_preparation accepted independently from writer policy: actual invoice/source/original payable JE and branch/date book projection, exact partial/full amount parsing, zero/reversed/closed-period/stale source denial, current authorized actors/branch revocation/foreign tenant scope, CSRF/escaping and unchanged source/stock/value/financial/draft/audit snapshots.3 PG/HTTP +1 desktop/phone-noJS browser case. Proposal is not stored payment, available funds, unpaid allocation, custody/approval or finalization. Q19/Q20 required answers and actual atomic typed writer/allocations/native guards/reversal remain open; no M06/production gate closure.


2026-11-29 ADR0114: supplier settlement policy and initial single-invoice payment workflow accepted on actual PG/HTTP/Chromium evidence T307-T311 (20 distinct latest-pass cases across runs, not full-suite/CI). Actual funded bank/treasury partial/full, no overdraft/overpay/duplicate/stale intents, atomic voucher/JE/counter/audit, saved-account inverse, source-specific raw generic inverse denial, invoice-paid reversal fence, current permissions/tenant/branch/replay/CSRF and ledger/AP/stock consistency. Genuine old-source/config/funding migration preservation and native refused loss verified; historical fixture adapters keep old native guards, do not fake postings. Final1440/390-noJS confirmation/voucher/statement/correction checked. Supplier returns/M06, batch allocation/advance, provider/production capacity/full cutover/official activation remain unaccepted; operational app not updated.


2026-11-29 — R11-M06/ADR0115: بدأ مرتجع الشراء بحساب مبالغ البنود الأصلية بعد الخصم، وتوزيع فروق التقريب دون كسر توازن الصافي والضريبة والذمة والتكلفة. نجحت4 اختبارات حسابية T312؛ هذه ليست خدمة اعتماد مرتجع أو إثبات PostgreSQL. المسار مستمر، وQ21 ينتظر اختيار معالجة الزيادة المدفوعة سابقًا: استرداد فوري أو رصيد مستحق على المورد. يلي الحسم الكاتب الذري وشاشاته واختبارات المخزون والذمة والصلاحيات؛ لا نشر أو تغيير للمخزون الحالي.


2026-11-29 — Q21 حُسم باختيار المستخدم1: مرتجع الشراء يخفض المتبقي على الفاتورة أولًا، والزيادة المدفوعة تبقى رصيدًا مستحقًا على المورد حتى ردّها لاحقًا. لا استرداد آلي أو تغيير للبنك/الخزينة عند اعتماد المرتجع، ولا مقاصة تلقائية مع فاتورة أخرى. ADR0115 يثبت أمثلة الذمة والرصيد ومعايير الكاتب وتصحيحه. أزيل عائق القرار؛ purchase_return_workflow مستمر، والكاتب وشاشاته وقبول PostgreSQL لم تُنجز بعد.


2026-11-29 — R11-M06/ADR0116: نُفذ مرتجع شراء فعلي لبند استلام أصلي واحد، جزئيًا أو كاملًا، مع المخزون والتتبع والتكلفة الأصلية والقيد والتدقيق الذري وتصحيح محفوظ. يخفض المتبقي ويحفظ الزيادة رصيدًا مستحقًا على المورد، دون حركة بنك/خزينة تلقائية. شاشة مراجعة وتأكيد وسند وتصحيح وكشف محدث تعمل على الهاتف دون JS.14 حالة مختلفة ذات صلة لها أحدث نتائج نجاح عبر T316–T318؛ فشل العرض وتوقع التقرير القديم ومحاولات التهيئة محفوظة، ولا ادعاء تشغيل شامل. بقي تسجيل الاسترداد اللاحق من المورد وتصحيحه وقبول M06 المركب؛ المعلم وR11/M05 مستمرة، وحاوية التشغيل لم تُحدَّث.


2026-11-29 — أُغلقت R11-M06 محليًا في نطاقها الأولي (ADR0117): سداد الموردين، مرتجع البند الأصلي، حفظ الرصيد، ثم استرداده جزئيًا/كاملًا إلى البنك أو الخزينة وتصحيحه بالحسابات المحفوظة. يمنع النظام الاسترداد الزائد وتصحيح مصدر يستهلك رصيدًا مستردًا، ويطابق دورة الشراء حتى التصحيحات.11 حالة مختلفة ذات صلة لها أحدث نتائج نجاح عبر T320–T322، مع حفظ التشغيل الفاشل وحدوده؛ رحلة الهاتف دون JS وفحص العرض النهائي ناجحان. التالي R11-M07 لشروط الجملة والآجل والائتمان. R11/M05 للسعة/التحقق/التشغيل والربط الرسمي ما زالت مفتوحة؛ لم تُحدَّث حاوية التشغيل.

النطاق المقبول: تخصيص لكل فاتورة، وسند مرتجع لكل بند استلام، وSAR والتتبع الأصلي، دون مقاصة تلقائية بين الفواتير أو الفروع أو إصدار ضريبي رسمي. التجميع والدفعات المقدمة والعملات الأخرى امتدادات لاحقة؛ لا تدخل ضمن إغلاق M06 الأولي ولا تعفي قبول M05 قبل الإطلاق.

2026-11-29 — R11-M07/ADR0118: اكتمل سجل عميل الجملة التجاري المستقل، مع فروع تعامل صريحة وشروط آجلة بإصدارات محفوظة، وحد موحد عبر الفروع وأيام استحقاق يضبطهما المالك. حُسم Q18 بمنع الآجل عند التجاوز أو المتأخرات؛ تنفيذ فحص المديونية وحجزها يتبع M08. أحدث نتائج النجاح لست حالات مختلفة عبر T324–T325 (خمسة PostgreSQL/HTTP ورحلة سطح مكتب وهاتف دون JS بالدخول المباشر)، مع حفظ فشل القائمة العامة دون JS وحدود التشغيل. لا وصول طبي أو تعديل مخزون/قيد/أسعار من ملف العميل. M07 مستمرة؛ التالي أسعار خاصة بالعميل التجاري دون ربطه بالملف الطبي، ثم قبول بقية المعلم. M05 للسعة/التشغيل والربط الرسمي باقية؛ لم تُحدَّث حاوية التشغيل.

Directory/terms acceptance only: current actor/tenant/branch scope before payload/count/replay, no older branch fallback, filtered historical reasons and financial-limit DTO, immutable code/native versions/audit, duplicate/stale/concurrent update and SQL-runtime rollback/loss protection. T325 authenticates both owner and branch reader, performs create/edit/deactivate with CSRF and verifies no clinical/stock/JE sources; six screenshots retained. Commercial-specific price rules/resolution and remaining M07 contract acceptance are next; actual exposure reservation/overdue approval/collection remain M08 and are not proven by a configured limit. Existing tax-exclusive catalog rules and paid-first retail stay unchanged.

2026-11-29 — R11-M07/ADR0118: اكتملت أسعار العميل التجاري بفرع وقناة جملة مستقلين عن العميل الطبي، وشاشة حفظ ومعاينة وإيقاف، مع أولوية العميل ثم الفرع ثم العام وحد الكمية. نجحت10 حالات PostgreSQL/HTTP/Chromium جديدة ومتأثرة في T326، بما فيها التزامن وحفظ القواعد القديمة وحماية الترحيل وصلاحيات التشغيل ورحلة الهاتف دون JS بالدخول المباشر. أُغلقت M07 محليًا لشروط العميل وأسعاره وسياسة التعرض؛ التالي M08 للبيع الآجل والاستحقاق والتحصيل المخصص. الحد الموحد وسياسة منع التجاوز/المتأخرات معتمدان؛ حجز المديونية والمنع الفعلي يتبعان كاتب M08 ولم يُفعّلا بعد. M05 للسعة/التشغيل والبوابات الرسمية باقية، وحاوية التشغيل لم تُحدَّث.

2026-11-29 — R11-M08/ADR0119: اكتملت مسودة طلب الجملة المستقلة عن الملف الطبي ووردية التجزئة: بنود متعددة وأسعار خادم وضريبة مراجعة وخصم بند/إجمالي، مع لقطات وإصدارات ثابتة وتعديل وإلغاء محفوظ. نجحت5 حالات وظيفية PostgreSQL/HTTP/متصفح و10 اختبارات حسابية محتفظ بها (T327–T328؛ إعادة المتصفح متداخلة)؛ رحلة الهاتف تضيف بندًا وتحفظ وتعدل وتلغي دون JS. المسودة لا تعتمد ائتمانًا أو تحجز مخزونًا أو تنشئ ذمة/قيدًا. M08 مستمرة؛ التالي إعادة التحقق عند الاعتماد ومصدر حجز التعرض الموحد وحمايته وتصحيحه، ثم الفواتير والاستحقاق والتحصيل. لم تُحدَّث حاوية التشغيل؛ السعة والبوابات الرسمية باقية.

2026-11-30 — R11-M08/ADR0120: اكتمل اعتماد حجز مبلغ طلب الجملة من حد العميل الموحد عبر الفروع، بعد إعادة التحقق من المسودة والأسعار والضريبة والشروط. تحرير الحجز يلغي الطلب ويحفظ المبالغ والسجل ذريًا. أحدث نتائج النجاح لثماني حالات PostgreSQL/HTTP/متصفح مختلفة عبر T329–T330، مع حفظ فشل توقع الاختبار الأول؛ تشمل تنافس الفروع والتكرار وحد الائتمان والمنع الأصلي وتحرير السعة والهاتف دون JS. هذا حجز ائتماني للطلب؛ لا حجز مخزون أو فاتورة أو ذمة/قيد. M08 مستمرة؛ التالي مصدر فاتورة الجملة الآجلة واستحقاقها ونقل الحجز إلى المديونية مرة واحدة وربط منع المتأخرات بمصدرها الفعلي، ثم التحصيل والتصحيح. لا ادعاء اختبار مديونية متأخرة قبل وجود مصدر الفاتورة. حاوية التشغيل لم تُحدَّث؛ السعة والبوابات الرسمية باقية.

2026-11-30 — R11-M08/ADR0121: اكتملت شاشة مراجعة فاتورة الجملة الآجلة للمحاسب والمالك: مبلغ الحجز وأسعار محفوظة وضريبة مراجعة واستحقاق مقترح من شروط الحجز الأصلية وقيد متوازن من إعداد الفرع والفترة المفتوحة. أحدث نتائج النجاح لسبع حالات مختلفة عبر T331–T332، منها الهاتف دون JS وإثبات قراءة المحاسب دون صلاحية كتابة أو قراءة الكتالوج/الطبي/المخزون، مع بقاء حسابات التجزئة والإشارات الموجبة والسالبة للتقريب. هذه مراجعة فقط، بلا فاتورة أو قيد أو ذمة أو استهلاك للحجز. التالي الكاتب الذري لمصدر فاتورة الجملة والقيد وتصحيحه ونقل الحجز مرة واحدة ومنع المتأخرات من الفاتورة الفعلية، ثم التحصيل. M08 والسعة والبوابات الرسمية مستمرة؛ حاوية التشغيل لم تُحدَّث.

2026-11-30 — R11-M08/ADR0122: اكتمل ترحيل فاتورة الجملة محاسبيًا فعليًا، بذمة واستحقاق محفوظ وقيد متوازن ومصدر مستقل وتدقيق ذري. تنقل قيمة الحجز إلى المديونية دون احتساب مزدوج؛ يمنع تحرير الحجز المستهلك، والتصحيح المحفوظ يعكس الحسابات الأصلية ويعيد الحجز. رُبط منع المتأخرات بمصدر الفاتورة الفعلي وحد الاستحقاق في PostgreSQL. أحدث نتائج النجاح لثماني حالات مختلفة عبر T336–T337 مع حفظ التشغيل الفاشل ومحاولات التهيئة T333–T335؛ تشمل التزامن والفشل والتقريب بإشارتيه والهاتف دون JS. هذه مستندات محاسبية محلية؛ الإصدار والإرسال الرسميان مغلقان، ولا تسليم أو تحصيل من الفاتورة. M08 مستمرة؛ التالي التحصيل المخصص وتحديث المتبقي والتعرض من مصدر التحصيل الفعلي، ثم المرتجعات/التسليم والقبول المركب. حاوية التشغيل لم تُحدَّث؛ M05 للسعة/التحقق/التشغيل والبوابات الرسمية باقية.


2026-11-30 — R11-M08/ADR0123: اكتمل التحصيل المخصص لفاتورة الجملة إلى البنك أو الخزينة المستقلة، جزئيًا وكاملًا، مع سند وقيد وتدقيق ذري وتصحيح بالحسابات المحفوظة. صافي التحصيل يحدّث المتبقي والتعرض والمتأخرات دون إحياء الحجز عند السداد؛ يمنع تصحيح فاتورة لها تحصيلات نافذة وتصحيح سند دون رصيد كافٍ. دليل الاختبارات T338–T339 وحدوده في TEST_LOG. M08 مستمرة؛ التالي مرتجعات الجملة ورد المبلغ ثم التسليم والقبول المركب. لم تُحدّث حاوية التشغيل، ولا إصدار أو إرسال ضريبي رسمي؛ بوابات M05 والربط والتحقق المستضاف باقية.


2026-11-30 — R11-M08/ADR0124: اكتمل كشف فواتير ومستحقات عميل الجملة داخل الفرع المصرح به، من الفواتير والتحصيلات الفعلية، مع تصفية حالة الفاتورة والسداد والاستحقاق وإجماليات عشرية وصفحات20. يحتفظ بتوثيق الفاتورة المصححة دون احتسابها مديونية، ولا يعرض أرصدة الفروع الأخرى. القبول المحلي T342؛ لا مصدر مالي أو قيد أو حركة مخزون من قراءة الكشف. حُسم Q22: الزيادة الناتجة عن مرتجع الجملة تبقى رصيدًا للعميل ثم ترد بسند مستقل. ترتيب الاعتماد: تسليم جملة أصلي أولًا، ثم مرتجع مرتبط به وتكلفته، ثم الرد والقبول المركب. M08 مستمرة وبوابات M05 والربط الرسمي والتحقق المستضاف باقية؛ حاوية التشغيل لم تُحدّث.


2026-11-30 — ADR0124/T343: نجحت إعادة رحلة المتصفح بعد تحسين عرض حقول التصفية والتواريخ فقط؛ هاتف دون JS وسطح مكتب، دون تجاوز عرض الشاشة. تبقى3 حالات وظيفية مختلفة ذات أحدث نتائج نجاح عبر T341/T342؛ إعادة المتصفح ليست حالة رابعة. M08 مستمرة والتالي التسليم الأصلي قبل المرتجع.


2026-11-30 — R11-M08/ADR0125: اكتمل التسليم الفعلي لبند فاتورة الجملة، جزئيًا أو كاملًا، بسند مستقل وحركة مخزون وتكلفة متوسط مرجح وقيد تكلفة وتدقيق ذري وتصحيح محفوظ. التسليم يتبع اعتماد الآجل دون اشتراط سداد التجزئة، ولا يغير ذمة الفاتورة أو التحصيل. نُفذ منع تجاوز كمية البند وتصحيح الفاتورة ذات التسليم النافذ والعكس العام للصرف المرتبط، مع رفض ربط حركة تاريخية بسند جديد. القبول المحلي T346 يشمل التكلفة الصفرية والرقم التسلسلي والتزامن والهاتف دون JS؛ المحاولتان الفاشلتان T344/T345 محفوظتان. السند لبند واحد؛ التجميع لاحقًا. M08 مستمرة؛ التالي مرتجع مرتبط بالتسليم الأصلي وتكلفته ثم رصيد العميل والرد المستقل وفق Q22 والقبول المركب. حاوية التشغيل والربط الرسمي لم يُفعّلا، وبوابات M05 والتحقق المستضاف باقية.


2026-11-30 — R11-M08/ADR0126: اكتملت مراجعة مرتجع التسليم الأصلي: مبالغ البند بعد الخصومات والضريبة وتقريب الهللات، وتكلفة التسليم المحفوظة، وأثره المقترح على المتبقي ورصيد العميل والمخزون والقيود. لا إعادة تسعير بالبيانات الحالية. نجحت14 حالة محددة عبر T347/T348 تشمل الحسابات وPostgreSQL والصلاحيات والقراءة فقط والهاتف دون JS. هذه مراجعة GET فقط؛ لا مصدر مرتجع أو رصيد معتمد أو حركة مخزون/قيد منها، ولا إغلاق لمسار المرتجع أو M08. التالي الحفظ الذري للمرتجع وتصحيحه وربط سجل المرتجعات الفعلي بالمتبقي والتعرض والتحصيل وحمايات التصحيح، ثم رد الرصيد بسند مستقل وفق Q22 والقبول المركب. حاوية التشغيل والربط الرسمي لم يتغيرا؛ بوابات M05 والتحقق المستضاف باقية.


2026-12-01 — R11-M08/[ADR0127](decisions/0127-commercial-return-posting.md): اكتمل المرتجع الفعلي الجزئي والكامل لبند تسليم الجملة الأصلي وتصحيحه المحفوظ، مع المخزون والتكلفة الأصلية والقيد والتدقيق ذريًا. يخفض المستحق ويحفظ الزيادة رصيدًا للعميل وفق Q22؛ لا رد بنكي تلقائي. نجحت18 حالة محددة في T352 تشمل الصلاحيات والتزامن والحراس الأصلية والتكلفة الصفرية والتسلسل والهاتف دون JS. التفاصيل وحدود القبول في TEST_LOG؛ T349/T351 الفاشلان محفوظان. M08 مستمرة؛ التالي رد رصيد العميل بسند بنك/خزينة مستقل وتصحيحه وحمايات استهلاك الرصيد، ثم القبول المركب. حاوية التشغيل لم تُحدّث وبوابات M05 والربط الرسمي والتحقق المستضاف باقية.


2026-12-02 — R11-M08/[ADR0128](decisions/0128-commercial-credit-refunds.md): اكتمل سند رد رصيد عميل الجملة جزئيًا وكاملًا من البنك أو الخزينة المستقلة، وتصحيحه بالحسابات المحفوظة. يمنع تجاوز رصيد العميل أو رصيد المصدر، ويمنع تصحيح مرتجع أو تحصيل يغطي رصيدًا مردودًا قبل تصحيح الرد. الفاتورة والكشف يعرضان صافي المردود والرصيد المتبقي دون تغيير المخزون أو إجمالي التحصيل. دليل القبول المحلي وحدوده في TEST_LOG/T355؛ المحاولات الفاشلة محفوظة. M08 مستمرة؛ التالي قبول دورة الجملة المركبة من الطلب حتى الرد والتصحيحات. حاوية التشغيل وبوابات M05 والربط الرسمي والتحقق المستضاف لم تتغير.


2026-12-02 — أُغلقت R11-M08 محليًا وفق [ADR0129](decisions/0129-commercial-cycle-acceptance.md)/T358: نجح قبول بيع الجملة من المسودة والسعر الخاص وحجز الائتمان إلى الفاتورة والتحصيل والتسليم والمرتجع ورد الرصيد، ثم سلسلة التصحيحات المحفوظة. عادت أرصدة الحسابات والكميات والقيمة والتعرض إلى الأصل، مع منافسة فعلية بين فرعين دون تجاوز الحد أو مقاصة رصيد فرع مع دين الآخر. نجحت3 حالات مركبة تشمل رحلة سطح المكتب والهاتف دون JS؛ الأدلة السابقة وحالات الفشل محفوظة في TEST_LOG. التالي R11-M09 لقبول المشتريات والجملة معًا. R11/M05 للسعة والتفعيل التشغيلي والبوابات الرسمية والتحقق المستضاف باقية؛ حاوية التشغيل لم تُحدّث.


2026-12-02 — أُغلقت R11-M09 وظيفيًا ومحليًا وفق [ADR0130](decisions/0130-purchase-commercial-acceptance.md)/T359–T360: طابقت دورة الشراء والجملة للصنف نفسه المتوسط المرجح والمخزون وذمم المورد والعميل والبنك والقيود، ثم أعادت التصحيحات الأرصدة الموثقة إلى أصلها. نجحت4 حالات مختلفة ذات صلة مع إعادة حالة الفترة المحاسبية، ومنها التنافس على المخزون والهاتف دون JS. أُصلح رفض استعادة عكس شراء ناجح عند تكرار مفتاحه، مع بقاء الصلاحيات ومنع الكتابة الجديدة في الفترة المغلقة. التالي استكمال R11-M05/capacity_prefix_verification للعائلات المتبقية والنشر الموثوق والسعة قبل التفعيل التشغيلي. R11 ما زالت مستمرة؛ حاوية التشغيل والبوابات الرسمية والتحقق المستضاف لم تتغير.
