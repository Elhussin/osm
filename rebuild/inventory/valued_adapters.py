"""Unified valued stock and sales domain adapters (ADR0101).

This module exposes the unified adapter facade connecting business workflows
to the underlying valued cost kernels under active sealed CostEpochs.
Generic unvalued public routes continue to stay fenced by PostgreSQL triggers
on valued branches until full cutover acceptance (milestone 6).
"""
import uuid
from decimal import Decimal
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction

from .models import CostEpoch, CostTransfer, CostCount, CostPool, StockBalance
from .delivery_posting import _deliver_valued_sale, _reverse_valued_delivery
from .return_posting import _post_valued_return, _reverse_valued_return
from .reservation_coverage import (
    _reserve_valued_stock,
    _release_valued_stock,
    _cancel_valued_stock,
)
from .issue_posting import _issue_valued_stock, _reverse_valued_issue
from .transfer_posting import _post_valued_transfer, _reverse_valued_transfer
from .count_posting import post_count_cost, reverse_count_cost


def is_branch_valued(branch_id) -> bool:
    """Return True if the specified branch has an active sealed CostEpoch."""
    if not branch_id:
        return False
    return CostEpoch.objects.filter(
        opening__branch_id=branch_id,
        opening__correction__isnull=True,
        sealed=True,
    ).exists()


def deliver_valued_sale(actor_id, *, invoice_id, lines, operation_key, reason):
    """Execute valued sale delivery with COGS and inventory asset journal entries."""
    return _deliver_valued_sale(
        actor_id,
        invoice_id=invoice_id,
        lines=lines,
        operation_key=operation_key,
        reason=reason,
    )


def reverse_valued_delivery(actor_id, *, delivery_id, operation_key, reason):
    """Execute exact saved-cost reversal of a valued delivery."""
    return _reverse_valued_delivery(
        actor_id,
        delivery_id=delivery_id,
        operation_key=operation_key,
        reason=reason,
    )


def post_valued_return(actor_id, *, delivery_id, shift_id, lines, operation_key, reason, expected_version=None):
    """Execute valued sale return with cost restoration from original delivery allocations."""
    return _post_valued_return(
        actor_id,
        delivery_id=delivery_id,
        shift_id=shift_id,
        lines=lines,
        operation_key=operation_key,
        reason=reason,
        expected_version=expected_version,
    )


def reverse_valued_return(actor_id, *, return_id, shift_id, operation_key, reason):
    """Execute exact saved-cost reversal of a valued sale return."""
    return _reverse_valued_return(
        actor_id,
        return_id=return_id,
        shift_id=shift_id,
        operation_key=operation_key,
        reason=reason,
    )


def reserve_valued_stock(actor_id, *, branch_id, variant_id, quantity, operation_key, reason, reference="", position_id=None):
    """Execute quantity-neutral stock reservation linked to CostPool and balance version."""
    return _reserve_valued_stock(
        actor_id,
        branch_id=branch_id,
        variant_id=variant_id,
        quantity=quantity,
        operation_key=operation_key,
        reason=reason,
        reference=reference,
        position_id=position_id,
    )


def release_valued_stock(actor_id, *, reservation_id, quantity, expected_version, operation_key, reason):
    """Execute quantity-neutral release of held stock."""
    return _release_valued_stock(
        actor_id,
        reservation_id=reservation_id,
        quantity=quantity,
        expected_version=expected_version,
        operation_key=operation_key,
        reason=reason,
    )


def cancel_valued_stock(actor_id, *, reservation_id, expected_version, operation_key, reason):
    """Execute quantity-neutral cancellation of remaining held stock."""
    return _cancel_valued_stock(
        actor_id,
        reservation_id=reservation_id,
        expected_version=expected_version,
        operation_key=operation_key,
        reason=reason,
    )


def issue_valued_stock(actor_id, *, branch_id, reservation_id, quantity, expected_version, operation_key, reason):
    """Execute valued standalone issue from reservation consuming current moving average cost."""
    return _issue_valued_stock(
        actor_id,
        branch_id=branch_id,
        reservation_id=reservation_id,
        quantity=quantity,
        expected_version=expected_version,
        operation_key=operation_key,
        reason=reason,
    )


def reverse_valued_issue(actor_id, *, branch_id, reservation_id, issue_id, expected_version, operation_key, reason):
    """Execute exact saved-cost reversal of a standalone issue."""
    return _reverse_valued_issue(
        actor_id,
        branch_id=branch_id,
        reservation_id=reservation_id,
        issue_id=issue_id,
        expected_version=expected_version,
        operation_key=operation_key,
        reason=reason,
    )


def transfer_valued_stock(actor_id, *, source_branch_id, destination_branch_id, variant_id, quantity,
                         expected_source_version, expected_destination_version, operation_key, reason,
                         reference="", position_id=None, expected_position_version=None,
                         expected_destination_position_version=None):
    """Execute paired branch valued transfer with two balanced branch journal entries."""
    return _post_valued_transfer(
        actor_id,
        source_branch_id=source_branch_id,
        destination_branch_id=destination_branch_id,
        variant_id=variant_id,
        quantity=quantity,
        expected_source_version=expected_source_version,
        expected_destination_version=expected_destination_version,
        operation_key=operation_key,
        reason=reason,
        reference=reference,
        position_id=position_id,
        expected_position_version=expected_position_version,
        expected_destination_position_version=expected_destination_position_version,
    )


def reverse_valued_transfer(actor_id, *, operation_id, operation_key, reason,
                            source_branch_id=None, destination_branch_id=None,
                            expected_source_version=None, expected_destination_version=None,
                            reference='', expected_position_version=None, expected_destination_position_version=None):
    """Execute exact saved-cost reversal of a paired branch transfer."""
    if source_branch_id is None or destination_branch_id is None:
        original = CostTransfer.objects.filter(stock_operation_id=operation_id, reverses__isnull=True, sealed=True).first()
        if original:
            if source_branch_id is None:
                source_branch_id = original.destination_id
            if destination_branch_id is None:
                destination_branch_id = original.source_id
            if expected_source_version is None:
                expected_source_version = StockBalance.objects.get(branch_id=source_branch_id, variant_id=original.variant_id).version
            if expected_destination_version is None:
                expected_destination_version = StockBalance.objects.get(branch_id=destination_branch_id, variant_id=original.variant_id).version

    return _reverse_valued_transfer(
        actor_id,
        source_branch_id=source_branch_id,
        destination_branch_id=destination_branch_id,
        operation_id=operation_id,
        expected_source_version=expected_source_version,
        expected_destination_version=expected_destination_version,
        operation_key=operation_key,
        reason=reason,
        reference=reference,
        expected_position_version=expected_position_version,
        expected_destination_position_version=expected_destination_position_version,
    )


def count_valued_stock(actor_id, *, branch_id, variant_id, counted_quantity, expected_balance_version,
                       operation_key, reason, reference="", variance_account_id=None, gain_value=None,
                       gain_reason='', position_id=None, expected_position_version=None,
                       expected_pool_version=None):
    """Execute physical count variance posting (loss, gain with explicit cost, unchanged)."""
    if isinstance(gain_value, Decimal):
        gain_value = format(gain_value, '.2f')

    if expected_pool_version is None:
        pool = CostPool.objects.filter(
            epoch__opening__branch_id=branch_id,
            epoch__opening__correction__isnull=True,
            epoch__sealed=True,
            variant_id=variant_id,
        ).first()
        if pool:
            expected_pool_version = pool.version

    return post_count_cost(
        actor_id,
        branch_id=branch_id,
        variant_id=variant_id,
        counted_quantity=counted_quantity,
        expected_balance_version=expected_balance_version,
        expected_pool_version=expected_pool_version,
        operation_key=operation_key,
        reason=reason,
        reference=reference,
        variance_account_id=variance_account_id,
        gain_value=gain_value,
        gain_reason=gain_reason,
        position_id=position_id,
        expected_position_version=expected_position_version,
    )


def reverse_valued_count(actor_id, *, branch_id, operation_id, expected_balance_version,
                         operation_key, reason, expected_pool_version=None, reference='',
                         expected_position_version=None):
    """Execute exact saved-cost reversal of a physical count variance."""
    if expected_pool_version is None:
        original = CostCount.objects.filter(stock_operation_id=operation_id, branch_id=branch_id, reverses__isnull=True, sealed=True).first()
        if original:
            pool = CostPool.objects.filter(epoch_id=original.epoch_id, variant_id=original.variant_id).first()
            if pool:
                expected_pool_version = pool.version

    return reverse_count_cost(
        actor_id,
        branch_id=branch_id,
        operation_id=operation_id,
        expected_balance_version=expected_balance_version,
        expected_pool_version=expected_pool_version,
        operation_key=operation_key,
        reason=reason,
        reference=reference,
        expected_position_version=expected_position_version,
    )
