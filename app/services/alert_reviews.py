"""Transactional administrator review of AI events and their linked alerts."""

from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import AlertReview, SecurityEvent, User


class EventAssociationError(Exception):
    pass


class UnknownEventNotFound(EventAssociationError):
    pass


class EventNotUnknownFace(EventAssociationError):
    pass


class AssociationUserNotFound(EventAssociationError):
    pass


def is_unknown_face_event(item: SecurityEvent) -> bool:
    raw_metadata = getattr(item, "metadata_json", None)
    metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
    result = metadata.get("model_result")
    event_type = str(getattr(item, "event_type", "") or "").lower()
    if isinstance(result, dict):
        kind = str(result.get("type") or "").lower()
        identity_status = str(result.get("identity_status") or "").lower()
        if identity_status == "unknown" and kind in {"face", "identity_verification", "unknown_face"}:
            return True
        if kind in {"face", "identity_verification", "unknown_face"}:
            return False
    return event_type in {"identity_verification", "unknown_face"}


def associated_user_context(user: User | None) -> dict | None:
    if user is None:
        return None
    return {
        "id": user.id,
        "full_name": user.full_name,
        "employee_id": user.employee_id,
        "department": user.department,
        "status": user.status,
    }


def manual_association_context(item: SecurityEvent) -> dict | None:
    raw_metadata = getattr(item, "metadata_json", None)
    metadata = raw_metadata if isinstance(raw_metadata, dict) else {}
    value = metadata.get("manual_association")
    return value if isinstance(value, dict) else None


def review_event(db: Session, event_id: int, status: str, reviewer_id: int | None, note: str | None = None):
    item = db.query(SecurityEvent).filter(SecurityEvent.id == event_id).with_for_update().one_or_none()
    if item is None:
        return None
    previous = item.verification_status
    item.verification_status = status
    alert_status = "closed" if status == "dismissed" else "acknowledged"
    for alert in item.alerts:
        alert.status = alert_status
    review = AlertReview(
        event_id=item.id,
        reviewer_id=reviewer_id,
        previous_status=previous,
        new_status=status,
        note=note.strip()[:500] if note else None,
    )
    db.add(review)
    db.commit()
    db.refresh(item)
    return item, review


def associate_unknown_event(
    db: Session,
    event_id: int,
    user_id: int,
    reviewer_id: int,
    note: str | None = None,
):
    item = db.query(SecurityEvent).filter(SecurityEvent.id == event_id).with_for_update().one_or_none()
    if item is None:
        raise UnknownEventNotFound("Event not found")
    if not is_unknown_face_event(item):
        raise EventNotUnknownFace("Only unknown-face events can be associated manually")
    target = db.get(User, user_id)
    if target is None:
        raise AssociationUserNotFound("User not found")

    previous_status = item.verification_status
    previous_user_id = item.user_id
    clean_note = note.strip()[:500] if note and note.strip() else None
    associated_at = datetime.now(timezone.utc).isoformat()
    metadata = dict(item.metadata_json) if isinstance(item.metadata_json, dict) else {}
    metadata["manual_association"] = {
        "reviewer_id": reviewer_id,
        "previous_status": previous_status,
        "previous_user_id": previous_user_id,
        "associated_user_id": target.id,
        "associated_user_name": target.full_name,
        "associated_at": associated_at,
        "note": clean_note,
        "source": "administrator_manual_review",
        "recognition_gallery_updated": False,
    }
    item.metadata_json = metadata
    item.user_id = target.id
    item.verification_status = "reviewed"
    for alert in item.alerts:
        alert.status = "acknowledged"
    review = AlertReview(
        event_id=item.id,
        reviewer_id=reviewer_id,
        previous_user_id=previous_user_id,
        associated_user_id=target.id,
        previous_status=previous_status,
        new_status="reviewed",
        note=clean_note,
    )
    db.add(review)
    db.commit()
    db.refresh(item)
    db.refresh(review)
    return item, review, target
