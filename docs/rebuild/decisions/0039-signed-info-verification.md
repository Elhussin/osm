# ADR0039 — تحقق توقيع SignedInfo مستقل

2026-11-12؛ R10-M05 بعد ADR0038/T089؛ M04 مكتملة. هذه مرحلة تحقق جزئي، لا XAdES core validation كامل أو تركيب توقيع جاهز للإصدار.

مراجعة ZS03 ص19–21 وW3C XMLDSig1.1 §3.2.2/§6.4.3 تفرق بين توقيع SignedInfo والتحقق من digest كل Reference. XMLDSig ECDSA يرمز r||s بعرض ثابت، وليس DER primitive. التجربة الفعلية على عينة legacy-time QA من SDK3.0.8 المحلي أظهرت DER71bytes وType يشير إلى ds:SignatureProperties بدل النوع المنصوص SignedProperties. التوقيع تحقق ضد SHA256(invoice_digest) ولم يتحقق ضد SignedInfo المعياري. لا نعمم النتيجة على إصدارات أخرى ولا نستبدل ما يوقع لإرضاء SDK؛ فجوة توافق إضافية موثقة، ونجاح SDK المحلي ليس قبولًا مستقلاً.

verify_signed_info يتطلب شهادة DER متوقعة ووقتًا واعيًا ومنحنى صريحًا، مع شهادة مضمنة مطابقة. يقبل توقيعًا أحاديًا داخل UBL extensions، وIDs غير متكررة، وخوارزميات C14N1.1/ECDSA-SHA256، ومرجعين محليين محددين وربط SignedProperties بنفس Object/Signature. يرفض URI خارجية/التفاف IDs ومخططًا آخر، ولا يجلب URI أو يحاول خوارزميات بديلة. الترميز raw64bytes يحول إلى DER عند استدعاء النواة فقط.

نسخ SignedInfo ينقل namespace bindings السارية من الأقرب للأبعد دون تغيير prefixes أو whitespace، ويستخدم محرك C14N1.1 الحقيقي بلا comments أو exclusions الفاتورة. يرفض xml:* على المسار لأن معالجة الوراثة/base تحتاج دعمًا إضافيًا لم ينفذ، بدل محاكاة خاطئة. وظيفة canonicalization مستقلة بجذر SignedInfo محدود، مع نفس DTD/bounds/timeout/atomic guards، ولا تعمم parser الفاتورة على جذور عشوائية. CLI محلي لتكرار الاختبار يقبل fragment supplied فقط، لا tenant/keys/HTTP؛ الناتج يحتوي canonical fragment Base64 (ليس تقرير أسرار أو ملف موقّع).

الناتج يثبت signed_info_signature_verified فقط ويربط SHA256 لكل bytes المصدر وSignedInfo. reference_digests_verified/certificate_trust_verified/can_finalize/production_ready=false دائمًا. تغيير بيانات الفاتورة خارج SignedInfo قد يبقي هذا الإثبات الجزئي ناجحًا؛ يجب أن تفشل المراجع في مدقق كامل لاحق. لا يفسر هذا السجل كإثبات سلامة فاتورة أو QR أو schema أو شهادة. لا DB/schema/دور أو عامل أعمال أو مفاتيح دائمة جديدة.

القبول: SignedInfo مولد صناعيًا بتوقيع رياضي حقيقي، C14N1.1 فعلي داخل Docker، تحقق OpenSSL CLI من bytes SignedInfo، وتغيير SignedInfo/السياق/المفتاح/الترميز/IDs/الخوارزمية يرفض؛ اختبار يثبت حد المراجع غير المحققة. إعادة SDK legacy QA فعلية سالبة للمدقق الصارم، وحفظ تقرير منقح دون XML/keys/certs. مكتبة الملف الحالي لا توقع أو تعيد صياغة invoice XML. التالي تحقق المراجع/SignedProperties وبناء envelope ومعالجة namespaces ثم QR وتركيب UTC-Z كامل وأداة مستقلة، مع بوابات T069/الثقة والإنتاج باقية.
