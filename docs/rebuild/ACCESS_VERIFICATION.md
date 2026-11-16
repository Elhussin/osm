# R02 — التهديدات وخطة إثبات العزل

ADR0066/T150:9 new PostgreSQL supplier cases and3 access/workspace regressions passed, plus49 policy cases (1 new) and2 new real Chromium flows:63 distinct/12 new. Company/actor binding, other-tenant owner resolution and A-owner denial in B, superuser/companyadmin/branch denial, accountant readonly and live role withdrawal, intended company identity read after branch withdrawal; completed write recovery denied before supplier lookup after actual ownership transfer. SQL identity/history/deferred completeness, restricted role positive create/edit plus forbidden update/delete, additive guard migration, concurrent replay/version competition, audit rollback, strict input/duplicate code, no financial/stock effects, CSRF negative/positive and22-record list/21-revision pagination tested. Six screenshots reviewed; no official fiscal/provider evidence. Failed T147–T149 retained.

ADR0064/T145: composed local cash-sale PostgreSQL cycle proves unpaid/part-paid delivery denial, overpayment no effects, same payment/return request recovery, return stock and JE source identity, clinical-free financial snapshot, closed-shift return denial, later-shift payout preserving old count and withdrawn permission recovery/read denial. Source fiscal activation is rejected first and isolated only in test preparation; actual writers and SQL remain real. Two new service cases +14 retained billing cases and2 new desktop/phone-no-JS browser flows passed (18 distinct),4 screenshots reviewed. No identity/session implementation changes or fresh official compliance proof.

ADR0063/T144:18 PostgreSQL cases passed in287.381s (10 new HTTP,5 review regressions,3 core replay regressions), plus4 Chromium cases (2 new approval/correction,2 review regressions). Actual stock/JE/cash results, signed actor/source intent and expiry/stale-review denial, withdrawn scope/superuser/tenant/unknown denial, CSRF negative+positive, full correction LIFO/replay after closure,21/20 history/redaction/read-only methods and no ledger queries for cashier. Six desktop/phone-no-JS screenshots reviewed; failed fixture/zero-selection attempts retained T143. Only existing fiscal fixture gate isolated; no successful posting mock or official credit-note proof.

ADR0062/T142:19 new PostgreSQL return cases+11 affected PostgreSQL regressions,9 pure allocation cases and2 Chromium/PostgreSQL flows passed (41 distinct). Source tenant/withdrawal/superuser/custody/period/cash/mixed-register denial, replay after closure/same-key concurrency/correction LIFO, child preclaim/audit/movement rollback, exact stock/lot/serial/zero/service/paid-line rounding, SQL incomplete/wrong value/stock identity/late edit and original-source fencing, restricted runtime/source grants/additive preservation/public absence, frozen old counts and ledger-read separation. Two screenshots visually inspected; only existing fiscal invoice fixture boundary isolated, no successful stock/JE posting mocked. HTTP approve/correct UI and complete-sale acceptance remain pending; no official credit-note proof.

ADR0061/T138:8 pure valuation cases (no DB-isolation claim),5 new PostgreSQL HTTP+1 affected correction regression and2 actual Chromium/PostgreSQL cases passed,16 distinct. Current role/branch withdrawal/superuser/tenant/unknown denial, corrected-source conflict, partial-delivery caps, no ERP writes/forged price/source ignored, prior payment refund cannot invent cashback, CSRF denial then valid preview, redacted desktop1440/phone390-no-JS screenshots visually inspected. No return writer, stock/cash posting, reversal or fiscal authority proven by review.

ADR0060/T137:10 new PostgreSQL HTTP cases+2 invoice regressions and2 new Chromium flows+2 invoice regressions passed (16 distinct). Readonly role/conditional forms, branch withdrawal/superuser/tenant/unknown before aggregates, server-selected actor/source despite forged fields, CSRF denial/positive delivery+correction, GET-only redacted/no-write details, strict input and remaining caps, original recovery after refund/correction/reversal, exact21/20 scoped history/materialized projections; desktop1440 and phone390 no-JS partial/full/correction with screenshots visually inspected. Only existing fiscal fixture boundaries isolated; no new core posting mocks, runtime data seed or official/partial-financial-return proof.

ADR0059/T136:14 new real PostgreSQL delivery cases +8 affected regressions passed. Tenant/branch withdrawal/superuser and correction permissions; authorized replay, competing/same-key delivery and correction, audit rollback, full payment service/SQL denial, exact tracked lot/expiry/return, non-stock no fictitious movement, unrelated stock-event and correction membership denial, sealed/late-line/orphan/overdelivery/detached order event SQL guards, restricted runtime insert/read and update/delete denial, additive preservation/public absence. Only pre-existing fiscal fixture boundaries isolated; no new HTTP/browser or financial-return/compliance proof.

ADR0058/T133:12 new PostgreSQL statement cases +34 payment/shift regressions and4 actual Chromium/PostgreSQL cases passed (50 distinct). Prove no journal queries/totals for cashier, explicit ledger grant, tenant/branch/revocation/superuser denial before aggregation, read-only/redacted GET and bounded pages, live receipt/count serialization, handover after payments, frozen historical count/cutoff, same-branch account-activity isolation and actual mobile-no-JS/desktop count/approval flows. No mocked successful accounting or full-account/provider/compliance claim.

ADR0057/T132:8 new real PostgreSQL HTTP cases +2 invoice regressions and2 new Chromium cases +2 invoice browser regressions passed (14 distinct). Prove CSRF deny/positive, server-selected actor/source despite forged fields, branch withdrawal before payment queries, tenant/unknown ID denial, refund permission/link hiding, historical replay after shift close, GET-only/no ERP writes, bounded history21/20, redacted receipt/conditional ledger, reversed invoice zero collectible balance, phone390 no-JS/desktop1440/print1/HTMX print-scope cleanup. Financial fixture boundaries only are isolated; no cash posting mock or physical printer/provider claim.

ADR0056/T126–T128:14 new PostgreSQL cash/ledger-HTTP/closed-refund-period cases plus49 existing invoice/shift/manual-journal cases passed (63 distinct). Cover branch/tenant/unknown IDs, custody/pending handover, authorization before replay/refund/superuser denial, runtime grants, source/amount/late-line/deferred guards, collection/refund concurrency, rollback/counter, additive preservation/public absence, manual-ledger HTTP denial and service/direct-SQL closed refund-period denial. Successful accounting paths are real PostgreSQL; only the pre-existing fiscal boundary is isolated in synthetic invoice fixtures, with explicit failure injection for rollback tests. Dedicated payment/receipt UI and complete reconciliation acceptance remain pending.

ADR0055/T124:10 new pure checkpoint-policy tests plus30 existing pure lifecycle/EGS/XML cases passed on Windows/Linux. Closed flags reject caller enablement and raw HTTP/SDK/generic-success inputs; no database, permission, provider-response authentication or concurrency proof from this stage. PostgreSQL authority/grants are unchanged from T123.

ADR0054/T123:11 PostgreSQL cases verify genesis permissions before replay, branch withdrawal, revoked integration role, superuser denial, cross-company no file read, role/current-claim changes during public context load, immutable genesis/runtime archive-write denial and migration/public-schema isolation. These stage checks do not replace I01-I20 or prove saved final-artifact authority. No final archive can be inserted at this stage.

ADR0042: test_ubl_schema يختبر فاتورة كاملة موقعة صناعيًا مع إثبات بصمة المصدر قبل/بعد الغلاف، وربط proof السياسة بنفس raw SHA وفحص xmlsec1 وXSD فعلي. الأصل والمشتق منفصلان ببصمتين؛ أخطاء بيانات/غلاف وروابط وschema hints/cache/imports/atomic/timeout/compile تفشل. لا شهادة provider أو full XAdES/صلاحيات/tenancy أو اعتماد إصدار من هذه الاختبارات الخالصة.

ADR0041: test_signature_policy يتحقق من رفض استبدال URI/hash/MimeType أو ObjectReference حتى مع إعادة حساب المراجع والتوقيع، ومن رفض السياسة implied والتحويلات/البنية غير المدعومة. عينات حقيقية لكلا المنحنيين تقارن بـxmlsec1 ومخطط ETSI للخصائص فقط، وapproval/full-XAdES/invoice-schema/QR/trust/finalization تبقى false. لا إثبات tenancy/DB أو full invoice schema من هذه الاختبارات.

ADR0040: test_reference_verification يختبر الربط الرياضي الحقيقي وتغيير/إعادة توقيع مراجع ووقت وشهادة وتحويلات، ومقارنة xmlsec1 مستقلة2/2 مع SignedInfo. اختبار تغطية فارغة يثبت أن رياضيات سليمة لا تعني تغطية بيانات الأعمال؛ واختبار QR مستبعد يظل qr_verified=false. لا إثبات عزل PostgreSQL أو سياسة/QR/schema/trust كاملة من هذه الحالات.

ADR0039: sales_tests.test_signed_info يثبت C14N1.1 وnamespace context وتوقيع SignedInfo الحقيقي وOpenSSL والرفض عند Type/ترميز/IDs/سياق/خوارزمية غير مدعومة. حالة متعمدة تغير بيانات الفاتورة خارج SignedInfo وتبقي الإثبات الجزئي ناجحًا مع reference_digests_verified/can_finalize=false؛ ليست اختبارات صلاحيات/عزل PostgreSQL أو صحة مرجع/شهادة أو اعتماد invoice.

ADR0038: sales_tests.test_stamp_crypto اختبارات primitive خالصة وOpenSSL CLI فعلي بمفاتيح صناعية مؤقتة؛ لا تعد إثبات عزل PostgreSQL أو صلاحيات توقيع ERP أو ثقة شهادة. لا استدعاء من views/services الحالية، وبوابات الاعتماد النهائية false؛ التحقق من التفويض يظل مطلوبًا عند ربط عامل الأعمال لاحقًا.

ADR0037: sales_tests.test_artifact_validation يختبر SDK فعليًا على مرشح قياسي محفوظ ومبسّط غير موقع، والتفويض بعد SDK وسحب الدور/التعافي والتكرار/التنافس/rollback وحراس التقرير والمنح والترحيل. يثبت رفض غياب QR/SIGNATURE في التشخيص المبسّط، وإبقاء بوابات الثقة/finalization false. النتائج الفعلية وحدودها في TEST_LOG؛ لا SDK approval أو provider compliance من stubs.

ADR0036: sales_tests.test_artifact_candidates يختبر حفظ bytes متعددة دون محوها، والتكرار/rollback/التنافس/التعافي ورفض المطالبة القديمة وسحب الدور أثناء المحرك والعزل والمنح وحراس PostgreSQL والترحيل. حالة فعلية بمحرك Docker تحفظ QR اصطناعيًا غير صالح بوصف unverified بعد تطابق البصمة، وترفض UUID متغيرًا وXML محظورًا؛ ذلك لا يثبت صلاحية توقيع أو مخطط. النتائج الفعلية في TEST_LOG.

ADR0035: sales_tests.test_generation_hashes يختبر حدود المعاملات، خسارة المطالبة وسحب الدور أثناء الحساب، رفض إعادة الطلب/القراءة بعد السحب والعزل، وربط النتيجة والتزامن وحراس PostgreSQL والمنح والترحيل. يتضمن حالة محرك Docker فعلية على المدخل المحفوظ؛ مخرجات mock في بقية حالات التخزين لا تثبت المحرك. النتائج الفعلية في TEST_LOG.

تثبيت المدخل ADR0034: sales_tests.test_generation_inputs يغطي التخصيص الأحادي/rollback/replay والتعافي ورفض المطالبة القديمة وخطأ SQL والمنح المقيدة والعزل والترحيل؛ نتائج التنفيذ الفعلية وحدودها في TEST_LOG. لا ادعاء تحقق توقيع أو XML كامل من حارس SQL.

امتداد نواة الفاتورة ADR0023: sales_tests.test_invoices يختبر بوابة الرفض الافتراضي دون عدادات/قيود، ونواة الربط الذري تحت عزل بوابة التفعيل داخل الاختبار فقط، وعدم منح الكاشير ledger.post، والتكرار بعد سحب الدور/الفرع، ورفض شركة أخرى، وقراءة تاريخ مالي بلا كشف ملف العميل، والمنح المقيدة وحراس المصدر والأسطر. browser_tests.test_invoice_browser ينشئ بيانات صناعية للنواة ويقرأ السجل على الهاتف دون JavaScript وسطح المكتب، دون أزرار إصدار أو عكس أو كشف بيانات العميل. نتائج الاختبار وحدودها في TEST_LOG؛ لا يعتبر عزل البوابة SDK أو اختبار امتثال أو اتصالًا رسميًا.

امتداد R10-M05: sales_tests.test_billing يختبر إعداد الترحيل وإصداراته والحظر والتنافس وrollback والمنح والعزل، والإسقاط المالي لمحاسب دون قراءة كتالوج أو ملف طبي، مع مراقبة SQL لمنع تحميل OrderRevision أو الوصفة أو الصورة. يختبر إخفاء الحسابات عن الكاشير، وسحب الدور رغم superuser، ورابط العميل ونطاق الشركة وغياب الجدول في public وHTTP/CSRF. browser_tests.test_billing_browser لمسار الإعداد والمراجعة على سطح المكتب والهاتف دون JavaScript؛ نتائج التنفيذ في TEST_LOG. هذا لا يثبت إصدار فاتورة أو ترحيلها أو اتصال الهيئة.

امتداد R10-M04: sales_tests.test_orders يغطي الطلب والوردية والعميل والفحص والتسعير والحجز والتكرار والتنافس والمفاتيح الفرعية وrollback وPostgreSQL/runtime وHTTP/CSRF. فحص read يشمل كل تاريخ الوصفة، ولا تمنح invoice.confirm وصولًا عامًا للمخزون. browser_tests.test_order_browser لسطح المكتب وإعادة التسعير والهاتف دون JavaScript وعميل بلا معرف خارجي. هذه خريطة التحقق؛ نتائج التشغيل الفعلية وحالته في TEST_LOG وSTATUS، وليست أسماء الاختبارات وحدها دليل نجاح.

امتداد R10-M03: sales_tests.test_taxes يغطي النطاق والعميل والشركة وCSRF والتكرار والتزامن وفشل التدقيق والإصدارات والمنح ودورة إنشاء تحت دور PostgreSQL مقيد، مع اختبار غياب الجداول من public وترحيل إضافي يحفظ الكتالوج. test_tax_amounts يثبت الحساب المستقل والحدود، ومتصفح test_tax_browser يغطي الخصمين والتاريخ الثابت والهاتف دون JavaScript. حالة التشغيل الفعلية وأي فشل في TEST_LOG؛ وجود هذه الاختبارات وحده لا يعني نجاحها أو امتثال XML.

التاريخ: 2026-11-09. السياسة الحالية في rebuild/access/policy.py، وحالات P01–P40 في access-matrix.json؛ الأربعة اختبارات الإضافية تتحقق من السجل وحد الشركة لكل فعل واستقلال التقييم بين الطلبات. هذه اختبارات Python فقط.

## حدود الثقة
المتصفح غير موثوق، بما فيه host غير مسجل وtenant/schema وbranch/user/provider identifiers. يتم اعتماد المضيف من الدليل قبل الجلسة، وحل المستخدم من المخطط الصحيح، وتحميل التعيينات والفروع الحالية في الخادم. لا تمرر dataclasses من JSON العميل إلى permits مباشرة.

مخرجات permits ليست token أو موافقة أبدية. يُعاد التحقق عند كل عملية، وفي العامل قبل الأثر. queryset محمل قبل تغيير tenant_context لا يعاد استخدامه. UUID عشوائي يقلل التخمين لكنه ليس تفويضًا. الأخطاء العامة لا تكشف إن كان المستند أو البريد موجودًا في شركة أخرى.

## مصفوفة التهديدات والاختبارات المتبقية
الحالة الأصلية لجميع I01–I20 كانت planned في R02؛ الأدلة الجزئية الجديدة أدناه لا تغلق البنود الكاملة تلقائيًا. IDs ثوابت تُحفظ عند تحويلها لاختبارات Django/PostgreSQL. لا تغلق R04 قبل نجاح بنودها الخاصة بالهوية والعزل؛ البنود المرتبطة بوحدات لاحقة تُغلق في مراحلها المحددة في الجدول. لا تختزل أي بند في اختبار سياسة P.

تحديث R03: اجتاز الأساس محليًا I01، وجزء المصادقة الداخلية من I02، واستقلال مخزن الجلسات من I03، ورفض النطاق غير المسجل من I04، وschema_context بعد استثناء من I06، ومنع runtime من CREATE schema/table وتعديل الدليل من I11، ورفض الشركة المعلقة من I12. هذه أدلة جزئية محددة في foundation_tests/test_schemas.py وverify_runtime_role؛ لا تعني اكتمال تسجيل الدخول HTTP أو الدعوات أو الفروع أو العامل أو بقية أجزاء البنود. الجدول أدناه هو متطلبات الإغلاق النهائية في مراحلها.

تحديث R04: تنفذ access_tests اختبارات HTTP للدخول ورفض cookie شركة أخرى وCSRF وخواص cookie الإنتاج، ونطاق الفروع قبل count، وسحب الدور أثناء session، وتزامن طلبات شركتين، ونقل ملكية متزامن، واستعادة الروابط المقيدة بالشركة والغرض والصلاحية، وقيود audit بدور PostgreSQL محدود. النطاق الحالي I02–I10 وI12 وI19 وI20 في بيانات الهوية والفروع، مع إعداد محلي لـI14/I17. يبقى I13 للتنزيل/cache والتصدير عند بناء تلك الوحدات، وI14/I17 للإرسال الفعلي ومصادقة queue في R13، وI15/I16/I18 لمراحل الأعمال. لا اختبار متصفح بصري أو قناة بريد فعلية في هذا الدليل؛ مرجع الحدود ADR 0005.

| المعرف | التهديد/السيناريو | الدليل المطلوب والنتيجة | المرحلة |
|---|---|---|---|
| I01 | وجود user/auth/session مشترك أو جدول ERP في public | فحص catalog جداول PostgreSQL: دليل شركات فقط، وidentity/auth/session داخل A وB | R03/R04 |
| I02 | إعادة استخدام حساب A للدخول إلى B | مستخدمان بنفس اسم الدخول في مخططين بكلمتي مرور مختلفتين؛ لا تقبل كلمة مرور A في B | R04 |
| I03 | إرسال cookie A إلى مضيف B | حتى عند حقن cookie يدويًا لا ينتج مستخدم A أو صلاحياته؛ اختبار خصائص cookie الإنتاج وCSRF | R04 |
| I04 | host مجهول أو schema/company_id داخل body/header | رفض دون fallback ودون الوصول لجداول أعمال أو تبديل المخطط | R04 |
| I05 | الاسترداد/الدعوة على شركة أخرى | نفس UUID أو اسم الدخول لا يسمح باستهلاك رابط A في B؛ لا enumeration للبريد | R04 |
| I06 | اتصال A ثم B بعد استثناء أو connection reuse | اختبارات PostgreSQL متتابعة وطلب متزامن: لا أثر متبق من schema أو actor A في B | R04 |
| I07 | FK أو ID من فرع غير مسموح | lookup/list/count/search/relations/export تلتزم نطاق الفروع؛ لا تسريب بالعداد أو خيارات الحقول | R04 ثم كل وحدة |
| I08 | إلغاء دور أو BranchAccess أثناء جلسة | الطلب التالي والعامل يرفضان؛ لا cache stale يتجاوز الإلغاء؛ إعادة تحقق قبل الترحيل | R04 |
| I09 | company_admin يرفع نفسه أو يوسع Role مستخدم | خدمة المنح لا تمنح خارج صلاحيات المنفذ ولا owner؛ اختبار direct POST وrole edit وتأثير المنح المتعدي | R04 |
| I10 | حذف/تعطيل آخر مالك أو عمليتان متزامنتان لنقل الملكية | قفل ومعاملة وبديل نشط وإعادة مصادقة؛ يبقى مالك واحد على الأقل | R04 |
| I11 | CREATE schema أو SQL search_path من runtime | دور runtime بلا DDL/superuser، وschema من دليل موثوق؛ اختبار صلاحيات اتصال منفصل عن migrations | R03/R04 |
| I12 | شركة provisioning فاشلة أو معلقة | منع login/ERP/background حتى ready؛ provisioning قابل للاستعادة دون نشر بيانات ناقصة | R04 |
| I13 | ملف/تصدير/cache بنفس key في شركتين | مفاتيح تشمل company UUID، وdownload يعيد التحقق؛ لا URL عام يكشف ملف الشركة الأخرى | R04 ثم R06/R14 |
| I14 | مهمة خلفية تحمل actor/schema مزورًا أو دورًا ملغى | حل company/actor في worker وإعادة التفويض وإعادة السياق بعد exception؛ لا ORM instances عبر queue | R04/R13 |
| I15 | invoice.branch_id أو created_by أو state مزور | الخادم يستخلص/يتحقق الحقول ولا يسمح بتغييرها بعد الاعتماد؛ رفض atomic بلا أثر جزئي | R10 |
| I16 | نقل مخزون من فرع مخول إلى غير مخول | إذن الفرعين ورصيدان وحركتان متوازنتان داخل معاملة؛ لا تأكيد قبل فحص الوجهة | R08 |
| I17 | اختيار ProviderConnection من شركة/فرع/بيئة أخرى | صلاحية provider.configure منفصلة عن insurance.submit؛ حسابات وأسرار وعناوين معزولة ولا fallback للإنتاج | R04/R13 |
| I18 | تفويض صحيح لكن مستند مرحل/مبلغ غير صالح | الخدمات ترفض انتقال الحالة والتكرار/المبالغ؛ إذن الوصول لا يتجاوز قواعد العمل | R08–R13 |
| I19 | public login/admin أو is_superuser يفتح جميع الشركات | لا auth endpoint في public، وadmin flags لا تتجاوز ERP؛ حسابان مستقلان حتى مع UUID اختبار متكرر | R04 |
| I20 | نشر معرفات أو بيانات تأمين أو أسرار في audit/errors | اختبار log capture ورسائل الخطأ والmetadata وحق الوصول للسجل؛ لا tokens/PII غير لازمة | R04/R13 |

## شروط ربط السياسة في R04
- يبنى Principal/CompanyContext من بيانات موثوقة حية؛ User ضمن schema واحد، لا memberships متعددة الشركات.
- ResourceScope.branch_ids مجموعة كل الفروع اللازمة للعملية. قراءة العميل المشترك تستخدم فرع العلاقة المصرح له، ولا تحول وجود رابط واحد إلى قراءة جميع وصفاته.
- توجد خدمات منفصلة للتفويض وتصفية querysets والمنح ونقل الملكية. ليست permits بديلًا عن هذه الخدمات أو حماية middleware أو قاعدة البيانات.
- ROLES الحالية قوالب ثابتة مقصودة في R02. إن أضيف تخصيص أدوار من قاعدة البيانات، يجب تحميل permissions من سجل الأكواد المسموح وبنفس scope والتحقق من المنح المتعدي، واختبار resolver قبل تفعيل محرر الأدوار. لا تسمح قيمة role مجهولة بوصول احتياطي.
- أوامر الإدارة تستخدم actor موثقًا أو هوية provisioning مع سجل مستقل؛ امتلاك shell ليس ترخيصًا لواجهة عامة تتجاوز الشركة.

## التشغيل الآن
من جذر المستودع وباستخدام Python صالح:

```powershell
python -m unittest discover -s rebuild/tests -v
```

تم التشغيل بمفسر Python المرفق بتبعيات التطبيق. لا حاجة Django أو PDM لاختبار السياسة المجردة. نجاحه لا يثبت I01–I20 ولا يغلق R03/R04.

## تحقق مصفوفة المخزون R08-M01
inventory_tests وbrowser_tests/test_inventory_browser تغطي I07/I08/I13 على أرصدة ومستندات المصفوفة: تصفية قبل aggregate/lookup، فرع وشركة وفاعل آخر، سحب الدور بعد المعاينة، وتوقيع ومدة وإعادة تفويض. اختبارات receive/reverse والتكرار/rollback/التزامن وقيود الحركة والمنح لا تغلق I16 للتحويل أو الحجز/الصرف أو الجرد؛ تظل تلك أدلة مستقبلية R08-M02/M03. لا proof إنتاج لمجرد حقل reserved أو لقطة تفويض داخل معاملة.

## تحقق الحجز R08-M02
أضيف test_reservations لتنافس المخزون والتكرار وrollback وسحب الدور حتى replay، وقيود المعادلة ومنع تعديل الهوية والأحداث تحت دور PostgreSQL محدود. اختبارات HTTP ترفض فرعًا/شركة أخرى وكمية أكبر وإصدارًا قديمًا وCSRF، وخيارات الأصناف تصفى قبل حد100 والبحث. متصفح Chromium يختبر الصرف والتحرير بالأوامر المسماة، والهاتف دون JavaScript والإلغاء والعكس وانعكاس المتاح في المصفوفة. النتيجة النهائية والدليل العددي في TEST_LOG؛ يظل I16 للتحويل وR08-M03 غير مغلق بهذه الاختبارات.

## تحقق التحويل والجرد R08-M03
test_operations يضيف إثبات I16 على النقل الداخلي الفوري: إذن الفرعين وstock.read معًا، وحركتان متوازنتان ورصيدان داخل المعاملة، ومنع استهلاك المحجوز، وrollback والتكرار والعكس. lookup والقائمة تصفيان قبل الحد والعداد، ورفض الوجهة المزورة وسحب الدور على replay واختبارات schema أخرى. اختبار ترحيل فعلي بين inventory.0002 و0003 يثبت backfill فرع حركات الإضافة والصرف دون تغيير التاريخ، ودور runtime ينفذ نقلًا وعكسًا وجردًا دون UPDATE/DELETE على مستنداته أو حركاته. الجرد يثبت snapshot قديمة وكمية أقل من المحجوز وقراءة مطابقة ومنع العكس بعد حركة لاحقة. النتيجة النهائية في TEST_LOG؛ لا إثبات دفعات/تسلسلات أو شحن/استلام مؤجل بهذا النطاق.

## تحقق الملصقات R08-M05
test_labels يثبت catalog.read الحي، ورفض شركة أخرى وسحب الدور حتى مع superuser وCSRF، وعدم تغير الرصيد أو الحركات أو التدقيق عند المعاينة. URI صورة الرمز مضمّن في HTML محمي no-store وليس ملفًا عامًا. الأسماء والمواصفات تخص الكتالوج المشترك دون رصيد فرع أو بيانات عميل أو سعر خاص، لذلك لا تستلزم stock.read. اختبارات المتصفح تفك صورة فعلية بقارئ مستقل وتفحص print media؛ لا تثبت جهاز قارئ/طابعة أو سجل طباعة ورقية ناجحة. أغلقت M05 بأدلة T030/T033، مع حفظ تعذر إعادة التحقق المحلي T032 وفشل CI السابق T031.

## تحقق التتبع R08-M04
inventory_tests.test_tracking يثبت نطاق الموضع والفرع والشركة وCSRF وسحب الدور عند replay، والمطابقة بين الحركات والإجمالي والحجز والتفصيل، والتنافس والعكس بهوية محددة ورفض المنتهي. دور PostgreSQL المقيد ينفذ الاستلام والحجز والصرف والنقل والجرد والعكس، ويمنع تعديل الدفعة أو هوية الموضع وحذفه. اختبارات الترحيل ترفض تاريخ جهاز بلا mapping وتحفظ تاريخ الصنف غير المتتبع. اختبار المتصفح يعرض تاريخ الفرع المسموح بعد انتقال الجهاز دون كشف المستودع الآخر؛ الأدلة النهائية في TEST_LOG.

## تحقق الملف الضريبي R09-M01
finance_tests.test_fiscal مخصص لنطاق الشركة وإعادة التفويض ورفض دور المخزون/الكاشير ومسؤول الربط المنفرد، مع اختبار superuser بعد سحب الدور. PostgreSQL يختبر التنافس والقيود والنسخ الثابتة ودور runtime وغياب جدول finance من public. HTTP يختبر CSRF وبيانات connected/compliant/production المزورة دون تفعيل، ومتصفح يختبر الإعداد والتصحيح وسطح المكتب والهاتف دون JavaScript. النتائج الفعلية في TEST_LOG؛ هذه ليست أدلة XML أو توقيع أو اتصال ZATCA.

## تحقق دليل الحسابات والفترات R09-M02
finance_tests.test_setup تختبر عزل الحساب والأب والفترة، ورفض مسؤول الشركة والكاشير وسحب دور المحاسب حتى replay وsuperuser، وCSRF والحقول المزورة وغياب الجداول من public. اختبارات PostgreSQL للحدود الشاملة والتجاور والتداخل والتنافس وتاريخ الملف الضريبي وrollback والمنح. account/period identity لا تعدل تحت runtime ولا تحذف كياناتها أو عملياتها؛ الحالة والاسم المسموحان فقط يتغيران. تظل شروط قيد/فرع/فترة عند الترحيل في M03/M04 بحاجة لإثبات منفصل. النتيجة الفعلية في TEST_LOG.

## تحقق القيود R09-M03
finance_tests.test_journals يختبر المبالغ والتوازن عند commit والهويات والمنح والإصدارات والتكرار والتنافس والعكس وrollback والتسلسل، وسباق إغلاق/ترحيل وإلغاء فترة/إنشاء مسودة. HTTP يختبر تصفية الفروع وخياراتها في HTML المرسوم وlookup لشركة/فرع آخر وCSRF وسحب الدور/الوصول حتى replay. المشغلات tenant-local وبـSECURITY INVOKER وsearch_path=pg_catalog، والمنح تمنع تغيير/حذف المرحل والإصدارات والعمليات. متصفح القيود يشمل سطح المكتب والهاتف دون JavaScript وتاريخ اللقطات والفترات. الأدلة العددية الفعلية في TEST_LOG؛ لا SQL أو mock لإثبات امتثال الهيئة، والموازين M04.

## تحقق تقارير R09-M04
finance_tests.test_reports يختبر تصفية الفرع والشركة قبل المجاميع والعد، ورفض الفلاتر والتواريخ والحساب المزور وسحب الفرع والدور حتى superuser، والمطابقة والأرصدة والصفحات واللقطة أثناء ترحيل متزامن، والقراءة تحت runtime دون أثر كتابة. browser_tests.test_report_browser يختبر البحث وروابط المصدر وسطح المكتب والهاتف دون JavaScript. نتائج التنفيذ الفعلية في TEST_LOG؛ وجود الملفات لا يعني نجاحها.

## تحقق R10-M01
sales_tests.test_registers يختبر جمع الأدوار ونطاق الفرع والشركة والحقول المزورة وCSRF وسحب الوصول والدور حتى replay وsuperuser، والتزامن وrollback والمنح وهويات الصندوق والأحداث وغياب الجداول من public. اختبار ترحيل إضافي يحفظ دليل الحسابات والفترة والقيود والأسطر السابقة؛ بياناته صناعية. Chromium للشاشات والتاريخ والبحث والهاتف دون JavaScript. الإثبات العددي الفعلي TEST_LOG وليس وجود الملفات.

## تحقق R10-M02
sales_tests.test_shifts يثبت نطاق الفروع والشركات وCSRF واختيارات الصناديق وحماية هوية الفاتح/الحائز، ورفض قبول التسليم من غير المستلم وسحب صلاحياته قبل القبول، وإعادة تفويض replay حتى superuser. PostgreSQL للحراس والمنح والحدث الإلزامي والحالات النهائية والجرد والتزامن والذرية؛ متصفح بحسابين مستقلين وهاتف دون JavaScript. الدليل العددي الفعلي في TEST_LOG؛ ليس هذا اختبار تحصيل أو دفتر نقد متغير قبل M06.
# إضافة تحقق R10-M05 — المستند وXML

GenerationReservationTests وفق ADR0032 تستخدم PostgreSQL مخصصًا للحجز الأحادي والمطالبة الأولى عند commit، وإعادة المحاولة والاستئناف بإصدار وفحص stale claims عبر SQL، ومنع إلغاء/توليد تشخيصي بعد الحجز، والتنافس وrollback والمنح والصلاحيات والشركة/الفرع وسحب المنح. تعاد معها اختبارات تحضير المستند السابقة المتأثرة. لا يثبت الحجز وجود artifact أو سلسلة ICV/PIH أو توقيع أو سياسة انتهاء/إكمال؛ لا إنتاج وT069 باقٍ.

FiscalPreparationTests وفق ADR0031 تختبر PostgreSQL لربط UUID مستقل بالمصدر ووحدة EGS، والثبات ومرشح XML بلا SDK/أثر مالي، والإلغاء المحفوظ وخلف أحادي دون رفض مزود مصطنع، والمصدر/الوحدة/الفرع/الشركة والصلاحيات بعد السحب وsuperuser، والتنافس وrollback وحراس SQL والمنح والترحيل. قاعدة الاختبار المخصصة test_optics_rebuild_fiscal_preps لا تشارك تشغيل T077. النتيجة الفعلية في TEST_LOG، لا إغلاق سلسلة أو SDK من اختبارات التحضير.

EgsRegistryTests وفق ADR0030 تختبر PostgreSQL للإعداد في النطاقين والتاريخ والتكرار والتنافس وrollback والمنح والحراس والشركة/الفرع/superuser وسحب provider.configure، وحفظ الملف القديم وترحيل إضافي وغياب الجدول من public. لا تثبت شهادة أو SDK/سلسلة. بعد تعارض T077 مع تشغيل مستقل على قاعدة الاختبار المشتركة يستخدم التحقق قاعدة test_optics_rebuild_egs_registry المخصصة، ولا تعتمد نتيجة التشغيل المشترك المتأثرة دون إعادة.

T076/ADR0029 يفحص صورة Linux وتشغيل web غير root وغياب أسرار مالك DB وملف .env وأصول المضيف، وصحة HTTP ورفض Host غير مسموح، واختبار PostgreSQL runtime الحقيقي لمنع إنشاء schema/table وكتابة directory. هذا تحقق تشغيل وصلاحيات DB، لا إعادة تنفيذ I01–I20 أو كامل اختبارات الأعمال. لم توجد شركة محلية؛ لم يدع نجاح دخول مستخدم أو workflow من healthcheck.

اختبارات EgsContractTests وفق ADR0028 خالصة: ثبات وحدود الهوية، اتساق الشركة/الفرع، المسارات والوقت وUUID/البديل، ورفض مفاتيح/عدادات/تفعيل في العقد. لا تثبت actor authorization أو DB/session isolation أو تزامن السلسلة أو CSR/SDK. لا يضاف دليل I01–I20 من هذه الاختبارات؛ سجل الوحدات والتوليد يحتاج إثبات PostgreSQL مستقلًا لاحقًا.

ADR0027: اختبارات HTTP لسجل الفحص تتحقق من الفراغ والصفحات والترتيب، والحالات الثلاث وغياب التقرير الخام ومفاتيح العمليات والسبب، وGET بلا كتابة أو استدعاء adapter وPOST405، ومنع سحب الفرع وشركة أخرى ومرجع مجهول. متصفح يراجع سطح المكتب وهاتف390 دون JavaScript والتفاصيل والتحذير وعدم تجاوز العرض؛ نتائج التشغيل الفعلية في TEST_LOG.

ADR0026: sales_tests.test_validation_attempts يتحقق من PostgreSQL للتكرار والتزامن وتاريخ passed/failed/blocked، وrollback التدقيق وسحب الوصول أثناء SDK وقبل replay، وعزل الشركة ومنع المعاملة حول SDK، وبنية التقرير وربطه وimmutability ومنح runtime والترحيل الإضافي. وجود الاختبارات ليس نجاحًا؛ النتيجة الفعلية في TEST_LOG. mocks لا تعوض T069.

تقرير ADR0025 يختبر PostgreSQL مع منع شركة/فرع آخر ومرجع مجهول قبل adapter، ومنع معاملة DB، وتغير بصمة XML بتغير العداد، وعدم حدوث كتابة أو تغيير التقرير من نسخة القواميس. نتيجة adapter صناعية تختبر عقد الربط فقط؛ ليست دليلًا إضافيًا على نجاح SDK الفعلي أو التوقيع.

T068 يغطي شركة/فرع/عميل آخر، سحب الصلاحية قبل replay، CSRF والحقول المزورة، تزامن الإصدارات وrollback، ومنح runtime الثابتة وقيود PostgreSQL لربط تعريف المستند بالطلب والفاتورة. يغطي بقاء معرف العميل دون تغيير، وعدم كتابة قيد/مخزون عند إعداد المستند أو توليد XML، ورفض استدعاء Java داخل معاملة. الاسم التجاري المالي المصرح به مستقل عن بيانات العميل الطبية؛ لا توسعة لأدوار ERP. T069 تحقق SDK متعذر جزئيًا وليس دليل امتثال أو فتح إصدار.

ADR0043/T095: strict QR transport matches explicitly trusted expected byte fields against one root payload and exact source hash. No HTTP/roles/tenant DB access, no authorization or tenancy proof from pure tests. Tests cover malformed/truncated/duplicate/wrapped/missing/context-substituted payloads and false approval gates. Independent financial/signature/certificate derivation and protected live-claim integration remain unfinished; no finalization or chain advance.

ADR0044/T096: internal QR association rebuilds checked unsigned financial source and freshly verifies exact-byte signature/references before deriving tags. No imported proof or candidate-derived financial expectation. Trusted snapshot/context/certificate selection remains a future authorized live-claim service boundary; no HTTP/DB/roles or tenancy evidence added. Simplified and standard controls, two curves, altered source/financial content/QR/certificate/context/profile/encoding rejection passed. QR/provider/issuer-trust/finalization gates remain false.

ADR0045/T098: fresh exact-byte proof orchestration only, outside atomic; schema/policy/QR hashes, reference proofs and explicit profiles must agree. No HTTP/roles/DB/claim authorization added; pure controls are not tenancy proof. Actual complete signed invoice/whole-schema plus wrong policy/original schema/excluded QR failures and separate stitching/blocked/buffer/atomic boundary tests passed. Persistent evidence requires authorization and live-claim fencing after engine work. local_checks_passed never grants issuance/trust/provider approval.

ADR0046/T100: FiscalArtifactProof uses saved-candidate authorization (provider.configure + invoice.read/confirm and branch), current-claim/source checks before replay and after outside-transaction engines. Saved unsigned source must equal reconstructed immutable invoice/preparation context. SQL claim fence and append-only/report/source/false-gate guards plus runtime SELECT/INSERT-only permissions tested on PostgreSQL. Tests cover replay/concurrency/audit rollback, recovery/revoked role/cross-company denial, source-profile change, migrations/public absence/runtime denial, and actual signed exact-byte saved candidate. Failed/blocked throws without a success row; no new HTTP/roles/session behavior, candidate remains unverified. Deployment-selected expected certificates/profiles and protected signing context remain unfinished; no provider/issuer trust from local evidence.

ADR0047/T102: configured evidence worker selects a pinned deployment public context only after saved-candidate authorization, derives company/test EGS/time from tenant records, and reauthorizes/current-claim-checks after filesystem reads. No HTTP/role/superuser or model changes. Manifest duplicates/unknown-secret-fields/identity/scope/pins/cert expiry/engine tamper fail closed; PostgreSQL selection/replay/rotation conflict, wrong-unit/missing/stale-during-read/cross-company pre-engine denial and engine result mismatch tested. Manifest+engine pins participate in operation digest; low-level replay compatibility tested separately. Runtime has no actual configured manifest/key. Read-only deployment ownership and explicit claim renewal on rotation remain operator responsibilities; not ACL attestation/online revocation/issuer trust or protected private signing yet.

ADR0048/T104: protected-file provider reads bounded encrypted PKCS8/password only from derived company/test-unit/certificate paths outside application/repository, outside atomic. Authorized probe signs a fixed-domain source/context/claim challenge, not caller digest/XML or invoice. Public certificate signature independently reverified; access lock + reload/current-claim SQL fence and audit before return. Actual PostgreSQL recovery/revocation/cross-company/secret-missing/bad-response/audit-rollback controls passed with fresh synthetic material, no new proof/artifact/model/HTTP/roles. Both curves and actual Linux permission/root checks passed; Windows ACL/host attestation/zeroization/HSM/issuer trust unproven. Default roots/context empty, no actual deployment key. Repeated probes audit separately, never financial posting or issuance authority.

ADR0049/T105: protected signed worker accepts saved source-candidate/reservation/current-claim IDs and actor/operation/reason only; context and unsigned source derived under authorization. Key/process/full verification outside locks; final access lock + reload/current-source/claim SQL fences atomically persist candidate/proof/audits. Intent fingerprint precedes random ECDSA bytes; authorized replay skips re-signing, concurrent outputs yield one pair, unrelated child keys refused. Actual both-kind/two-curve complete composition/schema/math/QA QR and independent xmlsec2/2 controls plus PostgreSQL actual saved-source/replay/rollback/concurrency/recovery/revocation/cross-company controls passed. No role/HTTP/model changes or actual deployment secrets; local evidence never enables provider/issuer/full-XAdES/QR approval/finalization/chain progression.

ADR0050/T106: read-only candidate readiness uses existing worker permissions/branch/current-source/live-claim scope before counts, under shared access lock. Returns bounded IDs/fingerprint/counts/states/action codes only, no XML/raw report/certificate/actor/reason/operation/config/key values. Historical evidence after recovery is never current authorization; old-claim reads denied. SDK pass never enables finalize/advance/issue/submit/production. PostgreSQL statuses/recovery/no writes or tools/candidate isolation/superuser non-bypass/role+branch withdrawal/cross-company/unknown-ID controls passed; pure malformed binding/authority errors sanitized. No HTTP/roles/models/migrations/session behavior changes; no fresh SDK/crypto/compliance evidence from storage stubs.

ADR0051/T110: GET-only invoice-linked diagnostics UI repeats provider.configure + invoice.read/confirm/branch scope, filters current test/source/profile and abandonment/reversal before counts, selects latest claim server-side under shared access fence. Page10 redacted values only (no model/report/XML/config/key payload); failed evidence returns generic409, POST405. HTTP tests prove forged claim query ignored, pagination/redaction/no write/tool side effects, missing permission/link hiding, withdrawal/unknown/cross-company denial and obsolete-source empty scope; prior invoice-history regressions and actual desktop/phone-no-JS browser controls passed. Histories identify current/before-resumption without approving issuer/provider/QR/finalization/chain. No new grants/models/migrations or actual deployment secrets.
