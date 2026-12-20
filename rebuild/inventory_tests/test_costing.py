from dataclasses import FrozenInstanceError
from decimal import Decimal,localcontext
import unittest
from inventory.costing import (CostError,Pool,MAX_CENTS,MAX_QUANTITY,opening,receive,issue,
                               returned_value,restore,reverse_restoration,average_display,cents,money)


class MovingAverageCostTests(unittest.TestCase):
    def test_explicit_opening_receipt_reweights_total_not_selling_price(self):
        pool=opening(2,'10.00')
        received=receive(pool,1,'11.00')
        self.assertEqual((received.quantity,received.value,average_display(received)),(3,'21.00','7.000000'))
        self.assertEqual((pool.quantity,pool.value),(2,'10.00'))
        with self.assertRaises(FrozenInstanceError):pool.cents=0

    def test_issue_sequence_carries_halalah_residual_and_exhausts_value(self):
        pool=opening(3,'100.00');costs=[]
        for _ in range(3):
            result=issue(pool,1);costs.append(result.value);pool=result.after
        self.assertEqual(costs,['33.33','33.34','33.33'])
        self.assertEqual((pool.quantity,pool.value,average_display(pool)),(0,'0.00',None))

    def test_saved_return_cost_does_not_follow_later_average(self):
        original=issue(opening(3,'21.00'),1)
        changed=receive(original.after,1,'100.00')
        self.assertEqual(average_display(changed),'38.000000')
        restored=restore(changed,source_quantity=original.quantity,source_value=original.value,quantity=1)
        self.assertEqual((restored.quantity,restored.value),(4,'121.00'))
        self.assertEqual(reverse_restoration(restored,quantity=1,value=original.value),changed)

    def test_partial_source_returns_use_cumulative_original_cost(self):
        first=returned_value(source_quantity=2,source_value='66.67',quantity=1)
        second=returned_value(source_quantity=2,source_value='66.67',quantity=1,previously_returned=1)
        self.assertEqual((first,second),('33.34','33.33'))
        with self.assertRaises(CostError):
            returned_value(source_quantity=2,source_value='66.67',quantity=1,previously_returned=2)

    def test_value_carry_between_pools_does_not_create_global_cost(self):
        source=opening(3,'10.00');target=opening(1,'2.00')
        moved=issue(source,2);target=receive(target,moved.quantity,moved.value)
        self.assertEqual((moved.after.value,target.value),('3.33','8.67'))
        self.assertEqual(moved.after.quantity+target.quantity,4)
        self.assertEqual(moved.after.cents+target.cents,1200)

    def test_empty_and_explicit_zero_are_distinct_from_missing_value(self):
        self.assertEqual(opening(0,'0.00'),Pool(0,0))
        result=issue(opening(2,'0.00'),2)
        self.assertEqual(result.after,Pool(0,0))
        for quantity,value in ((1,None),(1,''),(0,'0.01')):
            with self.assertRaises(CostError):opening(quantity,value)
        with self.assertRaises(CostError):issue(Pool(0,0),1)

    def test_strict_quantities_values_and_pool_capacity(self):
        for quantity in (True,False,1.0,'1',Decimal('1'),-1,MAX_QUANTITY+1):
            with self.assertRaises(CostError):opening(quantity,'1.00')
        for value in (None,True,1,1.0,Decimal('1.00'),'1','1.0','1.001','-0.00','-1.00',
                      '01.00','1e2','NaN','Infinity',' 1.00','١.٠٠','10000000000000000.00'):
            with self.assertRaises(CostError):opening(1,value)
        with self.assertRaises(CostError):receive(Pool(MAX_QUANTITY,0),1,'0.00')
        with self.assertRaises(CostError):receive(Pool(1,MAX_CENTS),1,'0.01')
        for quantity in (0,-1,True,2):
            with self.assertRaises(CostError):issue(opening(1,'1.00'),quantity)
        with self.assertRaises(CostError):Pool(1,True)
        with self.assertRaises(CostError):receive(None,1,'1.00')

    def test_exact_return_correction_refuses_unavailable_or_stranded_value(self):
        for pool,quantity,value in ((opening(1,'1.00'),2,'1.00'),(opening(2,'1.00'),1,'1.01'),
                                    (opening(1,'1.01'),1,'1.00')):
            with self.assertRaises(CostError):reverse_restoration(pool,quantity=quantity,value=value)
        self.assertEqual(reverse_restoration(opening(1,'1.00'),quantity=1,value='1.00'),Pool(0,0))

    def test_arithmetic_and_display_ignore_decimal_context_and_display_is_not_total(self):
        with localcontext() as context:
            context.prec=2
            pool=opening(MAX_QUANTITY,money(MAX_CENTS));last=issue(pool,MAX_QUANTITY)
            self.assertEqual(last.cents,MAX_CENTS)
            self.assertEqual(last.after,Pool(0,0))
            self.assertEqual(average_display(opening(3,'0.01')),'0.003333')
            self.assertEqual(issue(opening(3,'0.01'),3).value,'0.01')

    def test_exhaustive_issue_and_return_conservation_for_small_pools(self):
        for quantity in range(1,21):
            for value in range(51):
                pool=Pool(quantity,value);issued=0
                while pool.quantity:
                    part=issue(pool,1);issued+=part.cents;pool=part.after
                self.assertEqual((issued,pool),(value,Pool(0,0)))
                returned=sum(cents(returned_value(source_quantity=quantity,source_value=money(value),
                    quantity=1,previously_returned=n)) for n in range(quantity))
                self.assertEqual(returned,value)
