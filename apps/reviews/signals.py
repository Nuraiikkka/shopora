from typing import Any

from django.db.models.signals import post_delete, post_save
from django.dispatch import receiver

from apps.core.cache import bump_namespace_on_commit

from .models import Review


@receiver([post_save, post_delete], sender=Review)
def invalidate_review_cache(**kwargs: Any) -> None:
    bump_namespace_on_commit("reviews")
