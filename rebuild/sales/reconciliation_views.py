from django.core.exceptions import ValidationError
from django.views.decorators.http import require_GET
from workspace.views import secured, page
from .reconciliation import shift_reconciliation


def _links(request, rows, key):
    def url(number):
        params=request.GET.copy(); params[key]=number
        return '?'+params.urlencode()
    return dict(page=rows,previous=url(rows.previous_page_number()) if rows.has_previous() else None,
                next=url(rows.next_page_number()) if rows.has_next() else None)


@require_GET
@secured()
def reconciliation(request, shift_id):
    try:
        report=shift_reconciliation(request.user.pk,shift_id=shift_id,page=request.GET.get('page'),
            events_page=request.GET.get('events_page'),other_page=request.GET.get('other_page'))
    except ValidationError:
        return page(request,'sales/reconciliation.html',title='مطابقة الصندوق',active_page='shifts',report=None,status=409)
    return page(request,'sales/reconciliation.html',title='مطابقة الصندوق',active_page='shifts',report=report,
        movements_paging=_links(request,report['movements'],'page'),history_paging=_links(request,report['history'],'events_page'),
        other_paging=_links(request,report['ledger']['other_entries'],'other_page') if report['ledger'] else None)
