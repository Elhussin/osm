"""Pure amount proof only; not evidence of database or posting isolation."""
from decimal import localcontext
from unittest import TestCase

from inventory.costing import CostError, cents, money
from purchasing.return_amounts import AMOUNT_FIELDS, allocate_purchase_return


def original(net='0.01', tax='0.01', basis='recoverable'):
    payable = cents(net) + cents(tax)
    recoverable = cents(tax) if basis == 'recoverable' else 0
    return dict(subtotal=net, tax_amount=tax, payable=money(payable),
                acquisition=money(payable-recoverable), recoverable_vat=money(recoverable))


def allocate(amounts=None, **changes):
    args = dict(source_quantity=2, quantity=1, previously_returned=0,
                vat_basis='recoverable', original_amounts=original() if amounts is None else amounts)
    return allocate_purchase_return(**(args | changes))


class PurchaseReturnAmountTests(TestCase):
    def test_round_net_and_tax_then_derive_balanced_payable(self):
        # Independent rounding of payable(0.02/2) yields0.01, while components
        # each round to0.01. Derivation must instead produce a0.02 first return.
        first = allocate()
        self.assertEqual(first, original())
        last = allocate(previously_returned=1)
        self.assertEqual(set(last.values()), {'0.00'})
        for key in AMOUNT_FIELDS:
            self.assertEqual(cents(first[key])+cents(last[key]), cents(original()[key]))

    def test_every_partition_conserves_discounted_saved_totals_and_vat_basis(self):
        for basis in ('cost', 'recoverable'):
            saved = original('7.93', '1.19', basis)
            for total in range(1, 15):
                for first_qty in range(1, total+1):
                    with self.subTest(basis=basis, total=total, first=first_qty):
                        parts = [allocate(saved, source_quantity=total, quantity=first_qty, vat_basis=basis)]
                        if first_qty < total:
                            parts.append(allocate(saved, source_quantity=total, quantity=total-first_qty,
                                                  previously_returned=first_qty, vat_basis=basis))
                        for key in AMOUNT_FIELDS:
                            self.assertEqual(sum(cents(p[key]) for p in parts), cents(saved[key]))
                        for part in parts:
                            self.assertEqual(cents(part['payable']), cents(part['subtotal'])+cents(part['tax_amount']))
                            self.assertEqual(cents(part['payable']), cents(part['acquisition'])+cents(part['recoverable_vat']))

    def test_free_goods_and_decimal_context_independence_at_capacity(self):
        self.assertEqual(set(allocate(original('0.00','0.00')).values()), {'0.00'})
        saved = original('9999999999999998.98', '0.01')
        with localcontext() as context:
            context.prec = 2
            parts = [allocate(saved, source_quantity=1000000, quantity=999999),
                     allocate(saved, source_quantity=1000000, quantity=1, previously_returned=999999)]
        for key in AMOUNT_FIELDS:
            self.assertEqual(sum(cents(p[key]) for p in parts), cents(saved[key]))

    def test_invalid_quantities_basis_and_saved_amounts_fail_closed(self):
        for change in ({'quantity':True}, {'quantity':0}, {'quantity':3}, {'quantity':1.0},
                       {'source_quantity':True}, {'source_quantity':0}, {'source_quantity':2**63},
                       {'previously_returned':True}, {'previously_returned':-1},
                       {'previously_returned':2}, {'vat_basis':'pending'}, {'vat_basis':[]}):
            with self.subTest(change=change), self.assertRaises(CostError):
                allocate(**change)
        for field in AMOUNT_FIELDS:
            for value in (None, True, 0.01, '-0.01', 'NaN', '0.001', '10000000000000000.00'):
                with self.subTest(field=field,value=value), self.assertRaises(CostError):
                    allocate(original() | {field:value})
        for saved in ([], {}, original() | {'extra':'0.00'},
                      original() | {'payable':'0.01'}, original() | {'acquisition':'0.02'},
                      original() | {'recoverable_vat':'0.00'}):
            with self.subTest(saved=saved), self.assertRaises(CostError):
                allocate(saved)
