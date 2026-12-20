"""Typed commercial quotes; no medical identity or credit approval authority."""
from django.core.exceptions import PermissionDenied,ValidationError
from django.db import models,transaction
from django.db.models import Q
from django.utils import timezone
from access.authorization import require,allowed
from access.services import lock_access
from catalog.models import PriceRule,Variant
from catalog.services import quantity,_choose_rule,_price_snapshot
from .services import customer_detail


@transaction.atomic
def price_workspace(actor,*,branch_id,customer_id):
    lock_access()
    profile=customer_detail(actor,branch_id=branch_id,customer_id=customer_id)
    require(actor,'catalog.read');require(actor,'invoice.read',[branch_id])
    rules=[]
    manage=allowed(actor,'catalog.manage',[branch_id])
    if manage:
        rules=list(PriceRule.objects.filter(trade_customer_id=customer_id,branch_id=branch_id)
            .select_related('variant','variant__product').order_by('-active','-valid_from','id')[:100])
    return dict(profile=profile,rules=rules,can_manage=manage)


@transaction.atomic
def quote_trade_price(actor,*,branch_id,customer_id,variant_id,count=1,as_of=None):
    lock_access()
    profile=customer_detail(actor,branch_id=branch_id,customer_id=customer_id)
    require(actor,'catalog.read');require(actor,'invoice.read',[branch_id])
    if not profile['data']['active']:raise ValidationError('العميل التجاري معطل.')
    count=quantity(count)
    day=models.DateField().to_python(as_of) if as_of else timezone.localdate()
    variant=Variant.objects.select_related('product').get(pk=variant_id,active=True,product__active=True)
    rows=list(PriceRule.objects.filter(variant=variant,active=True,channel='wholesale',customer__isnull=True,
        min_quantity__lte=count,valid_from__lte=day)
        .filter(Q(valid_until__isnull=True)|Q(valid_until__gte=day))
        .filter(Q(branch__isnull=True)|Q(branch_id=branch_id))
        .filter(Q(trade_customer__isnull=True)|Q(trade_customer_id=customer_id)))
    result=_price_snapshot(variant,_choose_rule(rows),branch_id=branch_id,channel='wholesale',count=count,day=day)
    return result|dict(trade_customer_id=str(profile['id']),trade_customer_version=profile['version'])


@transaction.atomic
def disable_trade_rule(actor,*,branch_id,customer_id,rule_id):
    lock_access()
    require(actor,'catalog.manage',[branch_id])
    customer_detail(actor,branch_id=branch_id,customer_id=customer_id)
    if not PriceRule.objects.filter(pk=rule_id,trade_customer_id=customer_id,branch_id=branch_id).exists():
        raise PermissionDenied
    from catalog.services import disable_price_rule
    disable_price_rule(actor,rule_id=rule_id)
