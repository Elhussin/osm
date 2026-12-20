"""Pure operating-cost transitions; no stock selection, authority or posting.

Callers must bind saved results to authorized persisted sources and lock current
pool/physical versions. A correction consumes its source once in that transaction.
"""
from dataclasses import dataclass

from .costing import CostError, Issue, Pool, MAX_QUANTITY, issue, receive, reverse_restoration


@dataclass(frozen=True)
class Transfer:
    issued: Issue
    destination_before: Pool
    destination_after: Pool

    def __post_init__(self):
        if type(self.issued) is not Issue or self.issued != issue(self.issued.before, self.issued.quantity):
            raise CostError('saved transfer issue is inconsistent')
        if self.destination_after != receive(self.destination_before, self.issued.quantity, self.issued.value):
            raise CostError('transfer must conserve exact issue value')


def transfer(source, destination, quantity):
    """Destination receives the exact source issue cost, never its own average."""
    outgoing = issue(source, quantity)
    return Transfer(outgoing, destination, receive(destination, quantity, outgoing.value))


def reverse_transfer(source, destination, *, original):
    """Restore saved cost to origin; remove that cost from destination exactly.

    Does not prove identity, unconsumed source, reservation or period eligibility.
    Insufficient cost/quantity or stranded value fails without a variance fallback.
    """
    if type(original) is not Transfer:
        raise CostError('saved transfer required')
    # Validate the complete source facts as well as the exact correction value.
    original.__post_init__()
    incoming = receive(source, original.issued.quantity, original.issued.value)
    outgoing = reverse_restoration(destination, quantity=original.issued.quantity, value=original.issued.value)
    return incoming, outgoing


@dataclass(frozen=True)
class Count:
    before: Pool
    after: Pool

    @property
    def quantity_delta(self):
        return self.after.quantity - self.before.quantity

    @property
    def value_delta(self):
        return self.after.cents - self.before.cents


def count(pool, counted_quantity, *, gain_value=None):
    """Loss uses current average; found stock needs an explicit total cost.

    Zero gain value is explicit, never inferred. Its approval/reason and account
    mapping belong to the future persisted adapter. No-change cannot revalue.
    """
    if type(pool) is not Pool or type(counted_quantity) is not int or not 0 <= counted_quantity <= MAX_QUANTITY:
        raise CostError('validated pool and nonnegative counted quantity required')
    delta = counted_quantity - pool.quantity
    if delta > 0:
        return Count(pool, receive(pool, delta, gain_value))
    if gain_value is not None:
        raise CostError('acquisition value only applies to found stock')
    return Count(pool, issue(pool, -delta).after if delta else pool)


def reverse_count(pool, *, original):
    """Count correction requires its unchanged post-count quantity/value.

    The adapter must additionally compare saved pool and physical versions:
    equal quantities/values alone cannot detect intervening round trips.
    """
    if type(original) is not Count or type(original.before) is not Pool or type(original.after) is not Pool:
        raise CostError('saved count required')
    if original.quantity_delta < 0 and original.after != issue(original.before, -original.quantity_delta).after:
        raise CostError('saved count loss is inconsistent')
    if original.quantity_delta == 0 and original.before != original.after:
        raise CostError('count cannot revalue unchanged quantity')
    if original.quantity_delta > 0 and original.value_delta < 0:
        raise CostError('found stock cannot subtract value')
    if pool != original.after:
        raise CostError('count changed; a new count is required')
    return original.before
