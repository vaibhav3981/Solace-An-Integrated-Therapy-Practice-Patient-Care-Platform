from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import models, schemas
from ..database import get_db
from ..deps import require_roles
from ..services.account_service import create_account, delete_account, update_account

router = APIRouter(prefix="/users", tags=["users"])
admin_only = require_roles(models.UserRole.ADMIN)


@router.get("/", response_model=List[schemas.UserOut])
def list_users(
    skip: int = 0,
    limit: int = 200,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    return db.query(models.User).order_by(models.User.id).offset(skip).limit(limit).all()


@router.post("/", response_model=schemas.UserOut, status_code=201)
def create_user(
    payload: schemas.UserAdminCreate,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    return create_account(payload, db)


def _user_or_404(user_id: int, db: Session) -> models.User:
    user = db.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.get("/{user_id}", response_model=schemas.UserOut)
def get_user(
    user_id: int,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    return _user_or_404(user_id, db)


@router.patch("/{user_id}", response_model=schemas.UserOut)
def patch_user(
    user_id: int,
    payload: schemas.UserAdminUpdate,
    db: Session = Depends(get_db),
    _: models.User = Depends(admin_only),
):
    return update_account(_user_or_404(user_id, db), payload, db)


@router.delete("/{user_id}")
def remove_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(admin_only),
):
    user = _user_or_404(user_id, db)
    if user.id == current_user.id:
        raise HTTPException(status_code=409, detail="An administrator cannot delete their own account")
    delete_account(user, db)
    return {"deleted": True}
