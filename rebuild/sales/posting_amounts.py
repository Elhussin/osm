"""Shared exact journal projection; no database access or posting authority."""
from decimal import Decimal,localcontext
from django.core.exceptions import ValidationError
from finance.journal_money import normalize_lines


def posting_lines(totals,codes):
    lines=[]
    def line(role,side,value):
        if value:
            lines.append(dict(account_code=codes[role],debit=format(value if side=='debit' else 0,'.2f'),credit=format(value if side=='credit' else 0,'.2f')))
    with localcontext() as context:
        context.prec=50
        line('receivable','debit',Decimal(totals['payable']))
        line('revenue','credit',Decimal(totals['net']))
        line('vat_payable','credit',Decimal(totals['vat']))
        rounding=Decimal(totals['payable_rounding'])
        line('rounding','credit' if rounding>0 else 'debit',abs(rounding))
        lines,debit,credit=normalize_lines(lines)
    if debit!=credit:raise ValidationError('القيد المقترح غير متوازن.')
    return lines,debit,credit
