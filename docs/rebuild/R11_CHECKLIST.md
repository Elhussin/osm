# R11 — المشتريات والجملة والآجل والتحصيل

2026-11-16 ADR0073/T163 accepts purchase_draft_core only: branch-scoped revisioned combined-invoice/receipt proposal, explicit unit cost/flat line discount/declared VAT and unverified proposed basis, exact amounts and live hypothetical moving-average projection. No stock/JE/payable/reservation from draft.68 relevant cases passed; M04/R11 stay open. Next purchase_draft_ui_and_preview with dedicated UI, safe current preview consistency, CSRF and phone/desktop acceptance; M05 posting/tax eligibility/ref uniqueness/operating valuation remain closed.

2026-11-16 ADR0072/T162 closes M03 in its policy/configuration/initial-opening foundation scope after cost policy, core/UI setup, full review, atomic source/correction and UI/source reconciliation.19 relevant cases passed; parent R11 remains open. Next M04 drafts/previews only. M05 must implement operating value book, source-aware all R08/R10 quantity/COGS/return/reversal paths, old-unvalued boundaries and readiness/reconciliation before any frozen cutover denial is lifted. M03 acceptance never certifies daily valued operations.

ADR0071 يحدد افتتاحًا ذريًا وتصحيحًا مستقلًا بقيد مصدر صريح وقيم محفوظة. الافتتاح النافذ يوقف حركات المخزون والحجز وتغيير إعداد التكلفة في الفرع حتى تتوفر محولات تكلفة لكل حركة؛ التصحيح يزيل هذا الافتتاح ويستأنف المسار الكمي. هذا حد انتقالي مختبر، وليس تفعيل تشغيل يومي للمخزون المقيم. تظل واجهة الموافقة والمطابقة ومسارات التشغيل بالقيمة لازمة قبل الانتقال الحقيقي؛ لا إغلاق M03 بمجرد الكاتب.

ADR0070: opening_cost_review مرحلة مستقلة قبل الكاتب: مراجعة جميع الأرصدة الموجبة بتاريخ اليوم وقيم صريحة وإصدارات الكميات وهويات التتبع. لا مصدر محفوظ أو اعتماد أو تفعيل منها. opening_cost_posting يحتفظ بمعايير الذرية والتصحيح والتزامن والمنح، ثم opening_cost_ui_and_reconciliation؛ لا إغلاق M03 بالمراجعة وحدها.

2026-11-16 ADR0069/T155 accepts purchase_cost_setup_ui only:12 relevant cases passed; M03 remains open. Next opening_cost_posting must prove approved date/value and current quantity/version coverage, immutable opening source/JE/correction and fencing of valued versus unvalued stock paths; then opening UI/reconciliation. No activation or retroactive COGS from settings.

2026-11-16 — ADR0068/T152: اكتملت نواة إعداد حسابات التكلفة بإصدارات مستقلة لكل فرع، مع تاريخ وفترة وحسابات صريحة وحظر محفوظ. يفحص الجاهزية أحدث إصدار فقط ويعيد التحقق من الحسابات وشجرتها والفترة دون الرجوع إلى إعداد أقدم؛ الحالة المحفوظة لا تسمح بتقييم أو ترحيل. cost.configure للمالك، وcost.read للمالك/المحاسب داخل الفروع المخولة مع قراءة الدفتر؛ لا تجاوز إداري ضمني. نجحت66 حالة مختلفة ذات صلة (16 PostgreSQL و50 سياسة، منها13 جديدة و53 انحدار)، تشمل التزامن والتراجع وحراس SQL والمنح والترحيل المحافظ والعزل والتكرار. طبقت inventory0006/0007 والمنح وحاوية8100 سليمة دون إعداد تشغيلي أو أرصدة تجريبية. التالي شاشة الإعداد ثم افتتاح التكلفة ومطابقته؛ M03 وR11 مستمرتان وبوابات R13 مغلقة.

2026-11-16 — ADR0067/T151: اختار المستخدم المتوسط المرجح المتحرك. اكتملت نواة الحساب الخالصة فقط ضمن R11-M03: قيمة إجمالية بالهللات، استلام بتكلفة صريحة، صرف من المتوسط مع بقاء فروق التقريب وإغلاق الرصيد عند الاستنفاد، ومرتجع من تكلفة الصرف الأصلية موزع تراكميًا وتصحيح بقيمته المحفوظة عند إتاحتها. نجحت10 حالات حسابية مختلفة على Windows/Linux، مع مدخلات فاسدة وسعة وحدود وصفر صريح مقابل قيمة مفقودة وحفظ القيمة؛ ليست إثبات PostgreSQL أو صلاحيات أو ترحيل. M03 مستمرة؛ التالي إعداد حسابات التكلفة والافتتاح بإصدارات ثم الكاتب والشاشة والمطابقة. لا تفعيل تقييم أو COGS أو تعديل أرصدة/قيود سابقة أو حاوية، وبوابات R13 مغلقة.

2026-11-16 — ADR0066/T150: اكتملت R11-M02 لدليل الموردين التجاري المستقل عن الملفات الطبية: رمز ثابت وفريد داخل الشركة، إنشاء وتحديث وتعطيل وإعادة تفعيل بإصدارات وتاريخ غير قابل للتعديل، بحث وسجل20 بالصفحة ومنع تكرار الطلب وتعارض التعديل. supplier.read/manage صلاحيتان صريحتان على مستوى هوية الشركة؛ المالك يدير والمحاسب يقرأ، دون منح ضمني لأدوار الفروع أو superuser ودون عرض أرصدة/مشتريات الفروع. نجحت63 حالة مختلفة ذات صلة (12 PostgreSQL و49 سياسة و2 متصفح، منها12 جديدة و51 انحدار)، وراجعت6 صور للهاتف390 دون JS وسطح1440. المحاولات الفاشلة T147–T149 محفوظة، ومنها نقص تضمين التطبيق في Docker وقد صُحح. طبقت suppliers0001/0002 والمنح وحاوية8100 محدثة وسليمة دون بيانات تشغيل تجريبية. لا مخزون أو ذمة أو قيد من حفظ المورد؛ التالي M03 لحسم التكلفة والافتتاح والحسابات قبل المشتريات، وR11 مستمرة وبوابات R13 مغلقة.

2026-11-16؛ المرجع ADR0065. R10 مقبولة محليًا T145، وبوابات الإصدار الرسمي R13 مغلقة. اختار المستخدم أن تكون فاتورة المورد والاستلام معًا فقط؛ لا استلام شراء منفصل ينتظر فاتورة.

| المعلم | المخرج | الاعتماد | قبول الإغلاق |
|---|---|---|---|
| M01 | مراجعة المصادر وحدود المجال والخطة | R10 | مصادر وروابط قابلة للتحقق، فصل الموجود عن المفقود، تسجيل اختيار المستخدم والتبعيات والقرارات المفتوحة؛ قبول وثائقي فقط |
| M02 | دليل الموردين وصلاحياته وشاشاته | M01 | رمز ثابت وفريد داخل الشركة، إنشاء وتحديث بإصدار وتعطيل دون حذف، منع التكرار وتعارض الطلبات، سبب وتدقيق، عزل الشركات والفروع وإلغاء الصلاحية قبل القراءة/replay، PostgreSQL وCSRF وهاتف دون JS؛ لا مخزون أو قيد أو ذمة |
| M03 | سياسة تقييم المخزون والافتتاح وتعيين حسابات الشراء | M02 | حسم طريقة التكلفة والافتتاح ومصادر المرتجع والفروقات، فصل التكلفة عن سعر البيع، معالجة الأرصدة غير المقيمة دون اختراع صفر أو تعديل التاريخ؛ إعداد بإصدارات وحسابات/فترات صالحة واختبارات فعلية قبل كاتب الترحيل |
| M04 | مسودة الشراء والتسعير والتحقق قبل الاعتماد | M03 | مورد وفرع وعملة ووحدة وكميات وتكلفة وخصومات وضريبة وتتبّع؛ معاينة ثابتة وإصدارات وتفويض؛ لا حركة مالية أو مخزنية من المسودة أو معاينتها |
| M05 | اعتماد فاتورة المورد والاستلام معًا | M04 | مصدر شراء صريح، مخزون وتكلفة وقيد وذمة وترقيم وتدقيق في معاملة واحدة؛ دفعات/تسلسلات ومنع الازدواج، فشل أي جزء يلغي الجميع؛ PostgreSQL للتزامن وrollback والمنح والترحيل وHTTP ومتصفح؛ محولات قيمة لكل R08/R10 وCOGS قبل رفع إيقاف الفرع |
| M06 | سداد الموردين ومرتجع الشراء وكشفه | M05 | تخصيص سداد جزئي/كامل دون تجاوز، منع رد أو عكس مزدوج، مرتجع بهوية وتكلفة أصلية وأثر مخزني ومالي، عكس محفوظ وشروط إتاحة، مطابقة الذمة والقيد والنقد/البنك وفق طريقة السداد المعتمدة؛ خدمة وشاشة واختبارات |
| M07 | بيانات عميل الجملة وشروط وأسعار وحد الائتمان | M02 | فصل البيانات التجارية عن الطبية، إعادة استخدام أولوية قواعد السعر، إصدارات وشروط استحقاق وحدود وتعرض ائتماني محدد، صلاحيات وموافقة وتزامن؛ القرار قبل السماح بالآجل |
| M08 | بيع الجملة الآجل والاستحقاق والتحصيل المخصص | M06 وM07 | مسار مستقل عن شرط سداد التجزئة الكامل، لا تجاوز للائتمان بالتزامن، ذمم وتحصيل/تخصيص ومرتجع وعكس مترابطة؛ فواتير محلية مختبرة دون فتح بوابات رسمية |
| M09 | قبول الدورة الكاملة للمشتريات والجملة | M08 | مطابقة كمية وقيمة ومورد/عميل وقيود وتخصيصات وفترات، فشل وصلاحيات وعزل وتكرار وتنافس، هاتف وسطح مكتب، توثيق حدود الفوترة الرسمية والأجهزة |

## قرارات التنفيذ التالية

- M02: المورد كيان تجاري للشركة، لا نوع من المريض أو المستخدم. تحدد مصفوفة أفعال القراءة والإدارة ونطاق الفروع في ADR وظيفي قبل النموذج، وتضاف إلى القوالب الثابتة دون محرر أدوار.
- M03: اكتملت السياسة وإعداد الحسابات والافتتاح الأولي وشاشته ومطابقته حتى ADR0072/T162. يحدد المشغل خرائطه وتاريخ اليوم وقيم الاقتناء الصريحة؛ لا تُستنتج من الكمية أو سعر البيع. الافتتاح النافذ يوقف الحركات، ومحولات التشغيل بالقيمة شرط M05 قبل إزالة الإيقاف.
- قبل M05: سياسة مرجع فاتورة المورد ووحدانيته، تاريخ الاستحقاق، حالات الضرائب والمراجعة. لا يُختلق حكم باسترداد ضريبة المدخلات.
- قبل M06: مصدر سداد الموردين الأول (نقد/بنك) وصلاحياته وتسويته؛ لا افتراض أنه وردية التجزئة.
- قبل M07: حد الائتمان لكل شركة عميل أم فرع، سياسة المتأخرات، ومستوى الموافقة وتوقيت احتساب التعرض.

## حدود مشتركة

الخدمات صريحة مشتركة للشاشات والتكامل؛ لا آثار مالية في save، ولا شبكات تحت قفل قاعدة البيانات. التفويض قبل البحث والعد والتجميع وإعادة الطلب. فهارس/قيود ومنح PostgreSQL تحمي المصادر، والعكس سجل مستقل لا حذف. لا SQLite لإثبات هذه الحدود، ولا نجاح من مجرد وجود ملف اختبار أو من محاكاة ترحيل ناجح. كل معلم وظيفي يحتاج أدلته قبل done.

الاستلام والفاتورة المشترك لا يمنع تنفيذ كميات جزئية لاحقًا، لكنه يستلزم مستندًا مشتركًا لكل كمية؛ لا فاتورة آجلة الوصول أو حركة مخزون يتيمة. لا إعادة تفسير إيصالات R08 القديمة كفواتير شراء، ولا تطبيق تقييم رجعي أو COGS على R10 دون قرار وترحيل أمامي مستقل.


ADR0074 — M04 UI acceptance: bounded100-code hints/manual exact entry;1–40 server-added rows without JS; explicit six-decimal cost/declared VAT, fixed supplier on edit;20-row authorized branch list/history; owner create/edit/cancel/live preview and accountant archived-only read. CSRF and current scope precede queries/recovery;900-second comparison receipt detects changed current results without posting authority. Acceptance evidence T164. M05 retains the complete source-aware operating value/COGS/cutover and supplier invoice uniqueness/tax gates, no freeze bypass.


ADR0075/T165 splits M05 without changing its scope: operating_cost_contract accepted pure arithmetic/coverage only; operating_value_book → valued_stock_and_sales_adapters → combined_purchase_posting → purchase_posting_workspace → valued_cutover_acceptance remain pending. Complete source/epoch/physical-value-JE contracts and per-source acceptance are in ADR0075. Count gain/loss account policy, old-unvalued sources and tax review must be resolved in their adapters. No frozen branch release before complete acceptance.


ADR0076 splits operating_value_book into opening_epoch_seed and operating_value_events. Seed accepts only typed active sealed opening lineage, exact complete physical/source quantities/values/versions, append-only sealed pools, current authorization/idempotency/rollback/concurrency/SQL/runtime/migration evidence. It adds no operating events or empty-variant source. Later events must establish versioned transitions and source-once/journal/physical completion before any adapter or cutover. Opening correction retires seed-only epochs by immutable lineage; future events require a separately tested reversal lifecycle.


ADR0077: opening_source_value_events accepted in T171 within the still-in-progress operating_value_events milestone. Typed actual opening/correction event lines and exact retirement1→2 must commit with existing correction/source JE, or all roll back. Reconcile event chain/pool/net ledger and preserve original source data; backfill existing active/retired epochs without new JE. Remaining operating_value_events (non-opening movement portion) must cover all daily source types/partial consumption/empty coverage before adapters or cutover; no active opening freeze bypass.


ADR0078/T173: empty_variant_coverage_review accepted with13 PostgreSQL cases (9new/4retained); distinguishes absence from an existing exact zero balance and all zero tracking identities, denies already-covered/positive/inconsistent sources, and checks fresh actor/catalog/physical versions against strict snapshots. Readonly only; empty_variant_coverage_source remains a separate dependent writer requiring one typed source/shared pool/ledger and real SQL/runtime/concurrency/rollback/zero-row insertion proof before acceptance. Active opening freeze unchanged.


ADR0079/T176: empty_variant_coverage_source accepted with37 PostgreSQL cases (11new/26retained). Typed source/shared pool/zero event, exact optional zero-row birth, same-key/competing/absence race and rollback/SQL/runtime/live scope, archived reader paging/full reconciliation and existing source correction retirement verified. No positive stock/reservation bypass, daily source/partial consumption or cutover. Later operating_value_events must extend typed daily sources and current-ledger/pool transitions; current admission validation is intentionally limited to reconciled frozen version1 books.


## 2026-11-17 — ADR0080

ADR0080 / T178: sale_delivery_cost_review accepted, 13 PostgreSQL cases; readonly aggregate exact known cost, residual line allocation and proposed COGS/account/period snapshot. sale_delivery_cost_source remains pending: actual typed delivery/lines and initial allocations, physical/pool/value-event/COGS atomicity, SQL/runtime/concurrency/rollback/reversal proof. Parent operating_value_events/book/M05/R11 remain in_progress; daily valued cutover closed.


## 2026-11-17 — ADR0081

ADR0081 adds business_delivery_cost_plan as a prerequisite of sale_delivery_cost_source: one private exact planner for current business delivery authorization, financial review keeps cost scope, business response hides cost/account/source facts. No persisted delivery-cost source, saved allocation, pool transition, COGS, reversal or freeze release follows from this prerequisite. Require those remaining source-writer/SQL/runtime/rollback/concurrency tests before closing sale_delivery_cost_source, book/events/M05/R11.

T180:27 distinct PostgreSQL cases passed (6new/21retained); business_delivery_cost_plan accepted only. sale_delivery_cost_source remains pending; events/book/M05/R11 remain in_progress.


## 2026-11-17 — ADR0082

ADR0082 implements additive tenant delivery source/allocation storage within sale_delivery_cost_source; this milestone stays in_progress with no completion evidence assigned. Both owner and runtime delivery-value writes stay denied pending full atomic writer/reversal and deferred physical/value/COGS SQL completion. Existing opening/empty sources and unvalued history are preserved. Remaining initial source allocations, actor/intent-bound replay, source consumption/reversal, stock/pool/JE versions, runtime/rollback/concurrency/reconciliation and all adapter/cutover acceptance are still required.

T183:17 distinct PostgreSQL cases passed (5new/12retained), storage/denial/migration/old-source boundaries only. Live runtime metadata confirms SELECT-only allocation storage and no public table. sale_delivery_cost_source and events/book/M05/R11 remain in_progress, with completion evidence intentionally unset until the full writer acceptance is met.


## 2026-11-17 — ADR0083

ADR0083/T191/T192 closes sale_delivery_cost_source ONLY: private actual delivery/typed source/initial allocation/physical/pool/COGS atomicity and full saved-cost correction, current business authority, failure/SQL/runtime/concurrency/history controls. No partial-return-cost adapter or public valued-route activation. Next operating_book_lifecycle must replace version1-only coverage/admission/retirement assumptions with current source-aware evidence and resolve technical capacities while retaining correction headroom. All further stock/sales/returns adapters, combined purchase posting/UI and composed cutover remain required; parent events/book/M05/R11 stay in_progress.


## 2026-11-17 — ADR0084 / T196

operating_book_lifecycle accepted ONLY within the staged private book:39 distinct PostgreSQL cases (15new/24retained), T194 overlaps and T193/T195 failures retained. Actual daily issue→genuine-zero coverage→saved-cost full correction→current-version retirement must reconcile initial-source consumption/current pools/physical versions/net JEs; retirement moves no stock and posts no extra JE. Current native helper rejects unsealed/missing/mismatched sources, chain/physical drift, outstanding delivery and insufficient correction/retirement/event/line/version headroom. Direct pool edits remain denied; positive restricted runtime, rollback after actual native seal, independent source-once contention and refused downgrade BEFORE any guard changes passed. Public source tables/helpers remain absent. Existing opening/empty/delivery/manual financial/cash/return/fiscal-denial regressions retained. No full-suite/official/provider/production-scale acceptance.

Parent operating_value_events/book/M05/R11 remain open. Next reservation_coverage_source (existing ADR0075 requirement): actual quantity-neutral hold/release events synchronize saved held/reserved and physical/pool versions, zero value delta/no JE/counter, live business authorization before replay and no cost disclosure. Require typed immutable actual source linkage, native complete-or-rollback SQL/runtime/permissions/concurrency, archive reconciliation and unchanged unvalued flows; no generic issue/receipt/return or public freeze bypass. The later full adapter matrix remains mandatory. Technical500 pools/2000 events/80000 lines are private-stage bounds; aligned history-capacity design, measured load/recovery and all source budgets must be accepted under composed cutover BEFORE any production valued release. Do not claim that mathematical inverse headroom proves operational scale.


## 2026-11-18 — ADR0085 / T199 / T200

reservation_coverage_source accepted ONLY as a private typed reserve/release kernel:60 distinct PostgreSQL cases (17new/43retained), final audit-index2 overlap; T197/T198 overlap. Actual ReservationEvent and single value line preserve quantity/value and synchronize held/reserved/physical/pool versions, no JE/counter/StockMovement. Partial/full releases, legitimate pre-opening expired holds, actor/intent/current-scope recovery, clerk without financial access, no unknown-cost fallback, native forged/missing/duplicate effects, actual after-seal rollback, independent consumption, limited SQL-role positive/negative probes, permanent history/no late movement after retirement and readonly archived-source reconciliation verified. Actual mixed reserve→delivery/COGS→saved correction→release→retirement reconciles one shared0→6 chain. All affected migration restores and original valued/unvalued/financial/cash/fiscal-denial controls passed. Source-owned audit lookup and pending indexes deployed; not a load benchmark or full-suite/official acceptance.

Next reservation_workflow_coverage makes the remaining EXISTING R08/R10 neutral requirements explicit: cancellation including zero-held, and actual owning sales-order reserve/revision/cancel state coupling. Require source/owning-document atomic completion, scoped business authority/replay, SQL/runtime/rollback/concurrency and no cost disclosure or broad stock/cost/ledger grant for cashier. Current generic/public reserve/change and sales-owned release remain frozen; generic issue/receipt/return and all remaining adapters remain separate obligations. No public valued cutover or parent events/book/M05/R11 closure. Staged500/2000/80000 bounds, production capacity and all other M05 gates remain.


## 2026-11-18 — ADR0086 / T203 / T204

reservation_workflow_coverage accepted ONLY as a private integration:65 distinct PostgreSQL cases (19new/46retained), T20364 plus T2041; T2023 overlaps, T201 failed test-fixture attempt retained. Actual standalone remaining/zero-held cancellation and cashier-owned confirmation/cancellation bind real OrderEvent/OrderHold/revision/quotes and ReservationEvent with zero quantity/value delta/no movement/JE/counter. Multi-line same-pool chains, selected tracked position with later inactive variant, current revision, source-once replay, tenant/branch/customer authority, stale pricing/shift/version/stock failures and old unvalued order/stock compatibility verified. Native two-sided completion rejects missing/forged child/owner/parent, mismatched actual actor and invoiced-order cancellation even when the service predicate is bypassed. Failure after actual owner/source seal rolls back all parent/quote/child effects; independent contention completes once. Limited SQL runtime succeeds without broad stock/cost/ledger grants for cashier; permanent native guards retain actual owner event/hold/revision/both quotes after retirement. Readonly saved-history/reconciliation succeeds with SQL denied current stock/catalog. Safe migrations preserve sources; lossy downgrade refuses before any protection removal. No full-suite/CI/browser/provider/production-scale acceptance.

Parent operating_value_events/book/M05/R11 stay in_progress. Next sale_return_cost_review is the existing ADR0075 return-adapter requirement: readonly actual delivery/earlier-return eligibility and exact remaining saved allocation costs, partial/cumulative residuals and tracked identity under live scoped authority. No sale-price/current-average substitution, invented old-unvalued costs, cashier cost disclosure or new stock/refund/JE write. Actual valued return source and all other adapters, combined purchase/UI, capacity/composed cutover remain required; public valued and official gates stay closed.


## 2026-11-18 — ADR0087 / T206

sale_return_cost_review accepted as READONLY only:29 relevant cases (19 PostgreSQL:11new/8retained;10 retained pure arithmetic) passed; T205 failed fixture attempt retained. Actual sealed original delivery/value event/per-line allocation/issue/movement and native saved COGS journal proof drive partial/full/known-zero/service cost and exact remaining residuals, not sale prices/current averages. Actual later delivery correction changes pool average without changing original return cost; tracked identity survives catalog deactivation without catalog/current-stock reads. Actor/selection/source-cost tampering, source correction, invalid selections, live role/branch/tenant and superuser boundaries tested before confidential queries. Accountant succeeds under readonly SQL except AccessLock, with current balances/positions/reservations/catalog SELECT and business UPDATE denied; removing native proof EXECUTE rejects review. Business readiness has no cost/snapshot/hash/allocation/customer/clinical fields or write authority.

Actual service returns consume quantity, exhaust the source, and correction/sequence invalidate stale review. Actual old unvalued stock return/delivery remains uncosted and rejected. Active stock returns lacking typed saved restored-cost lineage fail closed: prefix conservation is arithmetic only, not acceptance of persisted cumulative valued stock returns. Next sale_return_cost_source must implement that lineage/consumption/correction and existing approve+resalable stock+cash refund/revenue-VAT+inventory-COGS atomic completion, SQL/runtime/rollback/concurrency/history/reconciliation. Parent events/book/M05/R11 remain open; public valued, production capacity/full cutover and fiscal/provider/hosted gates unchanged. No schema/grant/public route or runtime operational source/seed change; runtime code/health checks only. Not full-suite/official/browser/authenticated real-data acceptance.


## 2026-11-18 — ADR0088 / T207

return_cost_storage ONLY accepted:25 PostgreSQL cases (6new/19retained). Actual old local return/refund/stock and opening survive safe migration reverse/reapply; typed operating delivery/reservation/allocation/current-version retirement protection is conservatively retained on downgrade. Typed return event/line/snapshot and return-line/original delivery allocation/value-line/correction storage has exact source XORs/protected FKs/unique return line+correction/bounds. Native invoker gate rejects new return sources, metadata relabels and all allocation DML, including an accidental SQL-role INSERT grant. Runtime allocation SELECT-only and new source columns immutable; existing limited-runtime delivery correction still succeeds. Three owner-only corruption probes prove loss refusal BEFORE gate/column removal and restore all data/guards; they prove no valid valued return writer. All changed migration restores and retained readonly source-cost/real service-return history/original stock-return/cash/valued-delivery/order/fiscal-denial controls pass. No actual cumulative valued-stock-return, full-suite/provider/production-size acceptance.

sale_return_cost_source/events/book/M05/R11 stay in_progress. Next return_cost_atomic_writer must integrate actual saved cumulative allocation/correction/consumption, original approve+resalable stock+cash refund/revenue-VAT with distinct inventory/COGS, full native source/physical/pool/journal/lifecycle/capacity completion, current ACL/replay and runtime/concurrency/rollback/archive/reconciliation. No cashier broad stock/cost/ledger grants, old-source cost invention or settings bypass; ADR0087 review remains fail-closed for unproved earlier stock returns. Storage acceptance cannot enable posting or close parent/cutover/official gates.
