# ADR0040 — تحقق المراجع وربط الخصائص

2026-11-12؛ M05 بعد ADR0039/T090 وM04 المكتملة. مكوّن تحقق رياضي محدود لا توقيع جاهز أو اعتماد هيئة.

verify_references يجمع توقيع SignedInfo مع تحقق بصمتي مرجعي Invoice وSignedProperties باستخدام C14N1.1 فعلي والسياق الموروث للـnamespaces. المدخل ثابت bytes ولا تقرير أو digest مستورد، وشهادة متوقعة ووقت مصدر واعٍ whole-second ومنحنى صريح. SigningTime يجب أن يساوي سياق المصدر بصيغة UTC-Z، وSigningCertificateV2/CertDigest يربط SHA256 DER الشهادة نفسها؛ دعم leaf واحد لا يحقق path/trust/issuer/CRL/OCSP. معيار ETSI1.3.2 المحدث201601 يعرّف SigningCertificateV2 في namespace1.3.2؛ المخطط الأصلي القديم لا يكفي مرجعًا لهذه الخاصية.

ملف التحويل المدعوم صريح: ثلاث XPath نسبية ثابتة لاستبعاد ext:UBLExtensions وcac:Signature وQR، ثم C14N1.1، مع تحقق namespace bindings. لا تنفيذ XPath عام/XSLT/URI أو محاكاة تحويلات مجهولة، ولا default C14N1.0. مرجع الخصائص يتطلب C14N1.1 صريحًا أيضًا. كل قيد ملف تطبيق محدود وليس ادعاء قبول ZATCA. مثال ZS03 ص20 يبدأ // بينما W3C §6.6.3 يستخدم التعبير النسبي؛ لا يعاملان كشيء واحد بصمت. الشكل ذو // يرفض حتى حسمه بعقد وأداة مستقلة وسند provider؛ اختلاف دلالته يثبت بفحص XPath حقيقي. هذا تضارب/غموض موثق، لا تعديل مواصفة من جانبنا.

الإثبات يرفع reference_digests_verified وleaf_certificate_binding_verified وsigning_time_binding_verified فقط بعد تحقق SignedInfo والمقارنات. يبقي signature_policy_verified/full_xades_verified/qr_verified/certificate_trust_verified/can_finalize/production_ready=false. ليست صحة المراجع إثباتًا لصحة سياسة توقيع أو DataObjectFormat أو XMLschema أو QR أو ملف شهادة/تسجيل EGS، ولا يثبت الوقت المدخل وقوع توقيع فعلي وقتها. كل المحتوى خارج التحويلات المشمولة ما زال يحتاج تحققًا مستقلًا.

لا DB/schema أو صلاحيات/HTTP أو مفاتيح دائمة أو اختيار مرشح/تقدم سلسلة. الربط بعامل مفوض ومطالبة حية ومخزن مفاتيح موثوق ما زال مطلوبًا قبل استعمال أعمال. القبول: عينات صناعية توقّع فعليًا بمراجع صحيحة وC14N حقيقي لكلا المنحنيين، رفض تغيير مصدر/خصائص أو digest/type/transform/namespace مع توقيع رياضي صحيح، ربط الوقت والشهادة، وإثبات أن QR المستبعد قد يتغير دون رفع qr_verified أو الاعتماد. مراجعة مستقلة للمخطط/السياسة/envelope/QR وتوافق الأدوات قبل full XAdES؛ T069 وM05 باقية.


إثبات إضافي T091: xmlsec1 1.2.37 (OpenSSL) تحقق من SignedInfo ومرجعين2/2 على العينات الصناعية لكلا المنحنيين ورفض تعديل الفاتورة. استعمل --insecure لشهادة QA الذاتية و--enabled-reference-uris empty,same-doc وتسجيل Id للخصائص، دون مفاتيح خاصة أو ثقة مزود. مثال global XPath مع digest المجموعة الفارغة وتوقيع صحيح اجتاز xmlsec core لكنه رفض بملف التطبيق؛ لا يجوز خلط نجاح XMLDSig الرياضي مع تغطية الفاتورة المطلوبة. أداة CLI في صورة التطوير للتحقق المستقل، لا مسار تفعيل إنتاج.
