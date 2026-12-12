from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


Role = Literal["admin", "operator", "user"]
UserStatus = Literal["pending", "active", "disabled"]


def clean_text(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=160)
    employee_id: str = Field(min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.\-/]+$")
    username: str | None = Field(default=None, min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    department: str = Field(min_length=1, max_length=120)
    role: Role = "user"
    pin: str = Field(min_length=6, max_length=8, pattern=r"^[0-9]+$")
    face_reference: str | None = Field(default=None, max_length=1024)

    _full_name = field_validator("full_name", "department", mode="before")(clean_text)
    _employee_id = field_validator("employee_id", mode="before")(clean_text)
    _username = field_validator("username", mode="before")(
        lambda value: None if value is None else clean_text(value)
    )


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=160)
    employee_id: str | None = Field(default=None, min_length=1, max_length=80, pattern=r"^[A-Za-z0-9_.\-/]+$")
    username: str | None = Field(default=None, min_length=3, max_length=80, pattern=r"^[A-Za-z0-9_.-]+$")
    department: str | None = Field(default=None, min_length=1, max_length=120)
    role: Role | None = None
    pin: str | None = Field(default=None, min_length=6, max_length=8, pattern=r"^[0-9]+$")
    face_reference: str | None = Field(default=None, max_length=1024)
    status: Literal["pending", "disabled"] | None = None


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    full_name: str
    employee_id: str | None
    username: str | None
    department: str
    role: str
    fingerprint_template_id: int | None
    fingerprint_enrolled: bool
    fingerprint_enrolled_at: datetime | None
    face_reference: str | None
    status: str
    created_at: datetime


class FingerprintEnrollmentComplete(BaseModel):
    template_id: int = Field(ge=1, le=127)


class UserEnrollmentResponse(BaseModel):
    user_id: int
    status: str
    fingerprint_enrolled: bool
    message: str
    template_id: int | None = None


class FacePhotoRead(BaseModel):
    id: int
    original_filename: str
    width: int
    height: int
    detection_confidence: float
    sharpness: float
    created_at: datetime
    image_url: str


class FaceProfileRead(BaseModel):
    id: int
    user_id: int
    user_name: str
    user_status: str
    photo_count: int
    created_at: datetime
    updated_at: datetime
    photos: list[FacePhotoRead]


class FaceEnrollmentResponse(BaseModel):
    profile: FaceProfileRead
    message: str


class SerialPortSelect(BaseModel):
    port: str = Field(min_length=1, max_length=80)


class EventVerificationUpdate(BaseModel):
    verification_status: Literal["reviewed", "confirmed", "dismissed"]
    note: str | None = Field(default=None, max_length=500)


class EventDismissal(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class EventAssociationCreate(BaseModel):
    user_id: int = Field(gt=0)
    note: str | None = Field(default=None, max_length=500)


class AssociatedUserRead(BaseModel):
    id: int
    full_name: str
    employee_id: str | None
    department: str
    status: str


class EventAssociationResponse(BaseModel):
    ok: bool
    event_id: int
    associated_user: AssociatedUserRead
    verification_status: str
    review_id: int
    alert_status: str
    recognition_gallery_updated: bool
    message: str


class AIRulesUpdate(BaseModel):
    face_match_threshold: float | None = Field(default=None, ge=-1.0, le=1.0)
    person_confidence: float | None = Field(default=None, ge=0.05, le=1.0)
    mask_confidence: float | None = Field(default=None, ge=0.05, le=1.0)
    weapon_confidence: float | None = Field(default=None, ge=0.05, le=1.0)
    recognized_face_events: bool | None = None
    unknown_face_events: bool | None = None
    mask_events: bool | None = None
    mask_event_classes: list[Literal["mask", "no_mask"]] | None = Field(default=None, min_length=1)
    weapon_events: bool | None = None
    intrusion_events: bool | None = None
    intrusion_requires_sensor: bool | None = None
    sensor_motion_ttl: float | None = Field(default=None, ge=1.0, le=300.0)
    sensor_door_ttl: float | None = Field(default=None, ge=1.0, le=300.0)
