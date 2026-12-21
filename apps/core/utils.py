import secrets

from django.db.models import Model
from django.utils.text import slugify


def generate_unique_slug(
    model: type[Model], value: str, max_length: int = 140, exclude_pk: int | None = None
) -> str:
    """Build a slug from value that is unique among the model's rows."""
    base = slugify(value, allow_unicode=True)[: max_length - 7] or "item"
    queryset = model._default_manager.all()
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    slug = base
    while queryset.filter(slug=slug).exists():
        slug = f"{base}-{secrets.token_hex(3)}"
    return slug
