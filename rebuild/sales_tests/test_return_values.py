from copy import deepcopy
from decimal import localcontext
from django.test import SimpleTestCase
from sales.return_values import value_return,line_values,cents,money,ReturnValueError,_allocate


def quote(nets=('1.00',),vat='0.15',rounding='0.00',quantities=None):
    ns=[cents(n) for n in nets];v=cents(vat);r=cents(rounding,signed=True)
    vs=_allocate(v,ns);rs=_allocate(abs(r),[n+t for n,t in zip(ns,vs)])
    cash=[money(n+t+(a if r>=0 else -a)) for n,t,a in zip(ns,vs,rs)]
    return dict(rows=[dict(quantity=q,taxable_net=n,requested_gross=c,line_vat='9.99',tax={'category':'S','rate':'15.00'})
        for n,q,c in zip(nets,quantities or [1]*len(ns),cash)],vat_breakdown=[dict(category='S',rate='15.00',taxable=money(sum(ns)),tax=vat)],
        totals=dict(net=money(sum(ns)),vat=vat,tax_inclusive=money(sum(ns)+v),payable_rounding=rounding,payable=money(sum(ns)+v+r)))


class ReturnValueTests(SimpleTestCase):
    def test_discounted_group_tax_used_instead_of_pre_discount_line_tax(self):
        q=quote(('1.00','2.00'),vat='0.45')
        result=value_return(q,[dict(position=1,quantity=1)],paid='3.45')
        self.assertEqual(result['totals'],dict(net='1.00',vat='0.15',rounding='0.00',credit='1.15'))
        self.assertEqual(result['cash_refundable'],'1.15')

    def test_group_largest_remainders_tie_and_multiple_categories(self):
        q=quote(('0.01','0.01','0.01'),vat='0.01')
        self.assertEqual([r['vat'] for r in line_values(q)],[1,0,0])
        q['rows'][2]['tax']={'category':'Z','rate':'0.00'}
        q['vat_breakdown']=[dict(category='S',rate='15.00',taxable='0.02',tax='0.01'),dict(category='Z',rate='0.00',taxable='0.01',tax='0.00')]
        result=value_return(q,[dict(position=i,quantity=1) for i in (1,2,3)],paid='0.04')
        self.assertEqual(result['totals']['credit'],'0.04')

    def test_signed_rounding_and_full_partition_closure_at_low_precision(self):
        for rounding in ('-0.01','0.00','0.01'):
            q=quote(('1.00',),vat='0.15',rounding=rounding,quantities=[3])
            total={k:0 for k in ('net','vat','rounding','credit')}
            with localcontext() as ctx:
                ctx.prec=2
                for before in range(3):
                    row=value_return(q,[dict(position=1,quantity=1)],consumed={1:before},paid=q['totals']['payable'])
                    for k in total:total[k]+=cents(row['totals'][k],signed=k=='rounding')
            self.assertEqual(total,dict(net=100,vat=15,rounding=cents(rounding,signed=True),credit=cents(q['totals']['payable'])))

    def test_payment_refunds_reduce_customer_cash_credit_and_show_receivable(self):
        q=quote(('100.00',),vat='15.00',quantities=[2])
        selection=[dict(position=1,quantity=1)]
        first=value_return(q,selection,paid='30.00')
        self.assertEqual((first['totals']['credit'],first['cash_refundable'],first['receivable_after']),('57.50','0.00','27.50'))
        prior=value_return(q,selection,consumed={1:1},paid='57.50')
        self.assertEqual((prior['cash_refundable'],prior['receivable_after']),('57.50','0.00'))

    def test_zero_value_row_and_nonregistered_source(self):
        q=quote(('0.00','1.00'),vat='0.00');q['vat_breakdown']=[]
        result=value_return(q,[dict(position=1,quantity=1)],paid='1.00')
        self.assertEqual(result['totals']['credit'],'0.00')

    def test_invalid_quantities_positions_and_prior_state_rejected(self):
        q=quote()
        for selection in ([],[dict(position=0,quantity=1)],[dict(position=1,quantity=True)],
            [dict(position=1,quantity=2)],[dict(position=1,quantity=1)]*2,[dict(position=1,quantity=1,price='1')]):
            with self.assertRaises(ReturnValueError):value_return(q,selection,paid='1.15')
        for prior in ({1:2},{2:0},{1:-1},{1:True}):
            with self.assertRaises(ReturnValueError):value_return(q,[dict(position=1,quantity=1)],consumed=prior,paid='1.15')

    def test_source_total_tax_group_rounding_and_payment_corruption_rejected(self):
        for mutate in (lambda q:q['totals'].update(net='2.00'),lambda q:q['vat_breakdown'][0].update(taxable='2.00'),
            lambda q:q['vat_breakdown'].append(q['vat_breakdown'][0]),lambda q:q['totals'].update(payable_rounding='0.02')):
            q=quote();mutate(q)
            with self.assertRaises(ReturnValueError):line_values(q)
        with self.assertRaises(ReturnValueError):value_return(quote(),[dict(position=1,quantity=1)],paid='1.16')

    def test_large_exact_values_and_fractional_money_rejected(self):
        q=quote(('999999999999999.00',),vat='0.00',quantities=[1000000])
        with localcontext() as ctx:
            ctx.prec=2
            result=value_return(q,[dict(position=1,quantity=1000000)],paid='999999999999999.00')
        self.assertEqual(result['totals']['credit'],'999999999999999.00')
        for value in ('1.001','1','NaN','1e2',True,1.0):
            with self.assertRaises(ReturnValueError):cents(value)

    def test_each_line_preserves_paid_gross_when_group_tax_and_rounding_compensate(self):
        q=quote(('0.03','0.03'),vat='0.01',rounding='0.01')
        q['rows'][0]['requested_gross']='0.04';q['rows'][1]['requested_gross']='0.04'
        first=value_return(q,[dict(position=1,quantity=1)],paid='0.08')
        second=value_return(q,[dict(position=2,quantity=1)],consumed={1:1},paid='0.04')
        self.assertEqual((first['totals']['credit'],second['totals']['credit']),('0.04','0.04'))
        self.assertEqual((first['totals']['rounding'],second['totals']['rounding']),('0.00','0.01'))
