# بروتوكول القبول

1. سجّل الإصدار والفرع والوقت والبيئة وأمر التشغيل والمعرّف. استخدم بيانات افتراضية وشركتين وفرعين ومستخدمين بصلاحيات مختلفة. صف قرار الدور والحدود قبل الاختبار. لا بيانات إنتاج ولا إرسال خارجي.
2. التقط للمصدر المعني الكمية والحجز والقيمة وقيد اليومية وحالة الذمة والعهدة والحالة المعروضة قبل التنفيذ وبعده، بما في ذلك إعادة المحاولة والتصحيح. طابق نفس نطاق الفرع والفترة والعملة. سجّل ما لا ينطبق.
3. تحقق في التطبيق والخدمة وPostgreSQL حيث ينطبق. أمثلة JSON أدناه تقيس صحة معيار المقارنة فقط. للاختبارات المتزامنة استخدم اتصالات منفصلة ومزامنة بدء حقيقية. لا تشغّل مجموعتين بالتوازي على نفس قاعدة الاختبار.
4. عند الفشل سجل خطوات إعادة الإنتاج والمرجع والنتيجة المتوقعة والفعلية وأثرها والاختبار الذي أعاد العيب. أعد تشغيل الاختبار بعد الإصلاح والمجموعة المتأثرة. احذف الهوية من الدليل، لا تحذف السجلات التشغيلية.
5. التصنيف PASS لكل شرط مثبت ضمن النطاق، PARTIAL لتغطية بعضه مع نقص، FAIL لسلوك مخالف فعلي، NOT_IMPLEMENTED بعد تأكيد غياب المسار، NOT_VERIFIED لغياب دليل كاف. لا يُمنح PASS تلقائيًا عند نجاح CI أو تغيير حالة ملف الحالة.

## تشغيل الاختبارات

من الجذر، دون إعداد قاعدة بيانات:

    python scripts/lt_handoff.py
    python scripts/check_lt_audit.py
    python -m unittest discover -s rebuild/tests -p test_lt_contracts.py -v
    pwsh -NoProfile -File scripts/check-rebuild.ps1
    pwsh -NoProfile -File scripts/check-discovery.ps1

من rebuild في بيئة اختبار PostgreSQL المعزولة فقط بعد إعداد الأدوار وفق RUNBOOK، مثال PowerShell:

    $env:OSM_REBUILD_DB_MODE = "migration"
    pdm run python manage.py test sales_tests.test_lensetrack sales_tests.test_orders.CashOrderTests.test_concurrent_confirmations_for_last_stock_and_duplicate_key sales_tests.test_orders.CashOrderTests.test_service_has_no_stock_and_rx_requires_measurements_without_image sales_tests.test_returns.SaleReturnTests.test_audit_failure_rolls_back_document_stock_cash_entry_and_counter wholesale_tests.test_cycle.CommercialCycleTests.test_full_priced_draft_to_refund_and_ordered_saved_corrections --noinput --verbosity 2

تشغيل GitHub المنفصل lensetrack.yml لعينات المخزون والقيود فقط. لا يختبر مسار الهيئة ولا يسمح بدمج أو إصدار. نفذ فحوص PDM الأصلية كما في rebuild.yml، بما فيها verify-resources قبل الاعتماد الشامل. راجع شمول wholesale_tests صراحة لأن أمر test الحالي لا يسمي الحزمة. نفذ اختبارات المتصفح للواجهات المطلوبة وسجّل عدد الحالات المتمايزة لا عدد الإعادات.
