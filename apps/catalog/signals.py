from typing import Any

from django.db import transaction
from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.core.cache import bump_namespace_on_commit

from .models import Category, Product, ProductImage, Stock
from .tasks import notify_low_stock


@receiver([post_save, post_delete], sender=Category)
@receiver([post_save, post_delete], sender=Product)
@receiver([post_save, post_delete], sender=ProductImage)
@receiver([post_save, post_delete], sender=Stock)
def invalidate_catalog_cache(**kwargs: Any) -> None:
    """Any change of catalog data makes cached catalog responses stale."""
    bump_namespace_on_commit("catalog")


@receiver(post_save, sender=Stock)
def warn_about_low_stock(instance: Stock, created: bool, **kwargs: Any) -> None:
    """A stock that falls under its threshold wakes the seller up (after commit)."""
    if created or instance.quantity > instance.low_stock_threshold:
        return
    product_id = instance.product_id
    transaction.on_commit(lambda: notify_low_stock.delay(product_id))
