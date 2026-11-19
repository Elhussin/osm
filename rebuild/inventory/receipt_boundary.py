"""Legacy receipts have quantity authority, never supplier invoice/cost authority."""
from django.core.exceptions import ValidationError
from django.db import connection
from .models import CostOpening


def require_unvalued_receipt_branch(branch_id):
    """Caller holds AccessLock, authorizes, and checks exact historical replay first."""
    if not connection.in_atomic_block:
        raise RuntimeError('Receipt boundary requires the business transaction.')
    if CostOpening.objects.filter(branch_id=branch_id, reverses__isnull=True, correction__isnull=True).exists():
        raise ValidationError('الاستلام القديم وعكسه غير متاحين أثناء تغطية قيمة المخزون؛ يلزم مسار شراء موثق بالتكلفة. لا تعكس افتتاحًا صحيحًا لتجاوز هذا القيد.')
