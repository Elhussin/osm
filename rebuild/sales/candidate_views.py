"""Read-only, bounded diagnostics for currently accessible test work."""
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.views.decorators.http import require_http_methods
from access.authorization import require
from access.services import lock_access
from finance.services import latest_profile
from workspace.views import secured, page
from .invoices import invoices_for
from .fiscal_xml import snapshot_digest
from .models import FiscalGenerationReservation, FiscalArtifactCandidate, FiscalArtifactProof, FiscalArtifactValidation, InvoiceReversal
from .candidate_readiness import candidate_readiness_for


LOCAL_LABELS={'missing':'لا يوجد دليل محلي','current':'دليل محلي لجلسة العمل الحالية','historical':'دليل محلي محفوظ قبل الاستئناف'}
SDK_LABELS={'not_run':'لا يوجد فحص محفوظ','passed':'اجتاز الفحص المحلي','failed':'لم يجتز الفحص المحلي','blocked':'تعذّر تشغيل الفحص'}
ACTIONS={'record_local_evidence':'يلزم فحص الملف وتسجيل دليل محلي لجلسة العمل الحالية.',
    'run_sdk_diagnostic':'يلزم استكمال الفحص التشخيصي لجلسة العمل الحالية.',
    'review_sdk_failure':'راجع سبب عدم اجتياز الفحص المحلي مع المسؤول المختص.',
    'restore_sdk_verifier':'يلزم إعادة تهيئة أداة الفحص لدى المسؤول المختص.',
    'review_external_gates':'يلزم استكمال التحقق الرسمي والثقة في الشهادة ودورة الحفظ النهائي.'}


def _scope(actor,invoice_id):
    require(actor,'provider.configure')
    invoice=get_object_or_404(invoices_for(actor),pk=invoice_id)
    require(actor,'invoice.confirm',[invoice.branch_id])
    profile=latest_profile()
    if profile is None or InvoiceReversal.objects.filter(invoice=invoice).exists() or snapshot_digest(invoice.snapshot)!=invoice.snapshot_digest:
        return invoice,FiscalGenerationReservation.objects.none()
    rows=FiscalGenerationReservation.objects.filter(preparation__invoice=invoice,preparation__source_digest=invoice.snapshot_digest,
        preparation__abandonment__isnull=True,egs_preparation__deployment_scope='test',egs_preparation__fiscal_profile=profile)
    return invoice,rows


def _paged(query,number):
    result=Paginator(query,10).get_page(number)
    # Materialize redacted rows before releasing the access fence.
    result.object_list=list(result.object_list)
    return result


@require_http_methods(['GET'])
@secured()
@transaction.atomic
def candidate_list(request,invoice_id):
    lock_access()
    invoice,reservations=_scope(request.user.pk,invoice_id)
    rows=FiscalArtifactCandidate.objects.filter(generation_hash__generation_input__reservation__in=reservations).order_by('-created_at','-id').values(
        'id','created_at',reservation_id=F('generation_hash__generation_input__reservation_id'))
    candidates=_paged(rows,request.GET.get('page'))
    return page(request,'sales/candidates.html',title='ملفات الفحص التشخيصي',active_page='billing',invoice_id=invoice.pk,
        invoice_number=invoice.display_number,candidates=candidates)


@require_http_methods(['GET'])
@secured()
@transaction.atomic
def candidate_detail(request,invoice_id,reservation_id,candidate_id):
    lock_access()
    invoice,reservations=_scope(request.user.pk,invoice_id)
    reservation=get_object_or_404(reservations,pk=reservation_id)
    claim=reservation.claims.order_by('-version').first()
    if claim is None:raise PermissionDenied
    try:
        summary=candidate_readiness_for(request.user.pk,reservation_id=reservation.pk,claim_id=claim.pk,candidate_id=candidate_id)
    except ValidationError:
        return page(request,'sales/candidate_unavailable.html',title='تعذّر عرض الجاهزية',active_page='billing',status=409,invoice_id=invoice.pk)
    proofs=_paged(FiscalArtifactProof.objects.filter(candidate_id=candidate_id).order_by('-created_at','-id').values('id','created_at','recorded_claim_id'),request.GET.get('local_page'))
    sdk=_paged(FiscalArtifactValidation.objects.filter(candidate_id=candidate_id).order_by('-created_at','-id').values('id','created_at','recorded_claim_id',status=F('report__status')),request.GET.get('sdk_page'))
    for row in proofs:row['current']=row.pop('recorded_claim_id')==claim.pk
    for row in sdk:
        row['current']=row.pop('recorded_claim_id')==claim.pk
        row['label']=SDK_LABELS.get(row.pop('status'),'نتيجة غير معروفة')
    return page(request,'sales/candidate.html',title='جاهزية الملف التشخيصي',active_page='billing',invoice_id=invoice.pk,
        invoice_number=invoice.display_number,summary=summary,local_label=LOCAL_LABELS[summary.local_evidence_state],
        sdk_label=SDK_LABELS[summary.sdk_diagnostic_status],next_action=ACTIONS[summary.next_action],proofs=proofs,sdk=sdk)
