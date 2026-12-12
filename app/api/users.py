"""Administrator-protected user registration and lifecycle APIs."""

from fastapi import APIRouter, Depends, HTTPException
from passlib.context import CryptContext
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_face_service, require_admin
from app.api.schemas import (
    FingerprintEnrollmentComplete,
    UserCreate,
    UserEnrollmentResponse,
    UserRead,
    UserUpdate,
)
from app.database import get_db
from app.hardware import arduino_service
from app.models import SystemLog, User
from app.services.face_profiles import load_face_gallery


router = APIRouter(prefix="/api/users", tags=["users"])
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


def _read(user: User) -> UserRead:
    return UserRead.model_validate(user)


def _find_or_404(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


@router.post("", response_model=UserRead, status_code=201)
def create_user(payload: UserCreate, _admin: str = Depends(require_admin), db: Session = Depends(get_db)):
    """Create a pending user. Fingerprint enrollment activates the account later."""
    user = User(
        full_name=payload.full_name,
        employee_id=payload.employee_id,
        username=payload.username,
        department=payload.department,
        role=payload.role,
        pin_hash=pwd.hash(payload.pin),
        face_reference=payload.face_reference,
        status="pending",
    )
    try:
        with db.begin():
            db.add(user)
            db.flush()
            db.add(SystemLog(component="user-management", status="info", message=f"User {user.id} registered pending fingerprint enrollment"))
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Employee ID or username already exists") from exc
    db.refresh(user)
    return _read(user)


@router.get("", response_model=list[UserRead])
def list_users(_admin: str = Depends(require_admin), db: Session = Depends(get_db)):
    return [_read(user) for user in db.query(User).order_by(User.created_at.desc()).limit(1000).all()]


@router.get("/{user_id}", response_model=UserRead)
def get_user(user_id: int, _admin: str = Depends(require_admin), db: Session = Depends(get_db)):
    return _read(_find_or_404(db, user_id))


@router.put("/{user_id}", response_model=UserRead)
def update_user(
    user_id: int,
    payload: UserUpdate,
    _admin: str = Depends(require_admin),
    db: Session = Depends(get_db),
    face=Depends(get_face_service),
):
    user = _find_or_404(db, user_id)
    values = payload.model_dump(exclude_unset=True)
    requested_status = values.pop("status", None)
    pin = values.pop("pin", None)
    if requested_status == "active" and not user.fingerprint_enrolled:
        raise HTTPException(status_code=409, detail="A user cannot become active before fingerprint enrollment")
    for key, value in values.items():
        setattr(user, key, value)
    if pin is not None:
        user.pin_hash = pwd.hash(pin)
    if requested_status is not None:
        user.status = requested_status
    try:
        db.add(SystemLog(component="user-management", status="info", message=f"User {user.id} updated"))
        db.flush()
        gallery = load_face_gallery(db)
        db.commit()
        face.replace_gallery(gallery)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Employee ID or username already exists") from exc
    db.refresh(user)
    return _read(user)


@router.delete("/{user_id}", response_model=UserRead)
def disable_user(
    user_id: int,
    _admin: str = Depends(require_admin),
    db: Session = Depends(get_db),
    face=Depends(get_face_service),
):
    """Soft-delete a user so historical audit records remain attributable."""
    user = _find_or_404(db, user_id)
    user.status = "disabled"
    db.add(SystemLog(component="user-management", status="warning", message=f"User {user.id} disabled"))
    db.flush()
    gallery = load_face_gallery(db)
    db.commit()
    face.replace_gallery(gallery)
    db.refresh(user)
    return _read(user)


@router.post("/{user_id}/enrollment/start", response_model=UserEnrollmentResponse)
def start_fingerprint_enrollment(
    user_id: int,
    _admin: str = Depends(require_admin),
    db: Session = Depends(get_db),
    face=Depends(get_face_service),
):
    user = _find_or_404(db, user_id)
    if user.status == "disabled":
        raise HTTPException(status_code=409, detail="Disabled users cannot be enrolled")
    if user.role != "admin":
        # Enrollment must not lock an administrator out of the web dashboard.
        user.status = "pending"
    user.fingerprint_enrolled = False
    user.fingerprint_template_id = None
    user.fingerprint_enrolled_at = None
    db.add(SystemLog(component="user-management", status="info", message=f"Fingerprint enrollment requested for user {user.id}"))
    db.flush()
    gallery = load_face_gallery(db)
    db.commit()
    face.replace_gallery(gallery)
    try:
        template_id = arduino_service.start_enrollment(user.id)
    except (RuntimeError, ValueError) as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return UserEnrollmentResponse(
        user_id=user.id,
        status=user.status,
        fingerprint_enrolled=False,
        template_id=template_id,
        message=(
            "Place the same finger twice on the sensor, then enter a 4-digit PIN on the keypad "
            "and press #. The slot is linked to this user when the panel confirms enrollment. "
            "If the selected slot still holds an older fingerprint that was never linked in the "
            "database, it is cleared and replaced by this enrollment."
        ),
    )


@router.post("/{user_id}/enrollment/complete", response_model=UserRead)
def complete_fingerprint_enrollment(
    user_id: int,
    payload: FingerprintEnrollmentComplete,
    _admin: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Return hardware-completed enrollment; a client-supplied ID never activates a user."""
    user = _find_or_404(db, user_id)
    if user.status == "disabled":
        raise HTTPException(status_code=409, detail="Disabled users cannot complete enrollment")
    if not user.fingerprint_enrolled or user.fingerprint_template_id != payload.template_id:
        raise HTTPException(
            status_code=409,
            detail="Enrollment completes only after the Mega reports ENROLL_SUCCESS for the reserved R307 slot",
        )
    return _read(user)
