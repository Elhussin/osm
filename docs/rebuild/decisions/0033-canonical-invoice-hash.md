# ADR0033 — بصمة XML المعيارية

2026-11-12؛ M05 بعد ADR0032/T082. المصادر ZS03 §2.3.3 ص20–21 و§3 ص25، وW3C Canonical XML1.1 ومرجع libxml2/xmllint. هذا محرك بصمة مستقل، لا توقيع أو إصدار أو تفعيل سلسلة.

يفصل الناتج source_sha256 لربط bytes الأصلية عن invoice_hash وهو Base64 لـSHA256 لتمثيل C14N1.1 بعد الاستبعادات المعيارية. لا تستخدم بصمة JSON أو bytes الخام بوصفها PIH. الاستبعاد بحسب URI الاسم لا prefix: ext:UBLExtensions وcac:Signature وcac:AdditionalDocumentReference ذي cbc:ID مساويًا QR. تحفظ النصوص البيضاء المحيطة وترتيب البيانات، وتزال التعليقات وفق URI canonicalization بلا comments؛ xmllint يحتفظ بالتعليقات افتراضيًا لذلك يزال comment node صراحة قبل استدعائه. لا noblanks أو format أو إعادة تسمية namespaces أو C14N2 بدل1.1.

defusedxml يحلل UTF8 XML1.0 محدودًا ويرفض DTD/entities/external references، مع حدود حجم/عمق/عدد nodes وجذر Invoice. يعاد تسلسل DOM مع الحفاظ على prefixes/declarations والنصوص، ثم xmllint --nonet --c14n11 - من stdin. لا XInclude أو DTD loading أو network أو مسارات ملف XML يختارها مستخدم. subprocess خارج atomic بمهلة وحدود ناتج، وأخطاء منقحة دون XML/مسارات خام. يعاد فحص سلامة الناتج؛ عدم توفر محرك C14N1.1 أو فشله blocked، لا fallback تقريبي أو نجاح من mock.

حاوية Linux تثبت libxml2-utils وتظل غير root؛ PDM يضيف defusedxml ويولد lock فعليًا. Windows دون xmllint لا يعد محركًا متحققًا؛ اختبارات الحماية/parser محلية، والمحرك الحقيقي يختبر داخل Docker. يوثق إصدار المحرك وبصمة ملفه ونسخة الحاوية، لا تعتبر هذه attestation أو صحة كامل نظام التوقيع. أداة SDK للمقارنة خارج الصورة تستخدم config مؤقتًا مستقلًا، ولا مفاتيح/شهادات عينات أو اتصال مزود.

القبول: أمثلة مستقلة بتمثيل canonical متوقع، وتأثير/عدم تأثير الاستبعادات والتعليقات/whitespace وnamespace/CDATA/PI، وحدود/DTD/UTF8/XML version والرفض عند غياب المحرك/timeout/malformed output/atomic؛ محرك فعلي ثم مقارنة SDK فعلية بنتائج محددة. أي اختلاف يحتفظ به ولا يعالج بتغيير المبالغ أو minify صامت أو تغيير التوقيت. لا إغلاق T069 أو ادعاء SDK/توقيع شامل؛ لا migrations/عداد أو حفظ artifact نهائي أو API/actor policy جديد من هذا المحرك وحده.
