# حسام للنظارات | بدء جلسة تطوير OSM

اقرأ هذا الدليل في بداية كل جلسة. يكفي طلب «تابع الخطة» لاستئناف التطوير ضمن النطاق المعتمد. عند السؤال أو المراجعة التزم بالقراءة، وعند طلب محدد التزم بحدوده.

## تثبيت نقطة البداية

من جذر المشروع تحقق من هوية المستودع Elhussin/osm دون عرض بيانات الاعتماد.

    git status --short --branch
    git rev-parse HEAD
    git log -5 --oneline

عند توفر الوصول المصرح به نفّذ `git fetch origin main` ثم `git rev-list --left-right --count HEAD...origin/main`. إذا تعذر التحديث فاذكر أن حداثة المرجع غير مؤكدة. راجع الفروق قبل متابعة فرع عمل قائم. ابدأ التنفيذ الجديد من أحدث origin/main على فرع codex/ باسم المهمة. لا تعد إلى فروع ما قبل الدمج لاستعادة الخطة. لا تعمل مباشرة على main إلا بطلب صريح. حافظ على تعديلات المستخدم وتجنب reset --hard وclean والتبديل فوق عمل قائم. لا تنشر أو ترفع أو تحذف فروعًا دون تفويض خاص بالعملية.

## اختيار الخطوة والمهارات

- اقرأ [سياسة التنفيذ](../EXECUTION_POLICY.md) والأجزاء الحالية من [README](../README.md) و[الخطة](../PLAN.md) و[القبول](../ACCEPTANCE.md). استخرج next_task وnext_step وnext_work والتبعيات والعوائق من [حالة المشروع](../STATUS.json). طابقها مع القرارات المعمارية والكود والاختبارات. تحقق من أي تعارض قبل تعديل الحالة. لا تكرر المنجز ولا تتجاوز عائقًا يمس سلامة التنفيذ. تابع العمل المستقل المعتمد إن أمكن.
- اختر من .agents/skills بحسب المهمة. افتح SKILL.md لكل مهارة مطلوبة وطبّق خطواتها في وقتها. استخدم osm-task للتخطيط وosm-testing للتحقق وosm-finish للإغلاق وosm-review للمراجعة. اختر حسب النطاق من osm-django وosm-database وosm-ui وosm-accounting وosm-inventory وosm-optics وosm-pos وosm-lab وosm-insurance وosm-zatca. استخدم hussam-* اختياريًا لسد حاجة محددة دون تكرار. إن غابت مهارة فدوّن القيد وطبّق الفحوص الموثقة المتاحة.
- عند مساس التغيير بحالات LenseTrack راجع الأجزاء ذات الصلة من MASTER_PLAN وFINDINGS وGAP_ANALYSIS وACCEPTANCE في هذا المجلد. اربط الحالات LT-01 إلى LT-12 المتأثرة باختبارات قابلة للإعادة عبر REGRESSION_MATRIX.md. يخص STATUS.json هنا أدلة التدقيق فقط.

## فحص استئناف التطوير من الجذر

    python tools/agentkit/agent.py brief
    python scripts/lt_handoff.py
    python scripts/check_lt_audit.py

عند التهيئة أو بعد دمج جديد أو تغيير الأدوات تحقق من علامات التعارض في الملفات المتتبعة وصحة ملفات JSON وYAML وTOML المتأثرة واتساق الترحيلات عند تغير النماذج. نفّذ أيضًا

    python tools/agentkit/agent.py doctor
    python tools/agentkit/agent.py measure
    python -B -m unittest discover -s tools/agentkit -v

استخدم PDM من rebuild وبيئة PostgreSQL اختبارية معزولة حسب RUNBOOK. شغّل الاختبارات المتأثرة بما فيها wholesale_tests عند انطباقها صراحةً. لا تفترض شمولها في pdm run test. عند تعذر verify-resources راجع docs/rebuild/verification/RESOURCES.json ومساري OSM_REBUILD_QA_SDK_ROOT وOSM_REBUILD_QA_REFERENCE_ROOT دون طباعة أسرار أو رفع SDK. افصل نتائج CI عن التحقق المحلي ولا تخفف شروط القبول. لا تستخدم بيانات حقيقية أو ترسل مدفوعات أو مطالبات أو فواتير أو رسائل.

## تسليم جلسة التنفيذ

1. سجّل معرّف الدفعة والاختبارات والأمر والبيئة والنتيجة والقيود في docs/rebuild/TEST_LOG.md. ميّز السيناريو عن مرات إعادة تشغيله.
2. داخل docs/rebuild حدّث PLAN.md وCHANGELOG.md وSTATUS.json في التغيير نفسه عند تقدم العمل، واربط ADR عند تغير القرار. احتفظ بالعوائق المفتوحة. حدّث REGRESSION_MATRIX.md بدليل محدد لكل نتيجة جديدة.
3. نفّذ الفحوص الأصلية في AGENTS.md. عند الفشل اذكر السبب والتأثير ولا تغيّر معيار القبول. اختم بملخص عربي يذكر الفرع وHEAD والمهارات المستخدمة وحالات LT والملفات المتأثرة، نتيجة التحقق، أول خطوة تالية. لا تتضمن المخرجات بيانات مرضى أو أسرار.
