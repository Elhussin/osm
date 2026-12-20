import uuid
from datetime import timedelta
from django.utils import timezone
from finance.setup_services import create_account,create_period
from sales.billing_setup import revise_posting_profile


def configure_posting(owner,branch):
    accounts={}
    for role,code,kind,side in (('receivable','CI-AR','asset','debit'),('revenue','CI-REV','revenue','credit'),('vat_payable','CI-VAT','liability','credit'),('rounding','CI-ROUND','expense','debit')):
        accounts[role]=create_account(owner,code=code,name='Synthetic '+role,kind=kind,normal_side=side,is_group=False,
            operation_key=uuid.uuid4(),reason='Synthetic commercial invoice account').account
    period=create_period(owner,code='CI',name='Synthetic commercial invoice period',starts_on=timezone.localdate(),ends_on=timezone.localdate()+timedelta(days=365),
        operation_key=uuid.uuid4(),reason='Synthetic commercial invoice period').period
    values=dict(branch_id=branch,expected_version=0,valid_from=timezone.localdate(),state='enabled',
        **{role+'_code':a.code for role,a in accounts.items()},operation_key=uuid.uuid4(),reason='Synthetic commercial invoice mapping')
    mapping=revise_posting_profile(owner,**values)
    return accounts,period,mapping,values
