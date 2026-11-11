"""Deterministic unsigned UBL candidates, never an issuance or signing service."""
import base64
import hashlib
import json
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, localcontext
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo
from django.core.exceptions import ValidationError
from .amounts import calculate_document
from .tax_codes import treatment

NS = {"": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2", "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2", "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"}
for prefix, uri in NS.items():
    ET.register_namespace(prefix, uri)

UNIT_CODES = {"piece": "C62", "pair": "PR", "box": "XBX", "service": "E48"}
FIRST_PIH = "NWZlY2ViNjZmZmM4NmYzOGQ5NTI3ODZjNmQ2OTZjNzljMmRiYzIzOWRkNGU5MWI0NjcyOWQ3M2EyN2ZiNTdlOQ=="
# ZS06 section11.2.4 English vocabulary; classification and Arabic snapshot stay fixed.
REASON_ENGLISH = {
    "VATEX-SA-29": "Financial services mentioned in Article 29 of the VAT Regulations",
    "VATEX-SA-29-7": "Life insurance services mentioned in Article 29 of the VAT Regulations",
    "VATEX-SA-30": "Real estate transactions mentioned in Article 30 of the VAT Regulations",
    "VATEX-SA-32": "Export of goods", "VATEX-SA-33": "Export of services",
    "VATEX-SA-34-1": "The international transport of Goods", "VATEX-SA-34-2": "International transport of passengers",
    "VATEX-SA-34-3": "Services directly connected and incidental to a Supply of international passenger transport",
    "VATEX-SA-34-4": "Supply of a qualifying means of transport",
    "VATEX-SA-34-5": "Any services relating to Goods or passenger transportation, as defined in article twenty five of these Regulations",
    "VATEX-SA-35": "Medicines and medical equipment", "VATEX-SA-36": "Qualifying metals",
}


@dataclass(frozen=True)
class FiscalContext:
    document_id: str
    document_uuid: str
    issued_at: datetime
    kind: str
    counter: int
    previous_hash: str
    qr: str | None = None
    buyer: dict | None = None
    supply_date: date | None = None
    payment_means: str | None = None


def _text(value, limit=500):
    if not isinstance(value, str) or not value.strip() or len(value) > limit or any(
        ord(ch) not in (9, 10, 13) and not (32 <= ord(ch) <= 0xD7FF or 0xE000 <= ord(ch) <= 0xFFFD or 0x10000 <= ord(ch) <= 0x10FFFF) for ch in value):
        raise ValidationError("نص المستند فارغ أو يتجاوز الحد أو يحتوي محارف XML غير مسموحة.")
    return value


def _identifier(value, pattern, label):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise ValidationError("بيانات " + label + " غير صالحة للمستند.")
    return value


def _binary(value, *, hash_value=False):
    if not isinstance(value, str) or len(value) > 6000:
        raise ValidationError("قيمة Base64 للمستند غير صالحة.")
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, TypeError):
        raise ValidationError("قيمة Base64 للمستند غير صالحة.") from None
    # The published initial PIH encodes the ASCII SHA256 hex representation.
    if not data or len(data) > 4096 or (hash_value and len(data) != 32 and value != FIRST_PIH):
        raise ValidationError("طول قيمة التجزئة أو QR غير صالح.")
    return value


def _context(context):
    if not isinstance(context, FiscalContext) or context.kind not in ("simplified", "standard"):
        raise ValidationError("حدد نوع الفاتورة صراحةً.")
    _text(context.document_id, 100)
    try:
        if str(uuid.UUID(context.document_uuid)) != context.document_uuid:
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ValidationError("UUID المستند غير صالح.") from None
    if not isinstance(context.issued_at, datetime) or context.issued_at.utcoffset() is None or context.issued_at.microsecond:
        raise ValidationError("وقت المستند محدد بالثانية مع منطقة زمنية صريحة.")
    if type(context.counter) is not int or not 1 <= context.counter <= 9223372036854775807:
        raise ValidationError("عداد EGS مطلوب صراحةً دون استخدام عداد الفاتورة أو القيد.")
    _binary(context.previous_hash, hash_value=True)
    if context.qr is not None:
        _binary(context.qr)
    if context.kind == "standard" and (not context.buyer or type(context.supply_date) is not date):
        raise ValidationError("الفاتورة الضريبية تحتاج بيانات مشتري وتاريخ توريد صريحين.")
    if context.kind == "simplified" and (context.buyer is not None or context.supply_date is not None):
        raise ValidationError("مسار المبسطة الحالي للأفراد دون إدخال مشتري تجاري أو تاريخ توريد مفترض.")
    if context.payment_means not in (None, "1", "10", "30", "42", "48") or (context.kind == "standard" and context.payment_means is None):
        raise ValidationError("حدد وسيلة السداد المتفق عليها للفواتير الضريبية؛ لا يستنتج النقد أو يسجل تحصيل من هذا الحقل.")


def _seller(seller):
    if not isinstance(seller, dict) or seller.get("registration_status") != "registered":
        raise ValidationError("مسار XML الضريبي يتطلب بائعًا مسجلًا؛ لا تسجيل أو إعفاء مفترض.")
    for field in ("legal_name", "street", "district", "city"):
        _text(seller.get(field))
    _identifier(seller.get("vat_number"), r"3[0-9]{13}3", "رقم ضريبة البائع")
    _identifier(seller.get("commercial_registration"), r"[A-Za-z0-9]{1,30}", "معرف البائع CRN")
    for field in ("building_number", "additional_number"):
        _identifier(seller.get(field), r"[0-9]{4}", "عنوان البائع")
    _identifier(seller.get("postal_code"), r"[0-9]{5}", "الرمز البريدي للبائع")


def _buyer(buyer):
    required = {"legal_name", "vat_number", "street", "building_number", "additional_number", "country_subentity", "district", "city", "postal_code", "country"}
    if not isinstance(buyer, dict) or set(buyer) != required or buyer["country"] != "SA":
        raise ValidationError("مسار المشتري التجاري الحالي لمنشأة سعودية مسجلة ببيانات صريحة فقط.")
    for field in ("legal_name", "street", "district", "city", "country_subentity"):
        _text(buyer[field])
    _identifier(buyer["vat_number"], r"3[0-9]{13}3", "رقم ضريبة المشتري")
    _identifier(buyer["building_number"], r"[0-9]{4}", "عنوان المشتري")
    _identifier(buyer["additional_number"], r"[0-9]{4}", "الرقم الإضافي للمشتري")
    _identifier(buyer["postal_code"], r"[0-9]{5}", "الرمز البريدي للمشتري")


def document_data(kind, buyer, supply_date, payment_means):
    """Validate an explicit retail document choice, without inferring identity or payment."""
    if kind not in ("simplified", "standard") or payment_means not in ("", "1", "10", "30", "42", "48"):
        raise ValidationError("نوع المستند أو وسيلة السداد المتفق عليها غير صالح.")
    if kind == "standard":
        _buyer(buyer)
        if type(supply_date) is not date or not payment_means:
            raise ValidationError("الفاتورة الضريبية تحتاج تاريخ توريد ووسيلة سداد متفقًا عليها صراحةً.")
    elif buyer != {} or supply_date is not None:
        raise ValidationError("الفاتورة المبسطة الحالية للأفراد دون بيانات مشتري تجاري.")
    return dict(kind=kind, buyer=buyer, supply_date=supply_date.isoformat() if supply_date else None, payment_means=payment_means)


def xml_price(row):
    """Use an explicit price base quantity to preserve the already-rounded line base.

    ZS06 section9.3 permits price per base quantity. No source-price mutation or
    quantity/unit conversion: BT131 = BT146/BT149 * quantity - line allowance.
    """
    raw = Decimal(row["net_unit_price"])
    with localcontext() as context:
        context.prec = 50
        if raw == raw.quantize(Decimal("0.01")):
            return format(raw, ".2f"), 1
        return format(Decimal(row["line_net"])+Decimal(row["line_allowance_net"]), ".2f"), row["quantity"]


def checked_quote(snapshot):
    """Recompute the saved financial source, without live catalog or clinical reads."""
    try:
        quote, seller = snapshot["quote"], snapshot["seller"]
        if snapshot.get("version") != 1:
            raise ValidationError("إصدار لقطة المستند غير مدعوم.")
        _seller(seller)
        if quote["currency"] != "SAR" or quote["seller"]["registration_status"] != "registered" or any(
            quote["seller"][key] != seller[key] for key in ("legal_name", "vat_number")):
            raise ValidationError("عملة أو بيانات البائع لا تطابق لقطة المستند.")
        inputs, sources, rows = quote["inputs"], quote["sources"], quote["rows"]
        if not len(inputs) == len(sources) == len(rows):
            raise ValidationError("مصادر بنود XML غير متسقة.")
        calculation = []
        for item, source, row in zip(inputs, sources, rows):
            tax = row["tax"]
            if tax["category"] == "O":
                raise ValidationError("فئة خارج النطاق تحتاج عقد مستند مستقلًا؛ لا تحول إلى فاتورة VAT في هذا المسار.")
            if tax["reason_code"] in ("VATEX-SA-32", "VATEX-SA-33"):
                raise ValidationError("التصدير يحتاج سياق معاملة ومشتري مستقلًا؛ ليس هذا مسار التجزئة المحلي.")
            if treatment(tax["category"], tax["reason_code"], tax["reason_text"]) != tax:
                raise ValidationError("التصنيف الضريبي في اللقطة غير صالح.")
            if any(source["tax_revision"][key] != tax[key] for key in ("category", "rate", "reason_code", "reason_text")):
                raise ValidationError("مصدر تصنيف XML لا يطابق البند المحفوظ.")
            if source["catalog"]["unit"] not in UNIT_CODES or source["catalog"]["sku"] != item["sku"]:
                raise ValidationError("وحدة الصنف أو مرجعه غير متسقة.")
            _text(source["catalog"]["product"], 200)
            _text(source["catalog"]["sku"], 60)
            calculation.append({key: item[key] for key in ("quantity", "price_basis", "discount_kind", "discount_value")} | {
                "unit_amount": item["unit_amount"] if item["price_basis"] == "gross" else source["catalog"]["unit_price"], "tax": tax})
        discount = quote["document_discount_input"]
        result = calculate_document(calculation, document_discount_kind=discount["kind"], document_discount_value=discount["value"], seller_registered=True)
        if any(result[key] != quote[key] for key in result) or Decimal(result["totals"]["payable"]) <= 0:
            raise ValidationError("مبالغ XML لا تطابق الحساب المحفوظ أو المستند صفري.")
        return quote
    except (KeyError, TypeError, ValueError, ArithmeticError):
        raise ValidationError("لقطة المستند غير مكتملة أو غير صالحة لبناء XML.") from None


def snapshot_digest(snapshot):
    return hashlib.sha256(json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _add(parent, qname, text=None, **attrs):
    prefix, local = qname.split(":")
    node = ET.SubElement(parent, "{" + NS[prefix] + "}" + local, attrs)
    if text is not None:
        node.text = str(text)
    return node


def _money(parent, name, value):
    return _add(parent, "cbc:"+name, value, currencyID="SAR")


def _category(parent, tag, tax, *, reason=False):
    node = _add(parent, "cac:"+tag)
    _add(node, "cbc:ID", tax["category"])
    _add(node, "cbc:Percent", tax["rate"])
    if reason and tax["reason_code"]:
        _add(node, "cbc:TaxExemptionReasonCode", tax["reason_code"])
        _add(node, "cbc:TaxExemptionReason", REASON_ENGLISH[tax["reason_code"]])
    _add(_add(node, "cac:TaxScheme"), "cbc:ID", "VAT")


def _party(root, tag, data, *, seller=False):
    party = _add(_add(root, "cac:"+tag), "cac:Party")
    if seller:
        _add(_add(party, "cac:PartyIdentification"), "cbc:ID", data["commercial_registration"], schemeID="CRN")
    address = _add(party, "cac:PostalAddress")
    _add(address, "cbc:StreetName", data["street"])
    _add(address, "cbc:BuildingNumber", data["building_number"])
    _add(address, "cbc:PlotIdentification", data["additional_number"])
    _add(address, "cbc:CitySubdivisionName", data["district"])
    _add(address, "cbc:CityName", data["city"])
    _add(address, "cbc:PostalZone", data["postal_code"])
    if not seller:
        _add(address, "cbc:CountrySubentity", data["country_subentity"])
    _add(_add(address, "cac:Country"), "cbc:IdentificationCode", "SA")
    scheme = _add(party, "cac:PartyTaxScheme")
    _add(scheme, "cbc:CompanyID", data["vat_number"])
    _add(_add(scheme, "cac:TaxScheme"), "cbc:ID", "VAT")
    _add(_add(party, "cac:PartyLegalEntity"), "cbc:RegistrationName", data["legal_name"])


def _allowance(parent, value, tax=None):
    node = _add(parent, "cac:AllowanceCharge")
    _add(node, "cbc:ChargeIndicator", "false")
    _add(node, "cbc:AllowanceChargeReasonCode", "95")
    _add(node, "cbc:AllowanceChargeReason", "Discount")
    _money(node, "Amount", format(value, ".2f"))
    if tax:
        _category(node, "TaxCategory", tax)


def build_invoice_xml(snapshot, context):
    """Return an unsigned candidate. No defaults for EGS context, QR or buyer data."""
    _context(context)
    quote = checked_quote(snapshot)
    issued = context.issued_at.astimezone(timezone.utc)
    try:
        if date.fromisoformat(quote["as_of"]) > issued.astimezone(ZoneInfo("Asia/Riyadh")).date():
            raise ValueError
    except (ValueError, TypeError):
        raise ValidationError("مصدر الفاتورة بتاريخ غير صالح أو مستقبل بالنسبة لوقت الإصدار.") from None
    if context.kind == "standard":
        _buyer(context.buyer)
    document = snapshot.get("document")
    if document and any(document[key] != value for key, value in document_data(context.kind, context.buyer or {}, context.supply_date, context.payment_means or "").items()):
        raise ValidationError("نوع المستند أو بيانات المشتري لا تطابق اللقطة الثابتة.")
    root = ET.Element("{"+NS[""]+"}Invoice")
    root.set("xmlns:ext", "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2")
    _add(root, "cbc:ProfileID", "reporting:1.0")
    _add(root, "cbc:ID", context.document_id)
    _add(root, "cbc:UUID", context.document_uuid)
    _add(root, "cbc:IssueDate", issued.date().isoformat())
    _add(root, "cbc:IssueTime", issued.strftime("%H:%M:%SZ"))
    _add(root, "cbc:InvoiceTypeCode", "388", name="0200000" if context.kind == "simplified" else "0100000")
    _add(root, "cbc:DocumentCurrencyCode", "SAR")
    _add(root, "cbc:TaxCurrencyCode", "SAR")
    icv = _add(root, "cac:AdditionalDocumentReference")
    _add(icv, "cbc:ID", "ICV")
    _add(icv, "cbc:UUID", context.counter)
    for key, value in (("PIH", context.previous_hash), ("QR", context.qr)):
        if value is not None:
            node = _add(root, "cac:AdditionalDocumentReference")
            _add(node, "cbc:ID", key)
            _add(_add(node, "cac:Attachment"), "cbc:EmbeddedDocumentBinaryObject", value, mimeCode="text/plain")
    _party(root, "AccountingSupplierParty", snapshot["seller"], seller=True)
    if context.kind == "standard":
        _party(root, "AccountingCustomerParty", context.buyer)
        _add(_add(root, "cac:Delivery"), "cbc:ActualDeliveryDate", context.supply_date.isoformat())
    else:
        _add(_add(root, "cac:AccountingCustomerParty"), "cac:Party")
    if context.payment_means:
        _add(_add(root, "cac:PaymentMeans"), "cbc:PaymentMeansCode", context.payment_means)
    with localcontext() as ctx:
        ctx.prec = 50
        for group in quote["vat_breakdown"]:
            discount = sum(Decimal(row["document_allowance_net"]) for row in quote["rows"] if (row["tax"]["category"], row["tax"]["rate"]) == (group["category"], group["rate"]))
            if discount:
                _allowance(root, discount, group)
    _money(_add(root, "cac:TaxTotal"), "TaxAmount", quote["totals"]["vat"])
    total = _add(root, "cac:TaxTotal")
    _money(total, "TaxAmount", quote["totals"]["vat"])
    for group in quote["vat_breakdown"]:
        subtotal = _add(total, "cac:TaxSubtotal")
        _money(subtotal, "TaxableAmount", group["taxable"])
        _money(subtotal, "TaxAmount", group["tax"])
        _category(subtotal, "TaxCategory", group, reason=True)
    total = _add(root, "cac:LegalMonetaryTotal")
    for tag, field in (("LineExtensionAmount", "line_net_total"), ("TaxExclusiveAmount", "net"), ("TaxInclusiveAmount", "tax_inclusive"), ("AllowanceTotalAmount", "document_allowance_net")):
        _money(total, tag, quote["totals"][field])
    _money(total, "PrepaidAmount", "0.00")
    if Decimal(quote["totals"]["payable_rounding"]):
        _money(total, "PayableRoundingAmount", quote["totals"]["payable_rounding"])
    _money(total, "PayableAmount", quote["totals"]["payable"])
    for row, source in zip(quote["rows"], quote["sources"]):
        line = _add(root, "cac:InvoiceLine")
        _add(line, "cbc:ID", row["position"])
        unit = UNIT_CODES[source["catalog"]["unit"]]
        _add(line, "cbc:InvoicedQuantity", row["quantity"], unitCode=unit)
        _money(line, "LineExtensionAmount", row["line_net"])
        if Decimal(row["line_allowance_net"]):
            _allowance(line, Decimal(row["line_allowance_net"]))
        tax = _add(line, "cac:TaxTotal")
        _money(tax, "TaxAmount", row["line_vat"])
        _money(tax, "RoundingAmount", row["line_with_vat"])
        item = _add(line, "cac:Item")
        _add(item, "cbc:Name", source["catalog"]["product"])
        _add(_add(item, "cac:SellersItemIdentification"), "cbc:ID", source["catalog"]["sku"])
        _category(item, "ClassifiedTaxCategory", row["tax"])
        price = _add(line, "cac:Price")
        unit_price, base_quantity = xml_price(row)
        _money(price, "PriceAmount", unit_price)
        _add(price, "cbc:BaseQuantity", base_quantity, unitCode=unit)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
