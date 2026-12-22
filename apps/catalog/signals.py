from typing import Any

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.core.cache import bump_namespace_on_commit

from .models import Category, Product, ProductImage, Stock


@receiver([post_save, post_delete], sender=Category)
@receiver([post_save, post_delete], sender=Product)
@receiver([post_save, post_delete], sender=ProductImage)
@receiver([post_save, post_delete], sender=Stock)
def invalidate_catalog_cache(**kwargs: Any) -> None:
    """Any change of catalog data makes cached catalog responses stale."""
    bump_namespace_on_commit("catalog")
