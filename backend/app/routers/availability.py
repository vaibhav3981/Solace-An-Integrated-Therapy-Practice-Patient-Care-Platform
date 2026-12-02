"""Read-only catalogue of named weekly availability sets."""

from fastapi import APIRouter, Depends

from .. import models, schemas
from ..deps import get_current_user
from ..utils.availability import AVAILABILITY_SETS, availability_set_label

router = APIRouter(tags=["availability"])


@router.get("/availability-sets", response_model=list[schemas.AvailabilitySetOut])
def list_availability_sets(_: models.User = Depends(get_current_user)):
    return [
        {"key": key, "label": availability_set_label(key), "slots": list(slots)}
        for key, slots in AVAILABILITY_SETS.items()
    ]
