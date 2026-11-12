# ADR0029 — تشغيل Docker للتجربة المحلية

2026-11-12؛ طلب المستخدم تشغيل النظام بحاوية. مسار دعم داخل R10-M05 لا يغير ترتيب الأعمال أو يدعي اكتمال تشغيل الإنتاج R14. يعتمد ADR0002/0004؛ PDM وlock نفسهما مصدر الاعتماديات.

حاوية web تطويرية غير root، ترتبط loopback على8100 وتستخدم دور DB runtime فقط. لا بيانات مالك DB أو ملف .env داخل صورتها. حاوية admin اختيارية profile tools، من الصورة نفسها، لأوامر deployment الصريحة فقط؛ لا ports ولا provisioning عام. الترحيل/المنح/إنشاء الشركة لا ينفذها startup الويب تلقائيًا. PostgreSQL ووحدة تخزينه القائمة optics-rebuild لا يحذفان أو يستبدلان؛ DB_HOST=db وDB_PORT=5432 داخل شبكة Compose.

سياق البناء rebuild فقط، مع allowlist للملفات المطلوبة؛ لا .env أو .venv أو .tools أو اختبارات/أمثلة مزود أو media مضمنة. تثبيت PDM2.29.7 ثم lock check وsync --prod --no-editable، لا ملف requirements بديل أو تعديل lock. صور الفحص الحالية محفوظة داخل قاعدة الشركة، وتبقى في volume PostgreSQL؛ لا mount للكود أو أسرار Windows. SMTP اختياري عبر متغيرات صريحة دون نسخ ملف البيئة كله. لا SDK/Java أو شهادة إنتاج في الصورة.

هذا runserver للتطوير فقط مع healthcheck وبدون autoreload، لا نشر أو TLS أو إعداد خادم إنتاج. اختبار القبول الفعلي: build من lock، فحص Django/ترحيلات من admin، منح/runtime verification، web جاهز وHTTP سليم، UID غير root وغياب أسرار المالك/.env من web، وبقاء volume PostgreSQL نفسه. فشل الاتصال أو بناء الصورة تعذر تحقق وليس نجاحًا. لا اختبارات PostgreSQL وهمية ولا إعادة إنشاء شركة/كلمة مرور تلقائية.
