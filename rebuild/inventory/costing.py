"""Pure moving weighted-average arithmetic, never posting or authorization.

Callers must load authorized, current stock/cost and persisted return sources.
Values are explicit canonical SAR totals; display averages are not ledger values.
"""
from dataclasses import dataclass
import re

MAX_QUANTITY = 9223372036854775807
MAX_CENTS = 999999999999999999


class CostError(ValueError):
    pass


def _quantity(value, *, zero=False):
    if type(value) is not int or not (0 if zero else 1) <= value <= MAX_QUANTITY:
        raise CostError('invalid quantity')
    return value


def cents(value):
    if not isinstance(value, str) or not re.fullmatch(r'(0|[1-9][0-9]{0,15})\.[0-9]{2}', value):
        raise CostError('explicit canonical SAR total required')
    whole, fraction = value.split('.')
    return int(whole) * 100 + int(fraction)


def money(value):
    if type(value) is not int or not 0 <= value <= MAX_CENTS:
        raise CostError('value outside capacity')
    return f'{value // 100}.{value % 100:02d}'


def _rounded(numerator, denominator):
    # Nonnegative rational HALF_UP, independent of Decimal context or float.
    return (2 * numerator + denominator) // (2 * denominator)


@dataclass(frozen=True)
class Pool:
    quantity: int
    cents: int

    def __post_init__(self):
        _quantity(self.quantity, zero=True)
        money(self.cents)
        if self.quantity == 0 and self.cents != 0:
            raise CostError('empty pool cannot retain value')

    @property
    def value(self):
        return money(self.cents)


def _pool(pool):
    if not isinstance(pool, Pool):
        raise CostError('validated pool required')
    return pool


@dataclass(frozen=True)
class Issue:
    before: Pool
    after: Pool
    quantity: int
    cents: int

    @property
    def value(self):
        return money(self.cents)


def opening(quantity, value):
    return Pool(_quantity(quantity, zero=True), cents(value))


def receive(pool, quantity, value):
    pool = _pool(pool)
    return Pool(pool.quantity + _quantity(quantity), pool.cents + cents(value))


def issue(pool, quantity):
    pool = _pool(pool)
    quantity = _quantity(quantity)
    if quantity > pool.quantity:
        raise CostError('insufficient quantity')
    value = _rounded(pool.cents * quantity, pool.quantity)
    return Issue(pool, Pool(pool.quantity - quantity, pool.cents - value), quantity, value)


def returned_value(*, source_quantity, source_value, quantity, previously_returned=0):
    """Prefix allocation of saved original issue cost, not current average."""
    source_quantity = _quantity(source_quantity)
    value = cents(source_value)
    quantity = _quantity(quantity)
    previously_returned = _quantity(previously_returned, zero=True)
    if previously_returned + quantity > source_quantity:
        raise CostError('return exceeds source')
    end = _rounded(value * (previously_returned + quantity), source_quantity)
    start = _rounded(value * previously_returned, source_quantity)
    return money(end - start)


def restore(pool, *, source_quantity, source_value, quantity, previously_returned=0):
    value = returned_value(source_quantity=source_quantity, source_value=source_value,
                           quantity=quantity, previously_returned=previously_returned)
    return receive(pool, quantity, value)


def reverse_restoration(pool, *, quantity, value):
    """Remove saved return quantity/value exactly; never revalue remaining stock."""
    pool = _pool(pool)
    quantity = _quantity(quantity)
    value = cents(value)
    if quantity > pool.quantity or value > pool.cents:
        raise CostError('original return cost/quantity unavailable')
    return Pool(pool.quantity - quantity, pool.cents - value)


def average_display(pool):
    pool = _pool(pool)
    if pool.quantity == 0:
        return None
    scaled = _rounded(pool.cents * 10000, pool.quantity)
    return f'{scaled // 1000000}.{scaled % 1000000:06d}'
