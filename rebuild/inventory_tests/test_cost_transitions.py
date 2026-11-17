"""Arithmetic acceptance only; persisted source/ACL/concurrency still pending."""
from dataclasses import FrozenInstanceError
from decimal import localcontext
import unittest

from inventory.costing import CostError, Issue, Pool, MAX_CENTS, MAX_QUANTITY, opening, receive, issue
from inventory.cost_transitions import Transfer, Count, transfer, reverse_transfer, count, reverse_count


class OperatingCostTransitionTests(unittest.TestCase):
    def test_transfer_exact_source_cost_reweights_destination(self):
        result = transfer(opening(3, '100.00'), opening(2, '10.00'), 1)
        self.assertEqual(result.issued.value, '33.33')
        self.assertEqual(result.issued.after, opening(2, '66.67'))
        self.assertEqual(result.destination_after, opening(3, '43.33'))
        self.assertEqual(result.issued.after.cents + result.destination_after.cents, 11000)
        with self.assertRaises(FrozenInstanceError): result.destination_after = Pool(0, 0)

    def test_transfer_exhaustion_carries_residual_and_explicit_zero(self):
        for value in ('0.00', '0.01', '100.00'):
            original = opening(3, value)
            result = transfer(original, Pool(0, 0), 3)
            self.assertEqual(result.issued.after, Pool(0, 0))
            self.assertEqual(result.destination_after, original)
            self.assertEqual(reverse_transfer(Pool(0, 0), original, original=result), (original, Pool(0, 0)))

    def test_transfer_correction_uses_saved_cost_after_other_receipts(self):
        saved = transfer(opening(3, '100.00'), opening(2, '10.00'), 1)
        src = receive(saved.issued.after, 1, '90.00')
        dst = receive(saved.destination_after, 1, '100.00')
        corrected = reverse_transfer(src, dst, original=saved)
        self.assertEqual(corrected, (opening(4, '190.00'), opening(3, '110.00')))
        self.assertEqual(src.cents + dst.cents, sum(p.cents for p in corrected))

    def test_transfer_correction_rejects_missing_quantity_value_or_stranded_value(self):
        saved = transfer(opening(2, '10.00'), Pool(0, 0), 1)
        for dst in (Pool(0, 0), opening(1, '4.99'), opening(1, '5.01')):
            with self.subTest(dst=dst), self.assertRaises(CostError):
                reverse_transfer(saved.issued.after, dst, original=saved)
        with self.assertRaises(CostError): reverse_transfer(Pool(0, 0), Pool(0, 0), original=None)

    def test_transfer_rejects_invalid_quantities_capacity_and_forged_saved_facts(self):
        for quantity in (True, 0, -1, 1.0, '1', 3, None):
            with self.subTest(quantity=quantity), self.assertRaises(CostError):
                transfer(opening(2, '10.00'), Pool(0, 0), quantity)
        with self.assertRaises(CostError): transfer(Pool(1, 1), Pool(MAX_QUANTITY, 0), 1)
        with self.assertRaises(CostError): transfer(Pool(1, 1), Pool(1, MAX_CENTS), 1)
        bad = Issue(opening(2, '10.00'), opening(1, '6.00'), 1, 400)
        with self.assertRaises(CostError): Transfer(bad, Pool(0, 0), opening(1, '4.00'))
        with self.assertRaises(CostError): Transfer(issue(opening(2, '10.00'), 1), Pool(0, 0), opening(1, '4.00'))

    def test_count_loss_rounding_exhaustion_and_correction(self):
        original = opening(3, '100.00')
        result = count(original, 2)
        self.assertEqual((result.quantity_delta, result.value_delta), (-1, -3333))
        self.assertEqual(result.after, opening(2, '66.67'))
        self.assertEqual(reverse_count(result.after, original=result), original)
        self.assertEqual(count(original, 0).after, Pool(0, 0))
        with self.assertRaises(FrozenInstanceError): result.after = Pool(0, 0)

    def test_found_stock_requires_explicit_total_not_current_average(self):
        original = opening(3, '100.00')
        with self.assertRaises(CostError): count(original, 4)
        result = count(original, 4, gain_value='7.01')
        self.assertEqual(result.after, opening(4, '107.01'))
        self.assertEqual((result.quantity_delta, result.value_delta), (1, 701))
        self.assertEqual(reverse_count(result.after, original=result), original)
        self.assertEqual(count(Pool(0, 0), 1, gain_value='0.00').after, Pool(1, 0))

    def test_unchanged_count_cannot_revalue(self):
        pool = opening(3, '100.00')
        self.assertEqual(count(pool, 3), Count(pool, pool))
        for quantity in (2, 3):
            with self.assertRaises(CostError): count(pool, quantity, gain_value='0.00')

    def test_count_invalid_input_capacity_and_unknown_value(self):
        for quantity in (True, -1, '2', 2.0, None, MAX_QUANTITY + 1):
            with self.subTest(quantity=quantity), self.assertRaises(CostError): count(Pool(1, 0), quantity)
        for value in (None, True, 0, 1.0, '1', '-1.00', 'NaN', '1.001'):
            with self.subTest(value=value), self.assertRaises(CostError): count(Pool(1, 0), 2, gain_value=value)
        with self.assertRaises(CostError): count(Pool(1, MAX_CENTS), 2, gain_value='0.01')
        with self.assertRaises(CostError): count(None, 1, gain_value='0.00')

    def test_count_correction_rejects_current_drift_and_inconsistent_source(self):
        saved = count(opening(3, '100.00'), 2)
        for pool in (opening(2, '66.66'), opening(3, '66.67'), None):
            with self.subTest(pool=pool), self.assertRaises(CostError): reverse_count(pool, original=saved)
        for forged in (None, Count(opening(3, '100.00'), opening(2, '60.00')),
                       Count(opening(3, '100.00'), opening(3, '99.00')),
                       Count(opening(3, '100.00'), opening(4, '99.00'))):
            with self.subTest(forged=forged), self.assertRaises(CostError):
                reverse_count(forged.after if forged else Pool(0, 0), original=forged)

    def test_small_pool_transfer_and_count_conservation(self):
        for quantity in range(1, 8):
            for value in range(20):
                pool = Pool(quantity, value)
                for take in range(1, quantity + 1):
                    saved = transfer(pool, Pool(2, 7), take)
                    self.assertEqual(saved.issued.after.cents + saved.destination_after.cents, value + 7)
                    self.assertEqual(reverse_transfer(saved.issued.after, saved.destination_after, original=saved), (pool, Pool(2, 7)))
                    counted = count(pool, quantity - take)
                    self.assertEqual(-counted.value_delta, saved.issued.cents)
                    self.assertEqual(reverse_count(counted.after, original=counted), pool)

    def test_arithmetic_independent_of_decimal_context(self):
        with localcontext() as context:
            context.prec = 2
            moved = transfer(opening(3, '100.00'), opening(2, '10.00'), 1)
            self.assertEqual(moved.destination_after.value, '43.33')
            self.assertEqual(count(moved.destination_after, 4, gain_value='0.01').after.value, '43.34')
