"""Administrator alert queue and acknowledgement endpoints."""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.database import get_db
from app.models import Alert
from app.services.alert_reviews import (
    associated_user_context,
    is_unknown_face_event,
    manual_association_context,
)


router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("")
def list_alerts(
    request: Request,
    status: Literal["open", "acknowledged", "closed"] | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    require_admin(request)
    query = db.query(Alert).order_by(Alert.created_at.desc())
    if status:
        query = query.filter(Alert.status == status)
    rows = query.limit(limit).all()
    return [
        {
            "id": item.id,
            "event_id": item.event_id,
            "alert_type": item.alert_type,
            "severity": item.severity,
            "message": item.message,
            "status": item.status,
            "created_at": item.created_at,
            "event_type": item.event.event_type,
            "event_verification_status": item.event.verification_status,
            "association_eligible": is_unknown_face_event(item.event),
            "associated_user": associated_user_context(getattr(item.event, "user", None)),
            "manual_association": manual_association_context(item.event),
            "photo_url": f"/api/events/{item.event_id}/evidence/photo",
        }
        for item in rows
    ]


@router.post("/{alert_id}/acknowledge")
def acknowledge_alert(alert_id: int, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    item = db.get(Alert, alert_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    item.status = "acknowledged"
    db.commit()
    return {"ok": True, "alert_id": alert_id, "status": item.status}


@router.post("/{alert_id}/close")
def close_alert(alert_id: int, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    item = db.get(Alert, alert_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Alert not found")
    item.status = "closed"
    db.commit()
    return {"ok": True, "alert_id": alert_id, "status": item.status}
