from django.db import models


class AbstractBaseModel(models.Model):
    """Adds creation and update timestamps to every model that inherits it."""

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
