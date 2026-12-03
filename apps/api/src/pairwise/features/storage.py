import logging
from pathlib import Path

from pairwise.core.models import ImportBatch
from pairwise.core.settings import settings


def location(storage_key: str) -> Path:
    return settings.storage / storage_key


def discard(storage_key: str | None) -> bool:
    if not storage_key:
        return True
    try:
        location(storage_key).unlink(missing_ok=True)
    except OSError:
        logging.getLogger(__name__).warning("Could not remove a raw file. Cleanup will retry.")
        return False
    return True


def import_view(batch: ImportBatch, duplicate: bool = False):
    from pairwise.features.contracts import ImportView

    return ImportView.model_validate(batch).model_copy(
        update={
            "raw_available": batch.storage_key is not None,
            "duplicate": duplicate,
        }
    )
