import uuid
from django import forms
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.shortcuts import redirect
from django.views.decorators.http import require_GET,require_POST
from access.authorization import allowed,require
from workspace.forms import StyledForm
from workspace.views import secured,page
from .invoices import post_invoice,reverse_invoice,invoice_detail


class InvoiceActionForm(StyledForm):
    reason=forms.CharField(label='سبب العملية المحاسبية',max_length=300)
    operation_key=forms.UUIDField(widget=forms.HiddenInput)


@require_GET
@secured()
def detail(request,branch_id,customer_id,invoice_id):
    data=invoice_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id)
    shipping={}
    if all(allowed(request.user.pk,a,[branch_id]) for a in ('trade_delivery.read','catalog.read','stock.read','cost.read','ledger.read')):
        from .models import TradeDelivery
        shipping['deliveries']=list(TradeDelivery.objects.filter(invoice_id=invoice_id,reverses__isnull=True).select_related('correction').order_by('-created_at')[:20])
        if not data['correction'] and all(allowed(request.user.pk,a,[branch_id]) for a in ('trade_delivery.record','stock.reserve','stock.issue','ledger.post')):
            from .deliveries import review_delivery
            try:shipping['delivery_lines']=review_delivery(request.user.pk,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id)['lines']
            except ValidationError as exc:shipping['delivery_error']='؛ '.join(exc.messages)
    return page(request,'wholesale/invoice.html',title='فاتورة جملة محاسبية',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,**shipping,
        can_reverse=allowed(request.user.pk,'trade_invoice.reverse',[branch_id]) and allowed(request.user.pk,'ledger.post',[branch_id]) and data['collected_amount']==0 and not data['has_deliveries'],
        can_refund=allowed(request.user.pk,'trade_refund.record',[branch_id]) and allowed(request.user.pk,'ledger.post',[branch_id]) and data['customer_credit']>0 and not data['correction'],
        can_collect=allowed(request.user.pk,'trade_collection.record',[branch_id]) and allowed(request.user.pk,'ledger.post',[branch_id]) and data['open_amount']>0 and not data['correction'],
        form=InvoiceActionForm(initial=dict(operation_key=uuid.uuid4())),**data)


@require_POST
@secured()
def post(request,branch_id,customer_id,order_id):
    require(request.user.pk,'trade_invoice.post',[branch_id])
    form=InvoiceActionForm(request.POST)
    if form.is_valid():
        try:result=post_invoice(request.user.pk,branch_id=branch_id,customer_id=customer_id,order_id=order_id,**form.cleaned_data)
        except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
        except IntegrityError:form.add_error(None,'تغير مصدر الفاتورة أو الائتمان؛ حدّث الصفحة وراجع البيانات.')
        else:return redirect('trade-invoice',branch_id=branch_id,customer_id=customer_id,invoice_id=result.pk)
    return page(request,'wholesale/invoice_review.html',title='مراجعة فاتورة الجملة الآجلة',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,order_id=order_id,
        error='؛ '.join(str(e) for errors in form.errors.values() for e in errors),status=422)


@require_POST
@secured()
def reverse(request,branch_id,customer_id,invoice_id):
    require(request.user.pk,'trade_invoice.reverse',[branch_id])
    data=invoice_detail(request.user.pk,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id)
    form=InvoiceActionForm(request.POST)
    if form.is_valid():
        try:reverse_invoice(request.user.pk,branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id,**form.cleaned_data)
        except ValidationError as exc:form.add_error(None,'؛ '.join(exc.messages))
        except IntegrityError:form.add_error(None,'تغير مصدر التصحيح؛ حدّث الصفحة وراجع البيانات.')
        else:return redirect('trade-invoice',branch_id=branch_id,customer_id=customer_id,invoice_id=invoice_id)
    return page(request,'wholesale/invoice.html',title='فاتورة جملة محاسبية',active_page='trade_customers',branch_id=branch_id,customer_id=customer_id,form=form,can_reverse=data['collected_amount']==0 and not data['has_deliveries'],status=422,**data)
