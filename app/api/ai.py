"""Administrator APIs for AI status, rules and non-persisting frame analysis."""

from __future__ import annotations

import json
import math

import cv2
import numpy as np
from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.ai.event_rules import EventRules
from app.api.deps import require_admin
from app.api.schemas import AIRulesUpdate, EventAssociationCreate, EventAssociationResponse
from app.camera.manager import CameraManager
from app.config import settings
from app.database import get_db
from app.models import SystemSetting, User
from app.services.alert_reviews import (
    AssociationUserNotFound,
    EventNotUnknownFace,
    UnknownEventNotFound,
    associate_unknown_event,
    associated_user_context,
)


router = APIRouter(prefix="/api/ai", tags=["ai"])
MAX_IMAGE_BYTES = 8 * 1024 * 1024
RULE_SETTING_KEY = "ai_rules"


def get_camera(request: Request) -> CameraManager:
    return request.app.state.camera


@router.get("/models")
def models(request: Request, response: Response, camera: CameraManager = Depends(get_camera)):
    require_admin(request)
    response.headers["Cache-Control"] = "no-store"
    return camera.ai.details


@router.get("/rules")
def get_rules(request: Request, camera: CameraManager = Depends(get_camera)):
    require_admin(request)
    return camera.ai.rules.as_dict()


@router.put("/rules")
def update_rules(
    payload: AIRulesUpdate,
    request: Request,
    camera: CameraManager = Depends(get_camera),
    db: Session = Depends(get_db),
):
    require_admin(request)
    values = payload.model_dump(exclude_unset=True)
    candidate = EventRules.from_dict({**camera.ai.rules.as_dict(), **values})
    row = db.query(SystemSetting).filter_by(setting_key=RULE_SETTING_KEY).one_or_none()
    if row is None:
        row = SystemSetting(setting_key=RULE_SETTING_KEY, setting_value=json.dumps(candidate.as_dict()))
        db.add(row)
    else:
        row.setting_value = json.dumps(candidate.as_dict())
    db.commit()
    camera.ai.update_rules(candidate.as_dict())
    return {"ok": True, "rules": camera.ai.rules.as_dict()}


@router.post("/analyze")
async def analyze_frame(
    request: Request,
    file: UploadFile = File(...),
    camera: CameraManager = Depends(get_camera),
):
    require_admin(request)
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Upload an image file")
    content = await file.read(MAX_IMAGE_BYTES + 1)
    if len(content) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image exceeds the 8 MiB limit")
    encoded = np.frombuffer(content, dtype=np.uint8)
    frame = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    if frame is None:
        raise HTTPException(status_code=400, detail="Image could not be decoded")
    if frame.shape[0] > 4096 or frame.shape[1] > 4096:
        raise HTTPException(status_code=400, detail="Image dimensions exceed 4096 pixels")
    frame_number = math.lcm(
        settings.ai_every_n_frames,
        settings.person_every_n_frames,
        settings.face_every_n_frames,
        settings.mask_every_n_frames,
        settings.weapon_every_n_frames,
    )
    result = await run_in_threadpool(
        camera.ai.analyze_with_metadata, frame, frame_number, False
    )
    result["events"] = camera.ai.rules.events_for_detections(result["detections"])
    result["persisted"] = False
    result["notice"] = "Diagnostic inference only; no evidence or security event was written."
    return result


@router.post("/events/{event_id}/associate", response_model=EventAssociationResponse)
def associate_event(
    event_id: int,
    payload: EventAssociationCreate,
    request: Request,
    db: Session = Depends(get_db),
):
    require_admin(request)
    reviewer_id = request.session.get("admin_id")
    if not isinstance(reviewer_id, int):
        raise HTTPException(status_code=401, detail="Admin login required")
    reviewer = db.get(User, reviewer_id)
    if reviewer is None or reviewer.status != "active" or reviewer.role != "admin":
        raise HTTPException(status_code=401, detail="Admin account is not active")
    try:
        item, review, target = associate_unknown_event(
            db, event_id, payload.user_id, reviewer_id, payload.note
        )
    except UnknownEventNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except EventNotUnknownFace as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except AssociationUserNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    request.app.state.camera.update_latest_event_review(event_id, item.verification_status)
    return EventAssociationResponse(
        ok=True,
        event_id=item.id,
        associated_user=associated_user_context(target),
        verification_status=item.verification_status,
        review_id=review.id,
        alert_status="acknowledged",
        recognition_gallery_updated=False,
        message="Manual association recorded; no face samples or recognition gallery entries were changed.",
    )
