# ADR0041 — ربط سياسة التوقيع وتنسيق البيانات

2026-11-12؛ R10-M05 بعد ADR0040/T091 وM04 المكتملة. هذا تحقق خصائص موقعة، لا موافقة سياسة أو PKI أو اعتماد كامل.

verify_signature_policy يبدأ بتحقق SignedInfo والمراجع والوقت والشهادة في الملف نفسه، ثم يفرض SignaturePolicyIdentifier الصريح. معرّف HTTPS وبصمة SHA25632bytes متوقعان من سياق خادم موثوق، لا من XML أو HTTP. تقارن SigPolicyId/Identifier وSigPolicyHash بالمتوقع؛ لا يتبع المدقق URL أو يجلب وثيقة أو ينفذ policy transforms أو qualifiers مجهولة. expected policy ليس دليلًا على إقرار هيئة أو نفاذ قانوني؛ الربط بمعرّف/bits متوقعة فقط. مثال السياسة المثبت يستعمل ملف ZS03 العام كما هو، بلا تحويل، وبصمته السابقة في SOURCES.json؛ لا يعني أن هذا اختيار policy URI/hash مقبولًا فعليًا لدى provider قبل إثباته.

SignedProperties يحمل SignedSignatureProperties (SigningTime/SigningCertificateV2/SignaturePolicyIdentifier) وSignedDataObjectProperties واحدًا؛ DataObjectFormat واحد يشير عبر ObjectReference إلى Id مرجع الفاتورة الفعلي، لا props ولا URI خارجي، وMimeType=text/xml. يرفض ترتيب/تكرار/محتوى وعناصر غير مدعومة أو سياسة implied. Id مرجع الفاتورة NCName محدود ومتوقع محليًا، وفحص IDs السابق يمنع الالتفاف. حتى ملف يعاد حساب مراجعِه وإعادة توقيعه يرفض عند تغير السياسة/الوصف عن سياق التطبيق.

الناتج يثبت binding للسياسة/txt XML فقط بجانب reference proof، ويبقي full_xades_verified/invoice_schema_verified/qr_verified/certificate_trust_verified/can_finalize/production_ready=false. inner reference proof يحتفظ بنطاقه الأصلي؛ لا تقرير مستورد/HTTP أو ترحيل مالي/مخزني أو تقدم سلسلة أو مفاتيح/صلاحيات جديدة.

القبول: مراجع وتوقيع فعليان لكلا المنحنيين، سياسة/format صحيحان، وتعديل السياسة أو المرجع أو MIME حتى مع إعادة التوقيع يرفض؛ مقارنة xmlsec1 رياضية مستقلة. فحص SignedProperties بـxmllint مقابل ETSI201601 ومخطط XMLDSig المستورد الرسمي2008، مع cache مثبت وcatalog محلي و--nonet دون fetch وقت الفحص. لا يساوي ذلك فحص مخططات UBL/الفاتورة أو كفاية قيود ETSI الدلالية أو اعتماد URI سياسة لدى الهيئة. T069 وتباين XPath/profile وثقة الشهادة وR13 باقية. التالي envelope/UBL/العناصر الكاملة ثم QR وسير توقيع محمي واعتماد كامل.


T093 يؤكد policy_approval_verified=false بصورة مستقلة عن signature_policy_verified (binding فقط). فحص المخطط اختبار QA على fragment وليس validator runtime للفواتير؛ لم تدمج ملفات XSD الخام في الصورة/المستودع. تعثر Docker السابق T092 محفوظ ولم يخفض timeout أو يغير النتيجة إلى skip.
