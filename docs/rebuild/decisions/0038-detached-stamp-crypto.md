# ADR0038 — نواة توقيع بصمة منفصلة

2026-11-12؛ R10-M05 بعد ADR0037/T088؛ M04 مكتملة. مكوّن تشفير داخلي، ليس ختم XAdES مكتملًا أو مدير مفاتيح أو مرشحًا معتمدًا.

تراجع ZS03 §2.2.1 ص13 (SHA256/ECDSA256) وملف الشهادة ص14 (P-256). لا نستنتج من هذا أن secp256k1 وحده شرط رسمي؛ النواة تتطلب expected_curve صريحًا من secp256r1 أو secp256k1 وتطابق المفتاح والشهادة معه، ولا تختار منحنى من مدخل متصفح. النطاق التقني واختبار توافق SDK لا يثبتان ملف شهادة الهيئة.

sign_digest يأخذ بصمة32bytes، PEM PKCS8 مفردًا في الذاكرة، وشهادة DER مفردة ووقتًا واعيًا وexpected_curve. يفحص bounds والتشفير/كلمة المرور وتطابق المفتاح العام وصلاحية الشهادة في ذلك الوقت، وBasicConstraints CA=false وKeyUsage.digital_signature. لا يفحص trust chain/CRL/OCSP أو VAT/EGS subject profile، ولا يستمد ثقة من شهادة ذاتية. يتحقق verify_digest من DER ECDSA ضد البصمة نفسها. يستخدم Prehashed(SHA256) كي لا يعاد hash البصمة؛ هذا عقد primitive، وليس اختيار ما يوقّع داخل XAdES SignedInfo.

الناتج public-only immutable: بصمة/توقيع Base64 وبصمة شهادة/SPKI والمنحنى، وcertificate_trust_verified/can_finalize/production_ready=false. لا مفتاح أو كلمة مرور أو subject DN أو XML/مسارات في التقرير أو الاستثناء. لا ملفات/subprocess/network/DB في النواة، ولا ضمان محو ذاكرة Python للأسرار. تخزين المفاتيح وعزل الوصول ودورة تدويرها عمل منفصل لم ينفذ. لا HTTP/CLI يأخذ مفتاحًا ولا schema/صلاحية ERP جديدة.

cryptography48.0.1 مثبت من PDM lock؛ مراجع API المثبتة في STAMP_CRYPTO.md. حالات الاختبار تولد مفاتيح وشهادات صناعية جديدة في كل تشغيل، دون عينات SDK. تحقق متبادل فعلي مع OpenSSL CLI (تنفيذ/خلفية تشغيل منفصلان، ليس ادعاء خوارزميتين مستقلتين) يثبت Prehashed وDER، مع رفض البصمة/التوقيع/المفتاح المعدل والصلاحية/المنحنى/الاستخدام غير المناسب. توافق XML الكامل وQR/SignedProperties/SignedInfo لم يثبت بعد؛ T069 وM05 مفتوحتان والإصدار مغلق.
