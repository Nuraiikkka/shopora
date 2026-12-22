from django.db.models import Avg, Count, Q

from apps.catalog.models import Product
from apps.orders.models import OrderItem, OrderStatus
from apps.users.models import User

from .models import Review


def has_received_product(user: User, product: Product) -> bool:
    """A review is allowed only after the product was really delivered."""
    return OrderItem.objects.filter(
        order__user=user, order__status=OrderStatus.DELIVERED, product=product
    ).exists()


def rating_summary(product_id: int) -> dict[str, object]:
    """Average, count and the 1-5 star split in one SQL query."""
    stars = {f"star_{n}": Count("id", filter=Q(rating=n)) for n in range(5, 0, -1)}
    data = Review.objects.filter(product_id=product_id).aggregate(
        average=Avg("rating"), count=Count("id"), **stars
    )
    average = data["average"]
    return {
        "product": product_id,
        "average": round(float(average), 2) if average is not None else None,
        "count": data["count"],
        "distribution": {str(n): data[f"star_{n}"] for n in range(5, 0, -1)},
    }
