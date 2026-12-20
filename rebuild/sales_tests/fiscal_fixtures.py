"""Synthetic financial sources, never copied from SDK examples or patient data."""
from datetime import datetime, timezone, date
from sales.amounts import calculate_document
from sales.tax_codes import treatment
from sales.fiscal_xml import FiscalContext, FIRST_PIH


def financial_snapshot(*, prices=("115",), tax=None, unit="piece", quantity=1, line_discount="0", document_discount="0", basis="gross"):
    tax = tax or treatment("S")
    inputs = [dict(sku=f"SYNTHETIC-{index}", quantity=quantity, price_basis=basis, unit_amount=price if basis == "gross" else None, discount_kind="amount", discount_value=line_discount) for index, price in enumerate(prices, 1)]
    calc = [{key: row[key] for key in ("quantity", "price_basis", "discount_kind", "discount_value")} | {"unit_amount": price, "tax": tax} for row, price in zip(inputs, prices)]
    quote = calculate_document(calc, document_discount_value=document_discount)
    seller = dict(legal_name="Synthetic optical seller", registration_status="registered", vat_number="300000000000003", commercial_registration="1010101010",
        street="Synthetic street", building_number="1234", additional_number="5678", district="Synthetic district", city="Synthetic city", postal_code="12345")
    quote.update(currency="SAR", as_of="2026-11-11", inputs=inputs, sources=[dict(catalog=dict(sku=row["sku"], product="Synthetic optical item", unit=unit, unit_price=price), tax_revision=dict(tax)) for row, price in zip(inputs, prices)],
        document_discount_input=dict(kind="amount", value=document_discount), seller={key: seller[key] for key in ("legal_name", "registration_status", "vat_number")})
    return dict(version=1, quote=quote, seller=seller)


def fiscal_context(**changes):
    return FiscalContext(**(dict(document_id="INV-QA-1", document_uuid="ba6bc36f-aada-47d1-9c21-4f83f2d56f97", issued_at=datetime(2026, 11, 11, 9, 0, tzinfo=timezone.utc), kind="simplified", counter=1, previous_hash=FIRST_PIH) | changes))


def commercial_buyer():
    return dict(legal_name="Synthetic registered buyer", vat_number="300000000000013", street="Synthetic buyer street", building_number="4321",
        additional_number="8765", country_subentity="Synthetic buyer region", district="Synthetic buyer district", city="Synthetic buyer city", postal_code="54321", country="SA")
