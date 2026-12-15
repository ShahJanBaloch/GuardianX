import math
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import Alert, SecurityEvent


def create_event(
    db: Session,
    event_type: str,
    description: str,
    severity="info",
    camera_index=None,
    image_path=None,
    video_path=None,
    metadata=None,
    user_id=None,
):
    details = dict(metadata) if isinstance(metadata, dict) else {}
    detection_class = details.get("class_name") or details.get("label")
    confidence = details.get("confidence")
    try:
        confidence = float(confidence) if confidence is not None else None
        if confidence is not None and not math.isfinite(confidence):
            confidence = None
        elif confidence is not None:
            confidence = min(1.0, max(0.0, confidence))
    except (TypeError, ValueError):
        confidence = None
    details.setdefault("captured_at", datetime.now(timezone.utc).isoformat())
    details.setdefault("photo_path", image_path)
    details.setdefault("confidence", confidence)
    item = SecurityEvent(
        event_type=event_type,
        detection_class=str(detection_class)[:100] if detection_class else None,
        confidence=confidence,
        description=description[:500],
        severity=severity,
        user_id=user_id,
        camera_id=camera_index,
        photo_path=image_path,
        video_path=video_path,
        metadata_json=details,
    )
    db.add(item)
    db.flush()
    if severity in ("warning", "critical"):
        db.add(
            Alert(
                event_id=item.id,
                alert_type=event_type[:64],
                severity=severity,
                message=description[:500],
                status="open",
            )
        )
    db.commit()
    db.refresh(item)
    return item
