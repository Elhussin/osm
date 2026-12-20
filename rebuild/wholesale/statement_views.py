from urllib.parse import urlencode
from django.core.exceptions import ValidationError
from django.views.decorators.http import require_GET
from workspace.views import secured,page
from .statements import invoice_statement


@require_GET
@secured()
def statement(request,branch_id,customer_id):
    filters={key:request.GET.get(key,default) for key,default in (('state','active'),('settlement',''),('due',''))}
    try:data=invoice_statement(request.user.pk,branch_id=branch_id,customer_id=customer_id,page=request.GET.get('page',1),**filters)
    except ValidationError as exc:
        return page(request,'wholesale/statement.html',title='مستحقات عميل الجملة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,error='؛ '.join(exc.messages),status=422)
    return page(request,'wholesale/statement.html',title='مستحقات عميل الجملة',active_page='trade_customers',filter_query=urlencode(filters),**data)
