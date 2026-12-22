from .models import OrderStatus

# The only allowed status changes. Anything else is rejected with 409.
TRANSITIONS: dict[str, frozenset[str]] = {
    OrderStatus.PENDING: frozenset({OrderStatus.PAID, OrderStatus.CANCELLED}),
    OrderStatus.PAID: frozenset({OrderStatus.SHIPPED, OrderStatus.REFUNDED}),
    OrderStatus.SHIPPED: frozenset({OrderStatus.DELIVERED}),
    OrderStatus.DELIVERED: frozenset(),
    OrderStatus.CANCELLED: frozenset(),
    OrderStatus.REFUNDED: frozenset(),
}

# Statuses after which the reserved goods go back to the shelf.
RELEASES_STOCK = frozenset({OrderStatus.CANCELLED, OrderStatus.REFUNDED})

# Statuses staff set by hand. PAID and REFUNDED are set only by payments.
STAFF_TARGETS = (OrderStatus.SHIPPED, OrderStatus.DELIVERED)


def can_transition(current: str, target: str) -> bool:
    return target in TRANSITIONS.get(current, frozenset())
