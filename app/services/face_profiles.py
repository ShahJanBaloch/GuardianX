"""Administrator-only biometric enrollment and protected sample storage."""

from __future__ import annotations

import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai.face_recognition_service import FaceRecognitionService
from app.config import settings
from app.models import FacePhoto, FaceProfile, SystemLog, User


logger = logging.getLogger(__name__)
ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_IMAGE_DIMENSION = 4096

RECOGNIZABLE_STATUSES = {"active"}
ENROLLABLE_STATUSES = {"pending", "active"}


class FaceEnrollmentError(ValueError):
    pass


class FaceUploadTooLarge(FaceEnrollmentError):
    pass


class FaceModelsUnavailable(FaceEnrollmentError):
    pass


class FaceProfileNotFound(FaceEnrollmentError):
    pass


class FaceProfileConflict(FaceEnrollmentError):
    pass


@dataclass
class PreparedSample:
    original_filename: str
    jpeg: bytes
    image_sha256: str
    embedding: np.ndarray
    width: int
    height: int
    face_box: list[int]
    detection_confidence: float
    sharpness: float


def load_face_gallery(db: Session) -> list[dict]:
    rows = (
        db.query(FacePhoto)
        .join(FacePhoto.profile)
        .join(FaceProfile.user)
        .filter(User.status.in_(RECOGNIZABLE_STATUSES))
        .order_by(FacePhoto.id)
        .all()
    )
    gallery = []
    skipped_users = set()
    for photo in rows:
        vector = np.frombuffer(bytes(photo.embedding), dtype="<f4")
        if vector.size != 128 or not np.isfinite(vector).all():
            logger.error(
                "Ignoring invalid face embedding for photo %s (size=%s)", photo.id, vector.size
            )
            skipped_users.add(photo.profile.user_id)
            continue
        user = photo.profile.user
        gallery.append({
            "label": user.full_name,
            "user_id": user.id,
            "profile_id": photo.profile_id,
            "embedding": vector,
        })

    # Diagnostic: report enrolled users that are excluded because of their status.
    excluded = (
        db.query(User.id, User.full_name, User.status)
        .join(FaceProfile, FaceProfile.user_id == User.id)
        .filter(~User.status.in_(RECOGNIZABLE_STATUSES))
        .all()
    )
    for uid, name, status in excluded:
        logger.warning(
            "User %s (%s) has a face profile but status '%s' is not recognizable; "
            "excluded from gallery",
            uid, name, status,
        )
    return gallery


class FaceProfileService:
    def __init__(self, db: Session, face: FaceRecognitionService, admin_id: int):
        self.db = db
        self.face = face
        self.admin_id = admin_id

    def refresh_gallery(self) -> int:
        """Reload the in-memory gallery from the database (e.g. after activating a user)."""
        gallery = load_face_gallery(self.db)
        self.face.replace_gallery(gallery)
        logger.info(
            "Gallery refreshed: %d embeddings, users=%s",
            len(gallery), sorted({g["label"] for g in gallery}),
        )
        return len(gallery)

    def register(self, user_id: int, uploads: list[UploadFile]) -> FaceProfile:
        self._user(user_id)
        existing = self.db.query(FaceProfile).filter_by(user_id=user_id).one_or_none()
        if existing is not None:
            raise FaceProfileConflict("A face profile already exists for this user")
        samples = self._prepare(uploads, existing_count=0)
        written: list[Path] = []
        try:
            for sample in samples:
                written.append(self._write_sample(user_id, sample))
            profile = FaceProfile(user_id=user_id, created_by_id=self.admin_id)
            self.db.add(profile)
            self.db.flush()
            for sample, path in zip(samples, written):
                self.db.add(self._photo(profile.id, sample, path))
            self._log(f"Face profile created for user {user_id} with {len(samples)} samples")
            self._commit_with_gallery()
        except Exception:
            self.db.rollback()
            self._remove_files(written)
            raise
        self.db.refresh(profile)
        return profile

    def add_samples(self, profile_id: int, uploads: list[UploadFile]) -> FaceProfile:
        profile = self._profile(profile_id)
        samples = self._prepare(uploads, existing_count=len(profile.photos))
        written: list[Path] = []
        try:
            for sample in samples:
                written.append(self._write_sample(profile.user_id, sample))
            for sample, path in zip(samples, written):
                self.db.add(self._photo(profile.id, sample, path))
            self._touch(profile)
            self._log(f"{len(samples)} face samples added to profile {profile.id}")
            self._commit_with_gallery()
        except Exception:
            self.db.rollback()
            self._remove_files(written)
            raise
        self.db.refresh(profile)
        return profile

    def replace_sample(self, profile_id: int, photo_id: int, upload: UploadFile) -> FaceProfile:
        profile = self._profile(profile_id)
        photo = self.db.get(FacePhoto, photo_id)
        if photo is None or photo.profile_id != profile.id:
            raise FaceProfileNotFound("Face sample not found")
        sample = self._prepare([upload], existing_count=len(profile.photos) - 1)[0]
        if sample.image_sha256 == photo.image_sha256:
            return profile
        new_path: Path | None = None
        old_path = self._stored_path(photo.image_path)
        try:
            new_path = self._write_sample(profile.user_id, sample)
            photo.image_path = str(new_path)
            photo.original_filename = sample.original_filename
            photo.image_sha256 = sample.image_sha256
            photo.embedding = sample.embedding.astype("<f4").tobytes()
            photo.width = sample.width
            photo.height = sample.height
            photo.face_box = sample.face_box
            photo.detection_confidence = sample.detection_confidence
            photo.sharpness = sample.sharpness
            self._touch(profile)
            self._log(f"Face sample {photo.id} replaced in profile {profile.id}")
            self._commit_with_gallery()
        except Exception:
            self.db.rollback()
            if new_path is not None:
                self._remove_files([new_path])
            raise
        self._remove_files([old_path])
        self.db.refresh(profile)
        return profile

    def remove_sample(self, profile_id: int, photo_id: int) -> None:
        profile = self._profile(profile_id)
        photo = self.db.get(FacePhoto, photo_id)
        if photo is None or photo.profile_id != profile.id:
            raise FaceProfileNotFound("Face sample not found")
        path = self._stored_path(photo.image_path)
        removed_id = photo.id
        self.db.delete(photo)
        self._touch(profile)
        self._log(f"Face sample {removed_id} removed from profile {profile.id}")
        self._commit_with_gallery()
        self._remove_files([path])

    def remove_profile(self, profile_id: int) -> None:
        profile = self._profile(profile_id)
        paths = [self._stored_path(photo.image_path) for photo in profile.photos]
        user_id = profile.user_id
        removed_id = profile.id
        self.db.delete(profile)
        self._log(f"Face profile {removed_id} deleted for user {user_id}")
        self._commit_with_gallery()
        self._remove_files(paths)

    def _prepare(self, uploads: list[UploadFile], existing_count: int) -> list[PreparedSample]:
        if not uploads:
            raise FaceEnrollmentError("At least one face image is required")
        if len(uploads) + existing_count > settings.face_max_samples:
            raise FaceEnrollmentError(
                f"A profile can contain at most {settings.face_max_samples} face samples"
            )
        samples = []
        seen = set()
        for upload in uploads:
            sample = self._prepare_one(upload)
            if sample.image_sha256 in seen:
                raise FaceEnrollmentError("Duplicate face images were uploaded")
            seen.add(sample.image_sha256)
            samples.append(sample)
        return samples

    def _prepare_one(self, upload: UploadFile) -> PreparedSample:
        filename = Path((upload.filename or "face.jpg").replace("\\", "/")).name[:255] or "face.jpg"
        suffix = Path(filename).suffix.lower()
        content_type = (upload.content_type or "").lower()
        if suffix not in ALLOWED_IMAGE_TYPES.values() or content_type not in ALLOWED_IMAGE_TYPES:
            raise FaceEnrollmentError("Only JPG, PNG, or WebP face images are accepted")
        raw = upload.file.read(settings.face_upload_max_bytes + 1)
        if len(raw) > settings.face_upload_max_bytes:
            raise FaceUploadTooLarge(
                f"Each face image must be no larger than {settings.face_upload_max_bytes // (1024 * 1024)} MB"
            )
        try:
            image = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        except cv2.error as exc:
            raise FaceEnrollmentError("The uploaded file is not a readable image") from exc
        if image is None:
            raise FaceEnrollmentError("The uploaded file is not a readable image")
        height, width = image.shape[:2]
        if width < 32 or height < 32 or width > MAX_IMAGE_DIMENSION or height > MAX_IMAGE_DIMENSION:
            raise FaceEnrollmentError(f"Image dimensions must be between 32 and {MAX_IMAGE_DIMENSION} pixels")
        try:
            embedding, quality = self.face.encode_face(image)
        except RuntimeError as exc:
            raise FaceModelsUnavailable(str(exc)) from exc
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 90])
        if not ok:
            raise FaceEnrollmentError("The face image could not be normalized for secure storage")
        jpeg = encoded.tobytes()
        return PreparedSample(
            original_filename=filename,
            jpeg=jpeg,
            image_sha256=hashlib.sha256(jpeg).hexdigest(),
            embedding=embedding,
            width=quality["width"],
            height=quality["height"],
            face_box=quality["face_box"],
            detection_confidence=quality["detection_confidence"],
            sharpness=quality["sharpness"],
        )

    @staticmethod
    def _photo(profile_id: int, sample: PreparedSample, path: Path) -> FacePhoto:
        return FacePhoto(
            profile_id=profile_id,
            image_path=str(path),
            original_filename=sample.original_filename,
            image_sha256=sample.image_sha256,
            embedding=sample.embedding.astype("<f4").tobytes(),
            width=sample.width,
            height=sample.height,
            face_box=sample.face_box,
            detection_confidence=sample.detection_confidence,
            sharpness=sample.sharpness,
        )

    def _write_sample(self, user_id: int, sample: PreparedSample) -> Path:
        root = settings.face_profile_storage_dir.resolve()
        folder = root / str(user_id)
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{uuid.uuid4().hex}.jpg"
        with path.open("xb") as handle:
            handle.write(sample.jpeg)
        return path

    @staticmethod
    def _stored_path(raw: str) -> Path:
        path = Path(raw).resolve()
        path.relative_to(settings.face_profile_storage_dir.resolve())
        return path

    @staticmethod
    def _remove_files(paths: list[Path]) -> None:
        for path in paths:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove stored face sample %s", path, exc_info=True)

    def _user(self, user_id: int) -> User:
        user = self.db.get(User, user_id)
        if user is None:
            raise FaceProfileNotFound("User not found")
        if user.status not in ENROLLABLE_STATUSES:
            allowed = ", ".join(sorted(ENROLLABLE_STATUSES))
            raise FaceProfileConflict(
                f"User status is '{user.status}'. Only users with status ({allowed}) "
                "can be enrolled for face recognition"
            )
        return user

    def _profile(self, profile_id: int) -> FaceProfile:
        profile = self.db.get(FaceProfile, profile_id)
        if profile is None:
            raise FaceProfileNotFound("Face profile not found")
        return profile

    @staticmethod
    def _touch(profile: FaceProfile) -> None:
        profile.updated_at = datetime.now(timezone.utc).replace(tzinfo=None)

    def _log(self, message: str) -> None:
        self.db.add(SystemLog(component="face-enrollment", status="info", message=message))

    def _commit_with_gallery(self) -> None:
        self.db.flush()
        gallery = load_face_gallery(self.db)
        try:
            self.db.commit()
        except IntegrityError as exc:
            self.db.rollback()
            raise FaceProfileConflict("One of these face images is already enrolled") from exc
        self.face.replace_gallery(gallery)
        logger.info(
            "Gallery replaced: %d embeddings, users=%s",
            len(gallery), sorted({g["label"] for g in gallery}),
        )