# R02 — نموذج الوصول وملكية البيانات

ADR0096/T237/T238/T239:15 distinct PostgreSQL cases (6new/9retained). Tenant-only typed paired transfer group/leg schema; all INSERT/UPDATE/DELETE/TRUNCATE denied natively, runtime SELECT only/no column-write grants and exact gate EXECUTE. No new HTTP/cost reader/role/session/identity or widened shared source constraints. Actual prior unvalued transfer/opening/value/JE sources preserved, restricted runtime reads old review, FK uniqueness checked only under isolated owner-corruption rollback. Retained group/leg blocks lossy downgrade before guard removal. Corruption is not posting authority. Existing actual issue/delivery/return/corrections and current-schema restoration controls passed; original protected stages unchanged. Parent full paired source/writer and public/fiscal/capacity/concurrency/full I01-I20 proof remain open.

ADR0095/T235/T236:18 distinct PostgreSQL cases (10new/8retained; one refined repeat excluded). Owner-only cost.configure+company ledger.read/ledger.post before config/key/account/history access; current ownership withdrawal/superuser/tenant and actor-bound replay denial. Tenant-only append-only company revision FK/snapshot with native owner/version/active-tree/global role/immutable/truncate/audit-completion checks, native shared AccessLock.key serialization, account/cash/cost reverse fences and positive restricted runtime SELECT/INSERT+exact trigger EXECUTE only. No configuration UPDATE/DELETE/TRUNCATE/column UPDATE grant. Existing sealed opening and source history retained; no public provisioning or auth/session/role changes. No transfer source/stock/value/JE effects or full I01-I20/cutover/provider proof; paired source/writer still pending.

ADR0094/T232: user selected paired balanced branch journals. Confidential proposed-clearing review reuses current BOTH-branch catalog/stock-transfer/cost/ledger scope before account lookup and fresh actual source/period/account validation.6 new and2 retained PostgreSQL cases passed, including foreign company/clerk/revocation denial, restricted SQL SELECT plus access-fence UPDATE, same/different asset maps, zero and stale/invalid/occupied/disabled accounts. No saved configuration, source, stock, audit or JE effects; proposal_only=true, configuration_saved=false and all readiness/posting flags false. No new role/grant/schema/HTTP. Next revisioned transfer_accounting_setup, then full typed source/native writer acceptance; no full I01-I20/cutover/fiscal claim.

ADR0093/T229/T230:21 actual PostgreSQL cases (11new/10retained). Both active branch live stock.read/stock.transfer and confidential cost.read/ledger.read before source reads; company/superuser/revocation rejection, redacted readiness, current pool/stock/tracking/source/map/period/canonical snapshot and SELECT-only cost read with AccessLock UPDATE and exact reservation-history verifier EXECUTE. No stock/value/journal/audit/position effects, new grants or migration. Unknown destination is never zero; actual explicit empty admission is required. Old unvalued transfers stay uncosted/fenced. Transfer accounting attribution is unresolved and required before writer; no public cutover or full-suite/provider/capacity claim.

ADR0079: empty admission reuses current owner cost.configure+branch cost.read/ledger.read/ledger.post/stock.read and company catalog.read before source/key lookup. Actor/company/branch/epoch/variant/reason/snapshot-bound historical recovery, unique typed source/shared pool/event. Restricted invoker guards allow only actual source-bound zero-row birth; positive updates and birth identity edits remain fenced. Accountant archive paging/reconciliation needs cost.read+ledger.read only and performs no current-stock/catalog SQL. No ERP role/session/identity/HTTP change.

ADR0078: readonly empty coverage review requires current cost.configure+branch cost.read/ledger.read/ledger.post/stock.read and explicit catalog.read, before source/current stock/catalog queries. Exact company/actor/branch/epoch/variant-bound snapshot is consistency only, no token/approval or new role/session/HTTP route. can_seed/can_operate remain false; no business writes or grant change.

ADR0077: no new ERP action/role/session/HTTP route. Opening value events are private derivatives of authorized atomic seed_epoch/reverse_opening calls; typed source/reversal/source-line links, unique source consumption and commit-time required events govern authority. Pool retirement writes are restricted completion columns guarded by exact nested source transition, not an activation flag. Current financial reader scope precedes event lookup; no current stock/catalog SQL or replay keys/actors/reasons in DTO.

ADR0076: internal opening-derived CostEpoch/CostPool seed only. Existing cost.configure+branch cost.read/ledger.read/ledger.post/stock.read before source/key lookup; same actor/company/branch/opening/reason-bound historical recovery. Read needs cost.read+ledger.read and materializes saved facts without stock/catalog SQL. No new role, session, identity or HTTP endpoint. Active flag follows original opening correction; can_operate always false.

ADR0075: operating_cost_contract is pure arithmetic with no actor/schema/session/HTTP/permission changes. Future book/adapters must authorize current tenant/branch/actions before source lookup/count/replay, require both transfer branches, and preserve accountant archived-read separation. Immutable Python results grant no source/reversal authority. Existing frozen-opening SQL is unchanged.

ADR0074: purchase UI uses the existing live supplier/purchase/catalog/stock/cost/ledger scopes before source lookup/count/replay. Owner prepares; accountant reads archived snapshots without stock/catalog choices or current-stock SQL. CSRF on every POST, explicit cancellation confirmation, actor/company/branch/source/version-bound900-second read-only preview comparison. No new role, permission, identity, schema or financial authority.

ADR0073: purchase.read/prepare are explicit branch actions, owner both/accountant read only; supplier.read additional company identity scope. Prepare/cancel adds catalog.read+branch stock.read; live value preview adds cost.read+ledger.read. Scope before draft/key/count lookup, immutable revision receipts actor/company/branch-bound and replay reauthorizes. No implied branch-role/admin/superuser rights. Archived commercial read materialized, no current stock authority; no identity/session/role CRUD or purchase HTTP adapter yet.

ADR0072: opening HTTP read requires live branch cost.read+ledger.read; historical source quantities are financial document data, current balance/position SQL additionally requires stock.read. Owner review/approve/correct requires cost.configure+ledger.post/stock.read before lookup/replay. CSRF/15-minute signed actor/company/branch/kind/source-bound POST envelopes are consistency only; core retains authority. Exact expired receipts recover only through persisted actor-bound intent. No role/identity/session change.

ADR0071: post/correct cost opening require current owner cost.configure plus branch cost.read/ledger.read/ledger.post/stock.read before lookup/recovery. Exact historical receipts remain actor-bound. Dedicated JE source, immutable sealed pool/source and owner correction; no generic JE reverse. Active opening fences all stock/reservation mutations and setup revisions in the branch; other branches unaffected. No identity/session/new role or public opening writer.

ADR0070: opening proposal review reuses owner cost.configure plus current branch cost.read/ledger.read/ledger.post/stock.read. AccessLock and live scope precede stock/setup lookups; accountant read alone is insufficient. Current actor/company/branch-bound snapshot and non-authoritative digest never grant posting/replay authority. No new identity, permission, session or public endpoint.

ADR0069: scoped cost setup HTTP workspace rechecks live owner write and accountant read under AccessLock before lookup/replay; GET chooser honors only authorized session branch. Separate CSRF-protected configure/block POST forms cannot select actor, tenancy, method or activation. Reader receives no form/account suggestions. Historical receipt does not replace latest readiness.

ADR0068: cost.configure is explicit company-owner authority; write also requires live branch cost.read/ledger.read/ledger.post/stock.read. Accountant receives cost.read only with ledger.read and current branch membership; branch roles/company_admin/superuser have no implied cost access. Scope before lookup/count/replay; immutable branch revisions and intent-bound historical recovery, no DTO reasons/actor/operation keys. Readiness always denies value/posting in this preparation slice. No identity/session or public HTTP changes.

ADR0066: supplier.read/manage are explicit company identity actions; owner both, accountant read only, no other current role gains access. Supplier master data has no branch links or balances: company read intentionally survives branch withdrawal but not role/member/ownership withdrawal. Later purchases still require their own live branch scope. Shared access fence before lookup/count/replay; immutable snapshot revisions, stable code and current-version/deferred SQL agreement. No clinical linkage or new identity/session behavior.

ADR0063: approve/correct UI repeats current invoice.read/confirm + payment.read/record/reverse scope before lookup/replay/shift choices; signed review is consistency evidence only. Actor/company/source/value/version binding with15-minute new-request expiry, optional core expected_version and same-fingerprint authorized historical recovery; no token in URLs/logs. History/detail require invoice.read/payment.read,20 documents per page, materialized safe DTOs; ledger link/query only with ledger.read. No role/schema/fiscal authorization change.

ADR0062: atomic return/correction require current invoice.read/confirm and payment.read/record/reverse in original branch before lookup/replay, with open current custody in register shared by all active source payments, cash/capacity and open period. No general ledger.post/stock.issue grant needed for bounded sales effects. Immutable explicit return sources and deferred SQL seal/fences prevent orphan/late editing and duplicate invoice/payment/delivery/manual-JE reversals. Read paths account for actual active returns, ledger details still require ledger.read. No public writer or fiscal bypass.

ADR0061: ephemeral return review requires invoice.read/payment.read/invoice.confirm/payment.reverse branch scope before source lookup/aggregation. Shared AccessLock protects saved source/delivery/correction/payment reads; only server-selected positions and positive quantities accepted. No actor/prices/rates/previous-quantity inputs from HTTP. CSRF required on read-only POST, no ERP writes or authority token. Future atomic return/refund must reauthorize/recompute and cannot trust this preview.

ADR0060: delivery workspace/detail require invoice.read + payment.read branch scope before lookup/sums/counts/pages. POST delivery adds invoice.confirm; correction adds payment.reverse and explicit confirmation. Session/path/frozen positions select actor/invoice/stock identity, no caller source IDs. Core services reauthorize even after full delivery/refund/correction; DTOs materialize under AccessLock and omit clinical/contact/buyer/audit/account payloads. Readonly accountant gets history without writer forms; GET detail never writes. No new roles/migrations/fiscal bypass.

ADR0059: deliver_sale requires live tenant/branch invoice.read + invoice.confirm and full invoice payment before a new delivery. Scope correction lookup by invoices_for first; reverse_delivery adds payment.reverse. Replay reauthorizes before returning immutable operation, with no general stock.issue grant or clinical/customer payload. Sale stock effects use private core under AccessLock, exact OrderHold identity and deferred source guards. No new public HTTP/provisioning/fiscal bypass.

ADR0057: cash/history/receipt lookup requires invoice.read + payment.read in the current tenant/branch before totals/counts. Collection POST adds payment.record; refund form/POST adds payment.reverse. Actor/source IDs are session/path-derived. Shift choices are bounded eligible custody, plus only the matching actor-owned operation historical shift on bound replay. Existing cash services reauthorize/fence all writes. Receipt context is a redacted projection; ledger links require ledger.read. CSRF on all POST, receipts GET-only, no raw role CRUD/superuser or fiscal bypass.

ADR0056 / R10-M06: collect_cash needs current invoice.read + payment.read/record in the invoice branch and actor custody of an open same-branch shift without pending handover. reverse_cash adds payment.reverse, original register and sufficient available cash in a current shift. Replay reauthorizes before prior-result lookup. No ledger.post grant is needed by the cashier; JE is a restricted effect of the authorized payment service. Financial history does not require clinical/customer access. No superuser bypass, role-template changes or public write endpoint/fiscal activation introduced.

ADR0055: completion_policy is pure advisory requirements/outcome planning, not an authorization service or trusted provider-response parser. Outcome strings and CommittedArtifact projections grant no write, submission, buyer-release or tenant access. Existing current-membership/claim/SQL guards remain unchanged; future receipt/adapter/writer access still requires explicit tenant/branch authorization.

ADR0054: genesis initialization requires provider.configure, company.manage and branch invoice.read/confirm with current membership before replay under AccessLock. Proposal selection requires current candidate/source/claim access before and after reading pinned public context outside atomic; no caller bytes/head/hash/approval and no superuser bypass. Tenant-only heads allow genesis INSERT only; final archives SELECT-only under runtime and unconditional SQL INSERT denial, with no HTTP/key read/engines or historical receipt reader added.

ADR0042 سياق envelope identifiers/schema root/profile/hash يأتي من إعداد خادم موثوق لا من wire XML أو HTTP. CLI المحلي يفحص bytes supplied فقط ولا يقرأ tenant أو keys. لا منح جديدة أو endpoint أو موافقة profile/توقيع من نجاح XSD، ويجب أن يعاد التفويض وتثبيت المطالبة عند ربط العامل لاحقًا.

ADR0041 السياسة المتوقعة تأتي من سياق خادم موثوق لا من XML/HTTP؛ التحقق يطابق المعرف والبصمة فقط ولا يجيز سياسة قانونية أو اعتماد provider. لا endpoint أو CRUD أو تخزين policy/member أو صلاحية جديدة؛ الربط بعامل مفوض ومطالبة ومخزن مفاتيح ما زال مطلوبًا. لا جلب URI أو تشغيل policy transforms من المدخل.

ADR0040 مدقق المراجع خالص بلا tenant/HTTP أو اختيار ملف نهائي، ويتطلب شهادة ومنحنى ووقت سياق متوقع لا يختارها من مصدر غير موثوق. لا تغني reference proof عن خدمة مفوضة ومطالبة حية ومخزن مفاتيح/شهادة؛ لا صلاحيات أو بوابات تفعيل جديدة. xmlsec1 يستعمل في QA فقط مع شهادة صناعية وتعطيل chain checks صريح، لا كمسار إنتاج.

ADR0039 تحقق SignedInfo مكوّن خالص/حد process محلي دون endpoint أو بيانات tenant؛ لا يمنح التوقيع سلطة ERP أو صلاحية finalization. CLI يقنن fragment supplied فقط ويرد تمثيله المعياري، ولا يجلب URI أو شهادة/مفتاحًا من DB. الربط بفاعل ومطالبة ومخزن شهادة موثوق مطلوب عند خدمة الأعمال لاحقًا.

نواة التشفير ADR0038 ليست عملية عضو/شركة أو endpoint؛ لا تقرأ DB أو ملفات مفاتيح أو بيئة. لا تمنح هوية المفتاح سلطة ERP. يجب أن يربطها عامل التوقيع المستقبلي بمصدر ومطالبة حية ومخزن مفاتيح موثوق قبل أي استعمال أعمال؛ لم تضف صلاحيات أو HTTP أو تجاوزات وصول في هذه الخطوة.

تشخيص المرشح ADR0037: SDK يعمل على bytes المحفوظة وPIH المشتقة بعد تفويض المرشح ومطالبة حية، ثم يعاد التفويض قبل حفظ المحاولة؛ نفس شروط provider.configure وinvoice.read وinvoice.confirm ووصول الفرع. لا مدخل تقرير أو PIH/نوع من العميل، ولا ثقة شهادة أو finalization من passed محلي. قراءة التاريخ تحت مطالبة حية، ولا HTTP جديد.

مرشح الملف ADR0036: إنشاء/استرجاع مرشح داخل عامل موثوق تحت provider.configure وinvoice.read وinvoice.confirm ووصول الفرع ومطالبة حية. يعاد التفويض بعد حساب hash وقبل الحفظ، وكذلك قبل replay/قراءة bytes. لا HTTP/upload/download جديد أو اعتماد من QR/Signature مستبعدين أو تجاوز superuser. لا XML في التدقيق أو أخطاء خام.

نتيجة البصمة ADR0035: تسجيل/تحميل النتيجة يستخدم تفويض مدخل التوليد ومطالبة حية؛ يعاد التفويض وفحص المصدر عند الحفظ بعد انتهاء المحرك. لا تقرير أو بصمة مستوردة من HTTP، ولا تجاوز superuser أو صلاحية جديدة. النتيجة أحادية ثابتة وليست موافقة إصدار.

مدخل التوليد ADR0034: تخصيص/تحميل XML داخلي يحتاج provider.configure وinvoice.read وinvoice.confirm ووصول الفرع الحالي؛ التفويض وفحص المصدر والمطالبة الحية قبل replay أو كشف bytes. لا منحة superuser أو HTTP أو قائمة عامة للملفات. لا تعني المطالبة التاريخية صلاحية استرجاع المدخل بعد الاستئناف.

امتداد نواة الفاتورة ADR0023: إصدار جديد يحتاج invoice.read/confirm وpayment.read/record في الفرع ورابط العميل الحي، ووردية الطلب مفتوحة بعهدة الفاعل. القيد أثر تابع مصرح من خدمة البيع، دون منحة ledger.post أو قراءة الحسابات للكاشير. إعادة النتيجة المحفوظة تعيد التفويض قبل replay. قراءة الفاتورة المالية التاريخية invoice.read ووصول الفرع، حتى لو أزيل رابط العميل لاحقًا؛ لا تحتوي اسم/اتصال/وصفة/صورة العميل. تفاصيل JE تظل ledger.read. نواة العكس invoice.read وledger.read/post وpayment.reverse للفرع؛ لا reverse_journal عام لقيد فاتورة. بوابتا الإصدار والتصحيح مغلقتان ومستقلتان؛ لا API كتابة أو تجاوز بالواجهة أو superuser، ولا تغيير لقوالب الأدوار.

امتداد R10-M05 وفق ADR0022: المراجعة المالية إسقاط محدود للطلبات المؤكدة بـinvoice.read ووصول فرع ورابط عميل حي؛ لا تحتاج catalog.read أو customer.read أو prescription.read، لأنها لا تقرأ لقطة العميل/الوصفة أو الصورة ولا تعرضها. تفاصيل الحسابات تحتاج ledger.read في الفرع؛ لا تكشف للكاشير. قراءة الطلب الكامل تبقى وفق ADR0021 دون تخفيف. إعداد حسابات الترحيل يقرأ ledger.read وinvoice.read في الفرع، وكتابته تضيف company.manage وledger.post؛ كل replay يعاد تفويضه. لا تغيير لقوالب الأدوار أو تجاوز superuser.

امتداد R10-M04 وفق ADR0021: الطلب يقرأ catalog.read وinvoice.read وcustomer.read للفرع ورابط العميل الحالي؛ أي تاريخ لوصفة يوجب prescription.read أيضًا. الحفظ invoice.create والتأكيد والإلغاء invoice.confirm. بدء/تأكيد يحتاج وردية مفتوحة بعهدة الفاعل وصلاحيات payment.read/record؛ الإلغاء لا يحتاج وردية مفتوحة. حجز المبيعات أثر مقيد بطلب مصرح لا منحة stock.reserve للكاشير، ومنع خدمات المخزون العامة من تغيير الحجوزات المرتبطة. لا تغيير قوالب أو تجاوز superuser؛ إعادة تفويض حتى replay. غياب رابط العميل يستلزم استعادته بإجراء المشاركة المصرح قبل العمل على مستنداته.

امتداد R10-M03 وفق ADR0020: قراءة التصنيفات الشركة بـcatalog.read وledger.read، وإلحاق إصدار بـledger.post أيضًا. المعاينة تقرأ catalog.read وinvoice.read داخل الفروع الحية، وتنشأ بـinvoice.create معها؛ العميل الاختياري يحتاج customer.read ورابط الفرع الحالي. يطبق النطاق قبل العد والصفحات وlookup، ويعاد التفويض عند replay؛ لا تجاوز superuser أو تغيير قوالب الأدوار. التصنيفات والمعاينات ثابتة تحت runtime، ولا هوية فاعل أو شركة من POST.

التاريخ: 2026-11-09. مرجع التنفيذ: ADR 0003. هذه أسماء منطقية قبل النماذج؛ الترحيل الفعلي R03/R04.

تحديث التنفيذ R04: النماذج والخدمات موجودة الآن داخل access وidentity وdirectory. اعتمد ADR 0005 قوالب أدوار ثابتة بدل RolePermission قابل للتحرير؛ تعريفات الصلاحيات في policy.py والتعيينات فقط مخزنة في DB. شاشات الإدارة والتصميم وقناة تسليم الدعوات R05؛ التفاصيل في R04_CHECKLIST.md.

## النماذج والقيود
| النموذج | الموضع | القواعد |
|---|---|---|
| Company | public | UUID، schema_name ثابت فريد، state (initializing/ready/failed/suspended)، لا حذف تلقائي للمخطط |
| CompanyDomain | public | host كامل فريد بعد normalization، الشركة، domain معتمد فقط؛ لا host يقدمه العميل لتبديل schema |
| User | tenant | UUID، اسم دخول فريد داخل الشركة، hash كلمة مرور، is_active؛ لا company memberships ولا FK إلى HR؛ انتماؤه لمخططه ثابت |
| Branch | tenant | UUID ورمز فريد وحالة active ونوع متجر/مستودع؛ لا خلط بين مفتاح الفرع ورمز عرضه |
| Role | tenant | كود فريد واسم، permission codes من سجل صريح؛ role لا يمنح صلاحية بذاته دون assignment |
| RolePermission | tenant | unique(role, permission_code)، رفض أكواد غير مسجلة ومنح company-only داخل دور فرعي |
| RoleAssignment | tenant | user + role + scope(company أو branch)، branch مطلوب فقط للنطاق الفرعي؛ FK محلية وقيد فريد لكل تعيين |
| BranchAccess | tenant | وصول user لفرع active، فريد(user, branch)، يلغى دون حذف تاريخ المستندات؛ صلاحيات الفرع تحتاجه حتى مع تعيين دور فرعي |
| AuditEvent | tenant | actor UUID، فعل/مورد/فرع وrequest ID ووقت، metadata منقحة؛ لا حذف من واجهة الأعمال أو تخزين كلمات مرور وبيانات مرضى كاملة |
| ProviderConnection | tenant | فرع + provider + environment + provider_id + secret_ref، فريد وفق نوع الموصل؛ عرض إعداد الربط لا يعرض السر الخام |

CompanyContext ليس model يرسله المتصفح، بل قيمة تبنيها طبقة طلب/مهمة موثوقة. كل معرف resource يقرأ بعد حل المخطط. اختبارات السياسة تحمل company UUID صريحًا لكشف أخطاء تمرير سياق غير متطابق؛ هذا لا يعني إضافة company_id تلقائيًا إلى كل جدول tenant.

## المستندات وبيانات المرجع
- الفاتورة والطلب والوصفة والحركة والمطالبة لها فرع مالك لا يتغير بعد الترحيل، وFK إلى العميل/المنتج داخل الشركة. إنشاء المستند يستخلص الفرع المسموح على الخادم، ولا يثق بـcreated_by أو state أو provider_id من النموذج.
- العميل سجل شركة مع روابط CustomerBranchAccess واضحة؛ موظف فرع لا يرى ملفًا طبيًا لفرع آخر تلقائيًا. قراءة العميل/الوصفة تحتاج رابطًا لفرع مسموح، والتعديل أو مشاركة الملف يحتاج سياسة صريحة؛ تعدد الروابط لا يكشف تاريخ كل الفروع. تفاصيل التنفيذ R06، واختبار منع التسريب إلزامي.
- المنتجات وكود الخدمة وقوائم المرجع داخل الشركة. القراءة المشتركة تمنح صراحة على مستوى الشركة للأدوار المحتاجة، ولا تعني صلاحية إدارة السعر أو المخزون أو تكلفة الشراء.
- التقارير والقوائم تصفى على الفروع المسموحة لكل فعل؛ الحصول على قائمة IDs مرئية ليس إذن تعديلها. التصدير يستخدم نفس نطاق القراءة وصلاحية export منفصلة.
- نقل المخزون له مصدر ووجهة؛ نطاق التفويض يحتوي كليهما ويحتاج صلاحية النقل والوصول للفرعين.

## الأدوار الأولية
تفاصيل الصلاحيات القابلة للتنفيذ في rebuild/access/policy.py. هذه قوالب بذور R04، وليست جميع احتياجات ERP النهائية.

| الدور | نطاق التعيين | الغرض والحدود |
|---|---|---|
| owner | شركة فقط | جميع الأفعال المسجلة داخل شركته؛ لا صلاحيات شركة أخرى. نقل الملكية عملية منفصلة مع إعادة تحقق وهوية بديل نشط ومنع فقد آخر مالك |
| company_admin | شركة فقط | إدارة الشركة والأعضاء والأدوار والفروع؛ لا ترحيل مالي أو إعداد وصيل أو نقل ملكية تلقائيًا |
| accountant | شركة فقط | قراءة فواتير ودفعات وترحيل دفتر وتقارير؛ لا إدارة هويات أو أسرار التكامل |
| branch_manager | فرع فقط | عمليات البيع والدفع والمخزون لفرعه؛ لا إدارة أدوار أو إعداد التكامل |
| cashier | فرع فقط | إنشاء بيع واعتماده وتسجيل دفعة؛ لا عكس دفعات أو تصدير طبي أو إدارة مخزون |
| optometrist | فرع فقط | قراءة ملف مصرح وكتابة وصفة؛ لا تسجيل دفع أو تعديل أسعار |
| inventory_clerk | فرع فقط | قراءة وحجز ونقل مخزون؛ النقل يحتاج تعيينًا ووصولًا في الفرعين |
| insurance_officer | فرع فقط | بيانات العميل والوصفة اللازمة، تجهيز/إرسال طلب التأمين عند توفر الخدمة؛ لا إعداد أسرار وصيل أو دفتر الأستاذ |
| integration_admin | شركة فقط | إعداد ربط المزود، دون قراءة الوصفات أو إرسال المطالبات تلقائيًا |
| catalog_reader | شركة فقط | قراءة دليل المنتجات المشترك دون تعديل الأسعار أو معرفة الأرصدة والتكاليف |

الأفعال company-only (مثل members.manage وprovider.configure وcatalog.read) لا تُمنح من تعيين دور فرعي. لذلك قوالب الأدوار الفرعية لا تحتوي catalog.read؛ يمكن إسناد دور catalog_reader بنطاق الشركة صراحة لمستخدمي الفروع عند الحاجة. هذا فصل بين القراءة المشتركة وإدارة بيانات الفرع.

## سياسة التقييم
الافتراضي رفض. يشترط مستخدمًا موثقًا ونشطًا وشركة جاهزة، وتطابق الشركة في السياق والمستخدم والمورد. الأفعال المجهولة تُرفض حتى للمالك. تعيينات دور لشركة أو مستخدم آخر أو دور مجهول/ملغى لا أثر لها.

للفعل الفرعي يجب أن تكون فروع المورد غير فارغة ومعروفة ونشطة. يلزم BranchAccess لكل فرع مطلوب؛ المالك والأدوار الشركة لا تتجاوز شرط نشاط الفرع أو الوصول الصريح له. في R04 يمنح provisioning المالك وصولًا لكل فرع حالي، وخدمة إنشاء فرع تمنح وصوله للمالكين داخل المعاملة. لا يكفي تغيير selected_branch في الواجهة.

تحسب تغطية الصلاحية لكل الفروع المطلوبة من التعيينات النشطة؛ يلزم تغطيتها كلها. company assignment ذو صلاحية فرعية يغطي الفروع التي للمستخدم BranchAccess إليها، ولا يخلق وصولًا للفرع بنفسه.

هذه السياسة تحسم الوصول فقط؛ لا تفحص صحة مبالغ الفاتورة أو حالة الموافقة أو CSRF أو إعادة المصادقة. الخدمات تفحص قواعد العمل وتمنع التكرار وتدقق الأثر بعد السماح.

## إدارة الامتيازات والملكية
لا واجهة CRUD خام لـRoleAssignment. فحص members.manage/roles.manage لا يكفي وحده لمنح كل الأدوار: خدمة المنح ترفض منح أي فعل لا يملكه المنفذ في النطاق نفسه، وتمنع منح owner إلا بخدمة نقل ملكية، ومنح نطاق شركة من تعيين فرعي. تعديل Role يطبق نفس فحص الأثر على كل المستخدمين المتأثرين. لا يسمح company_admin بتحويل نفسه إلى owner أو accountant بمجرد تحرير role.

نقل الملكية وإلغاء آخر مالك يحتاج قفلًا ومعاملة وفحص بديل نشط وإعادة مصادقة وتدقيق. حذف مستخدم أو فرع مرتبط بمستند تاريخي يتحول إلى تعطيل، لا cascade لدفتر الأستاذ أو التأمين. حسابات الخدمة للتكامل محلية ومحددة العمليات وغير صالحة للدخول التفاعلي.

## أثر القرار على الكود القديم
لا تنقل User.client وBranchUsers المرتبط بـEmployee ولا تجاوز is_superuser ولا فصلًا يعتمد فقط على IsAuthenticated. تُحتفظ ملفات المرجع حتى R04، ثم تحذف بعد نجاح اختبارات بدائلها. لا تغيير أو حذف لقاعدة قديمة أو migrations في R02.

## امتداد R08-M01
أضيف stock.receive للمالك ومدير الفرع وموظف المخزون، وstock.reverse للمالك فقط، مع BranchAccess ونشاط الفرع وإعادة الفحص في الخدمة. لا تعديل حر لقوالب الأدوار أو منح تلقائي لـcatalog.read؛ يلزم catalog_reader للدليل/المصفوفة. إنشاء متغيرات ناقصة داخل المصفوفة يتطلب catalog.manage مستقلًا. الأدلة والحدود في ADR 0009؛ الحجز/الصرف والتحويل/الجرد لاحقًا في بقية R08.

## امتداد R08-M02
stock.issue للمالك ومدير الفرع وموظف المخزون فقط، مع stock.read وcatalog.read وBranchAccess. stock.reserve للحجز والتحرير والإلغاء، وstock.reverse لعكس الصرف للمالك فقط. لا تجاوز للمستخدم superuser أو لدور الكاشير أو لقارئ الكتالوج. التفويض يعاد حتى عند إعادة مفتاح طلب ناجح، وتظل هويات الحجوزات وأحداثها محمية على PostgreSQL وفق ADR 0010.

## امتداد R08-M03
stock.transfer وstock.read مطلوبان للمصدر والوجهة معًا، مع catalog.read، ولا يظهر مستند النقل إلا بقراءة الطرفين. stock.count للمالك ومدير الفرع فقط لاعتماد جرد الرصيد؛ موظف المخزون لا يعتمد التسوية. stock.reverse للمالك على جميع أطراف الأصل. اللقطة المستخدمة لأعلام الأزرار لا تمنح اعتمادًا؛ الخدمات تعيد التفويض داخل القفل حتى replay. التفاصيل ADR 0011.

## امتداد R08-M04
الأذونات الحالية تنطبق على الأصناف المتتبعة دون أدوار جديدة. اختيار position لا يمنح وصولًا؛ يعاد التحقق من الشركة والفرع والصنف والفعل داخل الخدمة. سجل الحركات يرشح بفرع الحركة التاريخي، حتى بعد انتقال موضع الجهاز إلى فرع آخر. لا تمنح صلاحية قراءة الجهاز الحالية قراءة جميع فروع تاريخه. التفاصيل ADR 0013.

## امتداد R09-M01
قراءة وحفظ الملف الضريبي تحتاج company.manage الحية؛ لا امتياز جديد لقالب accountant أو integration_admin أو superuser. الملف بيانات قانونية على مستوى الشركة لا أرصدة فرع؛ لا يقبل company/schema من المتصفح. النسخ ثابتة وإذنها يعاد قبل replay. إعداد شهادات وبيئات مزود حقيقي يبقى provider.configure في R13 ولا تمنحه شاشة الملف. لا صلاحية إرسال أو إصدار تنشأ من اكتمال البيانات.

## امتداد R09-M02
دليل الحسابات والفترات إعدادات شركة تقرأ بـledger.read وتكتب بـledger.read وledger.post معًا؛ القوالب القائمة للمالك والمحاسب كما هي. company.manage لا يمنح ذلك لمسؤول الشركة؛ لا منح تلقائي لدور فرعي أو superuser. لا قيود أو أرصدة فرع من هذه الصلاحية العامة في M02. الخدمات تعيد التفويض قبل replay، والأب ومعرف الفترة يحلان داخل المخطط الحالي فقط.

## امتداد R09-M03
مسودات القيود والقيود المرحّلة موارد فرعية: ledger.read/read+post مع BranchAccess صريح ونشاط الفرع. تختار القائمة فروع ledger.read قبل البحث والحد والعد وlookup، وتعيد الخدمات التفويض داخل AccessLock حتى replay. دور المحاسب وحده لا ينشئ وصول فروع؛ يمنح عبر access.services. إعدادات الحسابات والفترات شركة عامة كما في M02، ولا تكشف تفاصيل قيود فروع أخرى. إلغاء الفترة يفحص الارتباط على مستوى الشركة دون كشف بيانات الأسطر.

## امتداد R09-M04
تقارير القراءة تحتاج ledger.read حيًا وتجمع فقط visible_branches الصريحة النشطة. تحديد فرع غير مصرح يرفض ولا يعود لكل الفروع؛ بلا فروع أرقام صفرية. إعداد الحساب المشترك لا يمنح أرقامه. المجاميع تسبق البحث والصفحات داخل النطاق المصرح، وروابط المصدر تخضع لتفويض M03. لا أدوار جديدة أو تجاوز superuser.

## امتداد R10-M01
إدارة تعريف صندوق البيع تحتاج company.manage وledger.read وledger.post مع payment.read ووصول الفرع الصريح والنشط. القوالب ثابتة؛ يسمح جمع company_admin وaccountant مع وصول الفرع، ولا يكفي أي منهما منفردًا أو superuser. registers_for يرشح قبل البحث والعد والصفحات؛ الكاشير لا يغير إعداد الحساب، واستخدامه للوردية يبنى في M02. لا هوية شركة أو فاعل من POST.

## امتداد R10-M02
قراءة الوردية بـpayment.read ووصول الفرع الحي؛ الفتح والعمل بـpayment.record وpayment.read. يفتح المستخدم لنفسه، ويطلب التسليم الحائز ويقبله/يرفضه المستلم نفسه بعد إعادة التفويض. اعتماد الفارق أو جرد الاستعادة أو إلغاء تسليم غير مملوك يحتاج payment.reverse مع القراءة/التسجيل للفرع؛ لا تجاوز superuser أو تغيير قوالب. شاشة التشغيل لا تكشف حساب الربط أو JSON اللقطة. لا يغير التسليم دورًا أو وصول فرع، وتظل العهدة الأصلية قابلة للتدقيق.
# إضافة R10-M05 — تعريف المستند المالي

ADR0032: حجز/استئناف عمل التوليد يحتاج provider.configure وinvoice.read/confirm للفرع، والقراءة provider.configure وinvoice.read. replay يعيد التفويض. UUID المطالبة ليس صلاحية ERP أو إذن نشر؛ check_generation_claim فحص تمهيدي، وحارس كتابة artifact المستقبلي يجب أن يستعمل DB fence داخل معاملة الكتابة نفسها. المسار test فقط، لا إصدار إنتاج أو دور جديد أو HTTP/SDK تحت القفل.

ADR0031: سجل التحضير الإلكتروني يقرأ provider.configure وinvoice.read في الفرع؛ الإنشاء يضيف invoice.create والإلغاء قبل التوليد يضيف invoice.confirm. لا ledger أو ملف طبي مطلوبان لهذا الإسقاط المالي؛ لا تمنح EGS identity صلاحية actor. ربط المصدر والوحدة داخل الشركة والفرع والملف الحالي، وإعادة التفويض قبل replay. لا HTTP أو استيراد رفض مزود أو اعتماد ضريبي. إلغاء التحضير ليس إلغاء الفاتورة أو الحجز أو عكس القيد.

ADR0030: سجل إعداد EGS يقرأ provider.configure على الشركة ووصول invoice.read للفرع، والإنشاء يضيف company.manage. تشتق الشركة وVAT والـserial من السياق والملف والخدمة، لا من POST أو متغير هوية مقدم. إعادة التفويض قبل replay، ولا bypass بـsuperuser. سجل الإعداد لا يمنح صلاحية إصدار/شهادة أو actor authorization من مجرد تطابق UUID. لا تغيير لقوالب الأدوار ولا HTTP جديد.

تشغيل Docker المحلي ADR0029 يحافظ على دور runtime للويب، دون DB_PASSWORD/DB_USER الخاصين بالمالك أو provisioning عبر HTTP. خدمة admin بلا منفذ لتشغيل أوامر deployment صراحة فقط، ولا تمنح حساب ERP صلاحية من صلاحية نظام الحاوية. إنشاء شركة تفاعلي يمر بالخدمة القائمة ونموذج الحساب الواحد؛ لا حساب/كلمة مرور seed. لا تغيير للأدوار أو مصادقة الشركات.

ADR0028 يضيف عقد قيم للهوية وخطة التوليد فقط. تطابق company_id/branch_id فيه اتساق بيانات، لا تفويض مستخدم أو حل مخطط. لا endpoint أو دور/منحة أو تغيير في الجلسات. سجل الوحدات وخدماته المستقبلية تحتاج تفويض الشركة/الفرع الحي واختبارات PostgreSQL قبل أي تشغيل؛ لا تستخدم العقد الخالص بدل access.services.

ADR0027: تاريخ محاولات الفحص داخل صفحة الفاتورة يقرأ invoice.read ووصول الفرع قبل العدد والصفحات. لا يحتاج ledger.read ولا يمنح ملفًا طبيًا. إسقاط محدود للحالة/الوقت/النسخة/المعرف/البصمة/الحجم/رموز الملاحظات، دون report خام أو مفاتيح أو سبب. GET فقط؛ لا تشغيل SDK أو اعتماد/إرسال عبر HTTP.

ADR0026: قراءة محاولات الفحص تحتاج invoice.read ووصول الفرع؛ الحفظ يضيف invoice.create ويعيد التفويض قبل replay وبعد انتهاء SDK وقبل التثبيت. لا تغيير للقوالب أو تجاوز superuser. التقرير المحفوظ تشخيص فقط، لا تفويض إصدار ولا استيراد تقرير أو XML من HTTP. تبقى قراءة المحاولة ضمن الفاتورة المالية التاريخية دون بيانات الملف الطبي.

ADR0025: خدمة تقرير فحص المرشح تعيد invoice.read ووصول الفرع في كل استدعاء قبل SDK؛ لا تعتمد صلاحية من تقرير سابق. لا HTTP أو ملف XML مستورد، ولا تقرير مستورد يمنح إصدارًا. إخراج الفحص ثابت ومنقح؛ البصمة تربطه بمحتوى واحد فقط، ولا تغني عن التفويض أو بوابات التفعيل.

إعداد InvoiceDocumentRevision يحتاج invoice.create وinvoice.read ونطاق الشركة والفرع ورابط العميل الحالي؛ تعاد الصلاحيات قبل إعادة الطلب المحفوظ. النوع صريح: أفراد أو منشأة سعودية مسجلة. بيانات المنشأة المالية لا تؤخذ من معرف العميل أو اسمه السريري. القراءة التاريخية للفاتورة عبر invoice.read تعرض بيانات المشتري التجاري الثابتة دون منح صلاحية ملف طبي. لا تتغير قوالب الأدوار.

مرشح XML داخلي مفوض من الفاتورة الثابتة، دون endpoint تنزيل أو كتابة أو حقول EGS في HTTP. لا ينشئ قيدًا أو مخزونًا. SDK أداة تحقق تطويرية منفصلة، ترفض التنفيذ داخل معاملة قاعدة البيانات؛ لا تفتح نتائجها بوابة الإصدار تلقائيًا. انظر ADR0024 وzatca/SDK_COMPATIBILITY.md.

ADR0043/T095: strict QR transport matches explicitly trusted expected byte fields against one root payload and exact source hash. No HTTP/roles/tenant DB access, no authorization or tenancy proof from pure tests. Tests cover malformed/truncated/duplicate/wrapped/missing/context-substituted payloads and false approval gates. Independent financial/signature/certificate derivation and protected live-claim integration remain unfinished; no finalization or chain advance.

ADR0044/T096: internal QR association rebuilds checked unsigned financial source and freshly verifies exact-byte signature/references before deriving tags. No imported proof or candidate-derived financial expectation. Trusted snapshot/context/certificate selection remains a future authorized live-claim service boundary; no HTTP/DB/roles or tenancy evidence added. Simplified and standard controls, two curves, altered source/financial content/QR/certificate/context/profile/encoding rejection passed. QR/provider/issuer-trust/finalization gates remain false.

ADR0045/T098: fresh exact-byte proof orchestration only, outside atomic; schema/policy/QR hashes, reference proofs and explicit profiles must agree. No HTTP/roles/DB/claim authorization added; pure controls are not tenancy proof. Actual complete signed invoice/whole-schema plus wrong policy/original schema/excluded QR failures and separate stitching/blocked/buffer/atomic boundary tests passed. Persistent evidence requires authorization and live-claim fencing after engine work. local_checks_passed never grants issuance/trust/provider approval.

ADR0046/T100: FiscalArtifactProof uses saved-candidate authorization (provider.configure + invoice.read/confirm and branch), current-claim/source checks before replay and after outside-transaction engines. Saved unsigned source must equal reconstructed immutable invoice/preparation context. SQL claim fence and append-only/report/source/false-gate guards plus runtime SELECT/INSERT-only permissions tested on PostgreSQL. Tests cover replay/concurrency/audit rollback, recovery/revoked role/cross-company denial, source-profile change, migrations/public absence/runtime denial, and actual signed exact-byte saved candidate. Failed/blocked throws without a success row; no new HTTP/roles/session behavior, candidate remains unverified. Deployment-selected expected certificates/profiles and protected signing context remain unfinished; no provider/issuer trust from local evidence.

ADR0047/T102: configured evidence worker selects a pinned deployment public context only after saved-candidate authorization, derives company/test EGS/time from tenant records, and reauthorizes/current-claim-checks after filesystem reads. No HTTP/role/superuser or model changes. Manifest duplicates/unknown-secret-fields/identity/scope/pins/cert expiry/engine tamper fail closed; PostgreSQL selection/replay/rotation conflict, wrong-unit/missing/stale-during-read/cross-company pre-engine denial and engine result mismatch tested. Manifest+engine pins participate in operation digest; low-level replay compatibility tested separately. Runtime has no actual configured manifest/key. Read-only deployment ownership and explicit claim renewal on rotation remain operator responsibilities; not ACL attestation/online revocation/issuer trust or protected private signing yet.

ADR0048/T104: protected-file provider reads bounded encrypted PKCS8/password only from derived company/test-unit/certificate paths outside application/repository, outside atomic. Authorized probe signs a fixed-domain source/context/claim challenge, not caller digest/XML or invoice. Public certificate signature independently reverified; access lock + reload/current-claim SQL fence and audit before return. Actual PostgreSQL recovery/revocation/cross-company/secret-missing/bad-response/audit-rollback controls passed with fresh synthetic material, no new proof/artifact/model/HTTP/roles. Both curves and actual Linux permission/root checks passed; Windows ACL/host attestation/zeroization/HSM/issuer trust unproven. Default roots/context empty, no actual deployment key. Repeated probes audit separately, never financial posting or issuance authority.

ADR0049/T105: protected signed worker accepts saved source-candidate/reservation/current-claim IDs and actor/operation/reason only; context and unsigned source derived under authorization. Key/process/full verification outside locks; final access lock + reload/current-source/claim SQL fences atomically persist candidate/proof/audits. Intent fingerprint precedes random ECDSA bytes; authorized replay skips re-signing, concurrent outputs yield one pair, unrelated child keys refused. Actual both-kind/two-curve complete composition/schema/math/QA QR and independent xmlsec2/2 controls plus PostgreSQL actual saved-source/replay/rollback/concurrency/recovery/revocation/cross-company controls passed. No role/HTTP/model changes or actual deployment secrets; local evidence never enables provider/issuer/full-XAdES/QR approval/finalization/chain progression.

ADR0050/T106: read-only candidate readiness uses existing worker permissions/branch/current-source/live-claim scope before counts, under shared access lock. Returns bounded IDs/fingerprint/counts/states/action codes only, no XML/raw report/certificate/actor/reason/operation/config/key values. Historical evidence after recovery is never current authorization; old-claim reads denied. SDK pass never enables finalize/advance/issue/submit/production. PostgreSQL statuses/recovery/no writes or tools/candidate isolation/superuser non-bypass/role+branch withdrawal/cross-company/unknown-ID controls passed; pure malformed binding/authority errors sanitized. No HTTP/roles/models/migrations/session behavior changes; no fresh SDK/crypto/compliance evidence from storage stubs.

ADR0051/T110: GET-only invoice-linked diagnostics UI repeats provider.configure + invoice.read/confirm/branch scope, filters current test/source/profile and abandonment/reversal before counts, selects latest claim server-side under shared access fence. Page10 redacted values only (no model/report/XML/config/key payload); failed evidence returns generic409, POST405. HTTP tests prove forged claim query ignored, pagination/redaction/no write/tool side effects, missing permission/link hiding, withdrawal/unknown/cross-company denial and obsolete-source empty scope; prior invoice-history regressions and actual desktop/phone-no-JS browser controls passed. Histories identify current/before-resumption without approving issuer/provider/QR/finalization/chain. No new grants/models/migrations or actual deployment secrets.


## 2026-11-17 — ADR0080

ADR0080: financial delivery-cost review requires current company catalog.read plus branch cost.read/ledger.read/invoice.read/invoice.confirm/stock.read/stock.issue/ledger.post before invoice lookup. No superuser shortcut or role/grant change. Future automatic delivery COGS must retain normal cashier business authorization with private planning and redacted responses; never grant financial/manual-stock privileges merely to deliver.


## 2026-11-17 — ADR0081

Business delivery costing (ADR0081): the private fenced service derives invoice/branch/current epoch after filtering both live invoice.read and invoice.confirm. It does not require catalog/cost/ledger/manual-stock grants for a cashier. Exact cost data stays inside the owning server service; delivery_cost_readiness returns only IDs, positions/quantities and false authority/effect flags, with generic validation failures. Financial review and epoch_detail retain their existing financial scopes. No role templates, grants, HTTP or sessions change.


## 2026-11-17 — ADR0082

ADR0082: no new ERP permission/role/HTTP/session authority. Delivery-linked value history remains SQL-denied for every caller; new CostDeliveryAllocation runtime privileges are SELECT only, with INSERT/UPDATE/DELETE revoked and no TRUNCATE/DDL. Existing opening/empty value source services retain authorization and invoker guards. Typed fields refer to actual SaleDelivery/Line, never a client source string or saved-plan authorization. Private business costing remains actor/tenant/branch-authorized and confidential under ADR0081.


## 2026-11-17 — ADR0083

ADR0083: private costed delivery requires current invoice.read/confirm in the invoice branch; correction additionally payment.reverse. No general stock.issue/cost.read/ledger.post grant for cashier and no new ERP role/session/HTTP writer. Actor/intent-bound replay reauthorizes first; old unvalued receipts cannot become costed. Native invoker guards bind planned reservation/state/event/movement/balance/position/value allocations/COGS to actual delivery. Runtime gains guarded immutable-allocation INSERT and pool completion balance_version only; no sales-history UPDATE. Existing native protected sales completion seals before cost completion. Generic JE reversal is denied by service/HTTP/SQL and hidden in UI. Cost history retains cost.read+ledger.read and uses saved sources, with no current stock/catalog access.


## 2026-11-17 — ADR0084

No new ERP permission/role template/session/HTTP writer. Current-book admission/retirement retain existing current cost.configure and branch/source authority; actor/intent replay authorizes before lookup. Three new tenant SECURITY INVOKER helpers receive runtime EXECUTE, PUBLIC EXECUTE revoked; no new table DML/DDL or SECURITY DEFINER grant. Actual sealed opening correction and immutable original initial source, never a later issue or client bypass flag, authorize retirement transitions. Native delivery version checks reserve each saved outstanding inverse and pool retirement headroom. Archived readers keep saved-source reads without new current-stock/catalog access or helper privilege. Public valued stock paths remain fenced.


## 2026-11-18 — ADR0085

No new ERP permission, role template, HTTP writer or superuser bypass. Private reserve/release require current catalog.read/stock.read/stock.reserve in the branch, before cost lookup/replay; release resolves an authorized branch reservation and denies OrderHold ownership. Clerks gain no cost.read/ledger privilege and receive actual ReservationEvent only, not its internal value snapshot. Actual deferred typed FK/source checks constrain reservation/event/balance/position/value-line effects; permanent native guards protect the actual event and deny late StockMovement even after epoch retirement. Six new SECURITY INVOKER helpers receive runtime EXECUTE, PUBLIC revoked; existing table/column DML restrictions unchanged and new source/snapshot columns cannot UPDATE. Archived cost.read/ledger.read uses saved sources without current stock/catalog reads. No setting/session flag releases a valued public route.


## 2026-11-18 — ADR0086 / T203 / T204

reservation_workflow_coverage accepted ONLY as a private integration:65 distinct PostgreSQL cases (19new/46retained), T20364 plus T2041; T2023 overlaps, T201 failed test-fixture attempt retained. Actual standalone remaining/zero-held cancellation and cashier-owned confirmation/cancellation bind real OrderEvent/OrderHold/revision/quotes and ReservationEvent with zero quantity/value delta/no movement/JE/counter. Multi-line same-pool chains, selected tracked position with later inactive variant, current revision, source-once replay, tenant/branch/customer authority, stale pricing/shift/version/stock failures and old unvalued order/stock compatibility verified. Native two-sided completion rejects missing/forged child/owner/parent, mismatched actual actor and invoiced-order cancellation even when the service predicate is bypassed. Failure after actual owner/source seal rolls back all parent/quote/child effects; independent contention completes once. Limited SQL runtime succeeds without broad stock/cost/ledger grants for cashier; permanent native guards retain actual owner event/hold/revision/both quotes after retirement. Readonly saved-history/reconciliation succeeds with SQL denied current stock/catalog. Safe migrations preserve sources; lossy downgrade refuses before any protection removal. No full-suite/CI/browser/provider/production-scale acceptance.

Parent operating_value_events/book/M05/R11 stay in_progress. Next sale_return_cost_review is the existing ADR0075 return-adapter requirement: readonly actual delivery/earlier-return eligibility and exact remaining saved allocation costs, partial/cumulative residuals and tracked identity under live scoped authority. No sale-price/current-average substitution, invented old-unvalued costs, cashier cost disclosure or new stock/refund/JE write. Actual valued return source and all other adapters, combined purchase/UI, capacity/composed cutover remain required; public valued and official gates stay closed.


## 2026-11-18 — ADR0087 / T206

sale_return_cost_review accepted as READONLY only:29 relevant cases (19 PostgreSQL:11new/8retained;10 retained pure arithmetic) passed; T205 failed fixture attempt retained. Actual sealed original delivery/value event/per-line allocation/issue/movement and native saved COGS journal proof drive partial/full/known-zero/service cost and exact remaining residuals, not sale prices/current averages. Actual later delivery correction changes pool average without changing original return cost; tracked identity survives catalog deactivation without catalog/current-stock reads. Actor/selection/source-cost tampering, source correction, invalid selections, live role/branch/tenant and superuser boundaries tested before confidential queries. Accountant succeeds under readonly SQL except AccessLock, with current balances/positions/reservations/catalog SELECT and business UPDATE denied; removing native proof EXECUTE rejects review. Business readiness has no cost/snapshot/hash/allocation/customer/clinical fields or write authority.

Actual service returns consume quantity, exhaust the source, and correction/sequence invalidate stale review. Actual old unvalued stock return/delivery remains uncosted and rejected. Active stock returns lacking typed saved restored-cost lineage fail closed: prefix conservation is arithmetic only, not acceptance of persisted cumulative valued stock returns. Next sale_return_cost_source must implement that lineage/consumption/correction and existing approve+resalable stock+cash refund/revenue-VAT+inventory-COGS atomic completion, SQL/runtime/rollback/concurrency/history/reconciliation. Parent events/book/M05/R11 remain open; public valued, production capacity/full cutover and fiscal/provider/hosted gates unchanged. No schema/grant/public route or runtime operational source/seed change; runtime code/health checks only. Not full-suite/official/browser/authenticated real-data acceptance.


## 2026-11-18 — ADR0088 / T207

return_cost_storage ONLY accepted:25 PostgreSQL cases (6new/19retained). Actual old local return/refund/stock and opening survive safe migration reverse/reapply; typed operating delivery/reservation/allocation/current-version retirement protection is conservatively retained on downgrade. Typed return event/line/snapshot and return-line/original delivery allocation/value-line/correction storage has exact source XORs/protected FKs/unique return line+correction/bounds. Native invoker gate rejects new return sources, metadata relabels and all allocation DML, including an accidental SQL-role INSERT grant. Runtime allocation SELECT-only and new source columns immutable; existing limited-runtime delivery correction still succeeds. Three owner-only corruption probes prove loss refusal BEFORE gate/column removal and restore all data/guards; they prove no valid valued return writer. All changed migration restores and retained readonly source-cost/real service-return history/original stock-return/cash/valued-delivery/order/fiscal-denial controls pass. No actual cumulative valued-stock-return, full-suite/provider/production-size acceptance.

sale_return_cost_source/events/book/M05/R11 stay in_progress. Next return_cost_atomic_writer must integrate actual saved cumulative allocation/correction/consumption, original approve+resalable stock+cash refund/revenue-VAT with distinct inventory/COGS, full native source/physical/pool/journal/lifecycle/capacity completion, current ACL/replay and runtime/concurrency/rollback/archive/reconciliation. No cashier broad stock/cost/ledger grants, old-source cost invention or settings bypass; ADR0087 review remains fail-closed for unproved earlier stock returns. Storage acceptance cannot enable posting or close parent/cutover/official gates.


## 2026-11-18 — ADR0089 / T213

sale_return_cost_source + return_cost_atomic_writer accepted PRIVATE only:76 PostgreSQL cases (26new/50retained); T2102 overlaps, T208/T209/T211/T212 failures retained. Actual paid-cash return, resalable physical restoration, existing sales/VAT/refund JE and distinct inventory-asset/COGS source/JE/correction complete atomically. Per-original-delivery-line cumulative HALF_UP allocations preserve residuals/exhaustion/LIFO/replacement, including genuine zero cost/service, free stock item within positive invoice, changed average and later consumption requiring source settlement; no zero-invoice policy weakened. Actual lot/serial, native expired-lot denial and inactive correction tested. Current actor/company/branch/intent/version/custody/payment/period/account denial before costs/recovery; no new cost.read/ledger.post grant for existing cashier return role. Native header/line/allocation/parent/physical/value/journal completion rejects missing/forged source/cost/actor/company/version/parent and omitted effects, including bypassed service receipt. Rollback after native seal and after first JE at counter limit, independent same-key/competing source/correction, restricted runtime positive and immutable source/allocation/journal/native generic-reverse denial pass.

Readonly typed prior-return review and retired archive reconcile original allocations/movements/JEs without current stock/catalog SQL access, including historical replay after closed shift/retirement. Real final physical version admits correction+delivery inverse+retirement while reserve/other-delivery writers cannot consume outstanding return inverse slots. Safe/additive and refused-lossy migration/source protections retain history. Full original ReturnTests19, storage11, changed migration6, delivery3, neutral/mixed3, owning order1, review3, generic journals2, authenticated CSRF return flow1 and fiscal-activation denial1 retained. Not full-suite/hosted CI/official/provider/production-history scale acceptance.

Parent operating_value_events/book/M05/R11 remain in_progress. Next standalone_issue_cost_source is the existing ADR0075 actual reservation issue/reverse source, original-cost full correction/COGS and unchanged live stock business authorization, native physical/value/journal/lifecycle/capacity completion and SQL/runtime/rollback/concurrency/archive/migration proof. Generic/public valued paths and remaining receipt/transfer/count/purchase/UI/production capacity/full cutover and official gates remain closed. No runtime private source or seed was run.


## 2026-11-18 — ADR0090 / T216

standalone_issue_cost_review accepted READONLY only:19 PostgreSQL cases (11new/8retained). Actual current reservation/held quantity/version, active variant/unit/lot/serial/current expiry, known reconciled pool/stock/reserved/version, sealed current epoch/configured maps/open period. Exact HALF_UP partial/exhaustion/zero cost and asset/COGS projection; sales price never cost. Current company/branch/actions before reservation/catalog/confidential queries, no superuser bypass. Clerk receives only branch/reservation/quantity/version and false action/effect flags. Canonical actor/source/quantity/type/cost tampering, real release/catalog-version/current-stock drift/retirement and unknown current coverage fail. Actual old unvalued issue remains uncosted and its correction stays fenced; only remaining current held quantity has forward projection. Real owning sales OrderHold is rejected. SELECT-only business role plus AccessLock and explicit EXECUTE on native readonly history verifiers succeeds; business UPDATE denied and revoked reservation-history proof fails closed. State including stock/positions/reservations/audit/JE/lines/counters/value sources unchanged by review.

Retained original issue/correction history and live permission checks2, actual covered hold/release1, readonly delivery SQL1, actual valued delivery/correction1, actual valued return/refund/COGS/correction1, saved-cost return review1 and epoch seed1. Failed fixture/ACL attempts retained separately, no extra accepted count. No new migration/grant/HTTP/UI/public writer/runtime deployment or provider evidence. Parent standalone_issue_cost_source stays pending: full atomic actual typed source/native physical/value/journal completion, original-cost correction, source-once recovery, shared inverse capacity, limited-runtime writer/rollback/independent concurrency/archive/migration acceptance still required. Parent events/book/M05/R11 and other adapters/full composed cutover remain open.


## 2026-11-19 — ADR0091 / T222/T224/T225

standalone_issue_cost_source accepted PRIVATE only:75 PostgreSQL cases (19new/56retained); T2201 overlaps, failed T217/T218/T219/T221/T223 retained. Actual standalone issue/stock movement/value line/pool/COGS source commit atomically; exact saved full correction independent of changed current average, two partial costs/residual exhaustion/zero without fake JE/lot/serial, native current expiry and inactive saved correction. Current actor/company/branch/action before actor/intent-bound recovery, clerk no cost.read/ledger.post and cannot stock.reverse; superuser/withdrawal no bypass. Old unvalued issue cannot acquire source cost or replay; fresh remaining held quantity may issue only against known current coverage. No caller JSON/flag or generic journal reversal authorizes source effects.

Native missing/forged source/line/audit/JE and direct pool/source/event edits rejected. Rollback after native seal and missing JE/audit restores stock, source, journal/counter/history. Independent same-key source and competing issue/correction execute exactly once; positive restricted runtime and immutable financial source, failed loss guards, safe existing-neutral source migration/public absence. Actual final physical2147483647 preserves correction/retirement and blocks new hold, insufficient inverse slots fail atomically; shared delivery/return/hold guards include outstanding issue inverses. Low external Decimal precision isolated. Retired archive reads reconcile saved source/movement/JE under SELECT-only role with current stock balance/position/reservation/catalog SELECT revoked, and explicit readonly native history EXECUTE. Generic native financial reversal denied; actual HTML typed notice/no generic form. No real-data/browser/official/full-suite/CI/production-scale claim.

Retained standalone readonly11, original reservation13, changed migration6, neutral/order/mixed5, valued delivery2, valued return2, generic finance2, original unvalued returns2, authenticated CSRF return1 and fiscal-default-denial1 plus delivery/return storage11. Remaining existing receipt compatibility boundary, transfer/count/purchase/UI/production capacity/composed cutover and provider/fiscal/hosted/device gates stay open; events/book/M05/R11 in_progress. No production operating source/seed was run. Next standalone_receipt_boundary proves explicit old receipt denial/preservation, not new invoice/cost.


## 2026-11-19 — ADR0092 / T228

standalone_receipt_boundary accepted:39 PostgreSQL cases (10new/29retained); failed T226 runtime header-lock issue and T227 HTTP-login audit fixture retained. Active valued branch item/matrix/new-cell/tracked receipt/full inverse denied before effects, original native stock fences still independently reject actual service bypass including tracked identity and mixed matrix rollback. Old matching receipt/inverse/matrix replay remains readonly after current scope/actor/intent check; changed intent cannot authorize effects. Stock.reverse+stock.read visible branch restriction precedes immutable document lookup, no superuser/withdrawn branch/foreign company bypass or cost lookup without scope. Unvalued other-branch behavior and positive limited SQL runtime receive+inverse succeed without header UPDATE permission. Removed only redundant immutable header FOR UPDATE; AccessLock, locked balances/positions and unique reversal remain. Independent receipt/opening race preserves valued snapshot or refuses stale opening; concurrent same-key inverse one source. Correct retirement resumes unvalued receipt/inverse while archived value sources stay unchanged; new forward opening fences again, never backfills old receipt cost. Real signed matrix confirmation422 with boundary message preserves all business/audit state after login baseline. No supplier invoice/payable/value JE/source or permissions/migration invented.

Retained full MatrixStock16, tracked receiving/replay/rollback/concurrency/HTTP8, opening/seed/empty-coverage3 and actual valued issue/return2. Native/raw SQL integrity assertions remain strict; only the three changed receipt-service rejection assertions now expect ValidationError. Not full-suite/CI/provider/production-scale or all I01-I20 acceptance. Public valued routes and parent events/book/M05/R11 stay open/closed as recorded. Next transfer_cost_review readonly actual BOTH-branch coverage/conservation and branch accounting contract, before actual transfer/count/purchase/UI/composed cutover. No runtime operational data command or schema/grant change.
