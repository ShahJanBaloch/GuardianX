"""Administrator-protected face profile and sample APIs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.api.schemas import FaceEnrollmentResponse, FacePhotoRead, FaceProfileRead
from app.database import get_db
from app.models import FaceProfile, User
from app.services.face_profiles import (
    FaceEnrollmentError,
    FaceModelsUnavailable,
    FaceProfileConflict,
    FaceProfileNotFound,
    FaceProfileService,
    FaceUploadTooLarge,
)


router = APIRouter(prefix="/api/face", tags=["face enrollment"])


def _admin_id(request: Request, db: Session) -> int:
    require_admin(request)
    admin_id = request.session.get("admin_id")
    if not isinstance(admin_id, int):
        raise HTTPException(status_code=401, detail="Admin login required")
    admin = db.get(User, admin_id)
    if admin is None or admin.status != "active" or admin.role != "admin":
        raise HTTPException(status_code=401, detail="Admin account is not active")
    return admin_id


def _service(request: Request, db: Session) -> FaceProfileService:
    return FaceProfileService(db, request.app.state.camera.ai.face, _admin_id(request, db))


def _read_profile(profile: FaceProfile) -> FaceProfileRead:
    photos = sorted(profile.photos, key=lambda item: item.created_at)
    return FaceProfileRead(
        id=profile.id,
        user_id=profile.user_id,
        user_name=profile.user.full_name,
        user_status=profile.user.status,
        photo_count=len(photos),
        created_at=profile.created_at,
        updated_at=profile.updated_at,
        photos=[
            FacePhotoRead(
                id=photo.id,
                original_filename=photo.original_filename,
                width=photo.width,
                height=photo.height,
                detection_confidence=float(photo.detection_confidence),
                sharpness=float(photo.sharpness),
                created_at=photo.created_at,
                image_url=f"/api/face/profiles/{profile.id}/photos/{photo.id}/image",
            )
            for photo in photos
        ],
    )


def _error(exc: FaceEnrollmentError) -> HTTPException:
    if isinstance(exc, FaceUploadTooLarge):
        return HTTPException(status_code=413, detail=str(exc))
    if isinstance(exc, FaceModelsUnavailable):
        return HTTPException(status_code=503, detail=str(exc))
    if isinstance(exc, FaceProfileNotFound):
        return HTTPException(status_code=404, detail=str(exc))
    if isinstance(exc, FaceProfileConflict):
        return HTTPException(status_code=409, detail=str(exc))
    return HTTPException(status_code=422, detail=str(exc))


@router.post("/register", response_model=FaceEnrollmentResponse, status_code=201)
@router.post("/profiles", response_model=FaceEnrollmentResponse, status_code=201)
def register_face(
    request: Request,
    user_id: int = Form(...),
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    try:
        profile = _service(request, db).register(user_id, files)
    except FaceEnrollmentError as exc:
        raise _error(exc) from exc
    return FaceEnrollmentResponse(
        profile=_read_profile(profile),
        message="Face profile created. Only active users are used for live recognition.",
    )


@router.get("/profiles", response_model=list[FaceProfileRead])
def list_face_profiles(request: Request, db: Session = Depends(get_db)):
    _admin_id(request, db)
    profiles = (
        db.query(FaceProfile)
        .join(FaceProfile.user)
        .order_by(FaceProfile.created_at.desc())
        .limit(1000)
        .all()
    )
    return [_read_profile(profile) for profile in profiles]


@router.get("/profiles/{profile_id}", response_model=FaceProfileRead)
def get_face_profile(profile_id: int, request: Request, db: Session = Depends(get_db)):
    _admin_id(request, db)
    profile = db.get(FaceProfile, profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Face profile not found")
    return _read_profile(profile)


@router.post("/profiles/{profile_id}/photos", response_model=FaceProfileRead)
def add_face_samples(
    profile_id: int,
    request: Request,
    files: list[UploadFile] = File(...),
    db: Session = Depends(get_db),
):
    try:
        profile = _service(request, db).add_samples(profile_id, files)
    except FaceEnrollmentError as exc:
        raise _error(exc) from exc
    return _read_profile(profile)


@router.put("/profiles/{profile_id}/photos/{photo_id}", response_model=FaceProfileRead)
def replace_face_sample(
    profile_id: int,
    photo_id: int,
    request: Request,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    try:
        profile = _service(request, db).replace_sample(profile_id, photo_id, file)
    except FaceEnrollmentError as exc:
        raise _error(exc) from exc
    return _read_profile(profile)


@router.delete("/profiles/{profile_id}/photos/{photo_id}", status_code=204, response_class=Response)
def remove_face_sample(profile_id: int, photo_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        _service(request, db).remove_sample(profile_id, photo_id)
    except FaceEnrollmentError as exc:
        raise _error(exc) from exc
    return Response(status_code=204)


@router.delete("/profiles/{profile_id}", status_code=204, response_class=Response)
def remove_face_profile(profile_id: int, request: Request, db: Session = Depends(get_db)):
    try:
        _service(request, db).remove_profile(profile_id)
    except FaceEnrollmentError as exc:
        raise _error(exc) from exc
    return Response(status_code=204)


@router.get("/profiles/{profile_id}/photos/{photo_id}/image")
def face_sample_image(profile_id: int, photo_id: int, request: Request, db: Session = Depends(get_db)):
    _admin_id(request, db)
    profile = db.get(FaceProfile, profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="Face profile not found")
    photo = next((item for item in profile.photos if item.id == photo_id), None)
    if photo is None:
        raise HTTPException(status_code=404, detail="Face sample not found")
    try:
        path = FaceProfileService._stored_path(photo.image_path)
    except (OSError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Face sample is unavailable") from exc
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Face sample is unavailable")
    return FileResponse(
        path,
        media_type="image/jpeg",
        content_disposition_type="inline",
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
