"""Allocate saved purchase amounts; no stock, payment or posting authority.

Allocate net and tax separately, then derive the dependent amounts. Rounding
all five columns independently can produce an unbalanced partial return.
Callers must authorize and lock the original line and effective return history.
"""
from inventory.costing import CostError, cents, money, returned_value


AMOUNT_FIELDS = frozenset({
    'subtotal', 'tax_amount', 'payable', 'acquisition', 'recoverable_vat',
})


def allocate_purchase_return(*, source_quantity, quantity, previously_returned,
                             vat_basis, original_amounts):
    """Return canonical SAR strings from an original persisted line's totals.

Quantities are integer original units, and previously_returned counts effective
returns only. Full cumulative return conserves every original cent, including
discounted or free goods. Never recalculate unit prices, discounts or VAT rates.
This function does not decide how a supplier owes/refunds an excess payment.
"""
    if not isinstance(original_amounts, dict) or set(original_amounts) != AMOUNT_FIELDS:
        raise CostError('exact saved purchase line amounts required')
    if not isinstance(vat_basis, str) or vat_basis not in {'cost', 'recoverable'}:
        raise CostError('resolved original input tax basis required')
    saved = {key: cents(value) for key, value in original_amounts.items()}
    net, tax = saved['subtotal'], saved['tax_amount']
    recoverable = tax if vat_basis == 'recoverable' else 0
    if (saved['payable'] != net + tax
            or saved['recoverable_vat'] != recoverable
            or saved['acquisition'] != net + tax - recoverable):
        raise CostError('saved purchase line amounts do not reconcile')
    allocated = {
        key: cents(returned_value(
            source_quantity=source_quantity, source_value=original_amounts[key],
            quantity=quantity, previously_returned=previously_returned,
        ))
        for key in ('subtotal', 'tax_amount')
    }
    allocated_tax = allocated['tax_amount']
    allocated_recoverable = allocated_tax if vat_basis == 'recoverable' else 0
    allocated['payable'] = allocated['subtotal'] + allocated_tax
    allocated['recoverable_vat'] = allocated_recoverable
    allocated['acquisition'] = allocated['payable'] - allocated_recoverable
    return {key: money(allocated[key]) for key in sorted(AMOUNT_FIELDS)}
