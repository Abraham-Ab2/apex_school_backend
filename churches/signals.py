"""Signals for the churches app.

Currently handles cleanup of uploaded Church photo files when a Church
instance is deleted.
"""

from __future__ import annotations

from django.db.models.signals import post_delete
from django.dispatch import receiver

from .models import Church


@receiver(post_delete, sender=Church)
def delete_church_photo_on_delete(sender, instance: Church, **kwargs):  # pragma: no cover - simple IO cleanup
    """Delete the photo file from storage when a Church is deleted.

    Uses storage API so it works with local, S3, etc. Silently ignores
    missing files.
    """
    photo_field = getattr(instance, 'photo', None)
    if not photo_field:
        return
    try:
        storage = photo_field.storage
        name = photo_field.name
        if name and storage.exists(name):
            storage.delete(name)
    except Exception:
        # Intentionally swallow errors to avoid breaking delete flow.
        pass
