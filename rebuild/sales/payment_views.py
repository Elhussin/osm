import uuid
from decimal import Decimal
from django import forms
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_http_methods, require_GET
from access.authorization import allowed, require
from access.services import lock_access
from workspace.forms import StyledForm
from workspace.views import secured, page, listing
from .invoices import invoices_for
from .models import CashShift, CashPayment, CashPaymentReversal, InvoiceReversal
from .payments import payments_for, collect_cash, reverse_cash, outstanding


class ShiftChoice(forms.ModelChoiceField):
    def label_from_instance(self, row):
        return f"{row.register_snapshot['code']} — {row.opened_at:%Y-%m-%d}"


class CashForm(StyledForm):
    shift_id = ShiftChoice(label='وردية الصندوق', queryset=None)
    value = forms.DecimalField(label='المبلغ النقدي (SAR)', max_digits=18, decimal_places=2, min_value=Decimal('0.01'))
    reason = forms.CharField(label='سبب التحصيل', max_length=300)
    operation_key = forms.UUIDField(widget=forms.HiddenInput)

    def __init__(self, *args, actor_id, invoice, payment=None, **kwargs):
        super().__init__(*args, **kwargs)
        if payment:
            del self.fields['value']
            self.fields['reason'].label = 'سبب العكس الكامل'
            self.fields['reason'].widget.attrs['aria-label'] = 'سبب العكس الكامل'
        shifts = CashShift.objects.filter(branch_id=invoice.branch_id)
        if payment:
            shifts = shifts.filter(register_id=payment.shift.register_id)
        eligible = shifts.filter(state='open', custodian_id=actor_id, pending_to__isnull=True,
                                 register__active=True).order_by('-opened_at','id')
        ids = list(eligible.values_list('pk', flat=True)[:50])
        if self.is_bound:
            try:
                key = uuid.UUID(str(self.data.get('operation_key')))
                shift_id = uuid.UUID(str(self.data.get('shift_id')))
            except (ValueError, TypeError, AttributeError):
                pass
            else:
                prior = (CashPaymentReversal.objects.filter(payment=payment) if payment else CashPayment.objects.filter(invoice=invoice))
                if prior.filter(created_by_id=actor_id, operation_key=key, shift_id=shift_id).exists():
                    ids.append(shift_id)
        self.fields['shift_id'].queryset = shifts.filter(pk__in=ids).order_by('-opened_at','id')
        if not payment:
            self.fields['value'].widget.attrs['inputmode'] = 'decimal'


def _attempt(form, operation):
    try:
        return operation()
    except ValidationError as error:
        form.add_error(None, ' '.join(error.messages))
    except IntegrityError:
        form.add_error(None, 'تعذّر إكمال العملية. حدّث الصفحة وراجع الرصيد والوردية.')


def _invoice(actor_id, invoice_id):
    invoice = get_object_or_404(invoices_for(actor_id).select_related('branch'), pk=invoice_id)
    require(actor_id, 'payment.read', [invoice.branch_id])
    return invoice


def _payment(actor_id, payment_id):
    return get_object_or_404(payments_for(actor_id).select_related('invoice','shift'), pk=payment_id)


@require_http_methods(['GET','POST'])
@secured()
def cash_payments(request, invoice_id):
    with transaction.atomic():
        lock_access()
        invoice = _invoice(request.user.pk, invoice_id)
        can_record = allowed(request.user.pk, 'payment.record', [invoice.branch_id])
        if request.method == 'POST' and not can_record:
            raise PermissionDenied
        reversed_invoice = InvoiceReversal.objects.filter(invoice=invoice).exists()
        remaining = Decimal('0.00') if reversed_invoice else outstanding(invoice)
        form = CashForm(request.POST if request.method == 'POST' else None, actor_id=request.user.pk, invoice=invoice,
                        initial={'operation_key':uuid.uuid4(), 'value':remaining}) if can_record else None
        if request.method == 'POST' and form.is_valid():
            values = form.cleaned_data | {'shift_id':form.cleaned_data['shift_id'].pk}
            result = _attempt(form, lambda: collect_cash(request.user.pk, invoice_id=invoice.pk, **values))
            if result:
                return redirect('sales-cash-receipt', payment_id=result.pk)
        rows = payments_for(request.user.pk).filter(invoice=invoice).select_related('shift','reversal').order_by('-created_at','id')
        context = listing(request, rows)
        context['page_obj'].object_list = [dict(id=row.pk, amount=row.amount, at=row.created_at,
            register=row.shift.register_snapshot['code'], reversed=hasattr(row,'reversal')) for row in context['page_obj']]
        show_form = bool(form and remaining > 0 and not reversed_invoice)
        has_shifts = bool(form and form.fields['shift_id'].queryset.exists())
    return page(request, 'sales/cash_payments.html', title='التحصيل النقدي', active_page='billing', invoice=invoice,
                remaining=remaining, reversed_invoice=reversed_invoice, form=form, show_form=show_form, has_shifts=has_shifts,
                status=422 if form and form.errors else 200, **context)


@require_http_methods(['GET','POST'])
@secured()
def cash_reverse(request, payment_id):
    with transaction.atomic():
        lock_access()
        payment = _payment(request.user.pk, payment_id)
        for action in ('payment.record','payment.reverse'):
            require(request.user.pk, action, [payment.invoice.branch_id])
        form = CashForm(request.POST if request.method == 'POST' else None, actor_id=request.user.pk,
                        invoice=payment.invoice, payment=payment, initial={'operation_key':uuid.uuid4()})
        if request.method == 'POST' and form.is_valid():
            values = form.cleaned_data | {'shift_id':form.cleaned_data['shift_id'].pk}
            result = _attempt(form, lambda: reverse_cash(request.user.pk, payment_id=payment.pk, **values))
            if result:
                return redirect('sales-cash-refund-receipt', payment_id=payment.pk)
        reversed_payment = CashPaymentReversal.objects.filter(payment=payment).exists()
        has_shifts = form.fields['shift_id'].queryset.exists()
    return page(request, 'sales/cash_reverse.html', title='عكس التحصيل النقدي', active_page='billing',
                payment_id=payment.pk, invoice_number=payment.invoice.display_number, amount=payment.amount,
                form=form, reversed_payment=reversed_payment, has_shifts=has_shifts, status=422 if form.errors else 200)


@require_GET
@secured()
def cash_receipt(request, payment_id, refund=False):
    with transaction.atomic():
        lock_access()
        payment = _payment(request.user.pk, payment_id)
        reversal = CashPaymentReversal.objects.select_related('shift').filter(payment=payment).first()
        if refund and reversal is None:
            from django.http import Http404
            raise Http404
        source = reversal if refund else payment
        receipt = dict(id=source.pk, at=source.created_at, amount=payment.amount, refund=refund,
            invoice_id=payment.invoice_id, invoice_number=payment.invoice.display_number, payment_id=payment.pk,
            seller=payment.invoice.snapshot['seller']['legal_name'], branch=payment.invoice.snapshot['branch']['name'],
            register=source.shift.register_snapshot['code'], reversed=bool(reversal),
            can_reverse=not reversal and all(allowed(request.user.pk, code, [payment.invoice.branch_id]) for code in ('payment.record','payment.reverse')))
        entry_id = None
        if allowed(request.user.pk,'ledger.read',[payment.invoice.branch_id]):
            entry_id = source.entry_id if refund else payment.posted_entry.pk
    return page(request,'sales/cash_receipt.html',title='سند رد نقدي' if refund else 'سند قبض نقدي',
                active_page='billing',receipt=receipt,entry_id=entry_id)
