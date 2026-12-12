import json
import logging
import os
import time
import sys
from pathlib import Path
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from fastapi import FastAPI, Request, Depends, HTTPException, Form, Query, Response
from fastapi.responses import HTMLResponse, StreamingResponse, FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, joinedload
from passlib.context import CryptContext
from app.config import settings
from app.database import SessionLocal, engine, get_db
from app.models import Event, AdminUser, SystemSetting, AccessLog, User
from app.api.users import router as users_router
from app.api.face import router as face_router
from app.api.hardware import router as hardware_router
from app.api.ai import router as ai_router
from app.api.alerts import router as alerts_router
from app.api.deps import require_admin, require_device
from app.api.schemas import EventVerificationUpdate, EventDismissal
from app.services.alert_reviews import (
    associated_user_context,
    is_unknown_face_event,
    manual_association_context,
    review_event,
)
from app.services.face_profiles import load_face_gallery
from app.camera.manager import CameraManager
from app.hardware import arduino_service
from app.services.whatsapp import WhatsAppNotifier

pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
logger = logging.getLogger("guardianx")
app = FastAPI(title=settings.app_name)
app.mount("/static", StaticFiles(directory=PROJECT_ROOT / "app" / "static"), name="static")
notifier = WhatsAppNotifier()
camera = CameraManager(notifier)
arduino = arduino_service
app.state.camera = camera
app.state.arduino = arduino
arduino.set_sensor_observer(camera.update_sensor_context)
arduino.set_event_observer(camera.record_external_event)
arduino.set_face_gallery_observer(camera.ai.face.replace_gallery)


def dashboard_time(value):
    """Render UTC database timestamps as Pakistan Standard Time."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZoneInfo(settings.app_timezone)).isoformat()


def _evidence_path(event: Event, kind: str) -> Path | None:
    if kind == "photo":
        raw = event.photo_path
        root = settings.captures_dir
    elif kind == "video":
        raw = event.video_path
        root = settings.recordings_dir
    elif kind == "thumbnail":
        raw = (event.metadata_json or {}).get("thumbnail_path")
        root = settings.thumbnails_dir
    else:
        return None
    if not raw:
        return None
    try:
        candidate = Path(raw).resolve()
        candidate.relative_to(root.resolve())
    except (OSError, ValueError):
        return None
    return candidate


def _association_fields(item: Event) -> dict:
    return {
        "association_eligible": is_unknown_face_event(item),
        "associated_user": associated_user_context(getattr(item, "user", None)),
        "manual_association": manual_association_context(item),
    }


app.include_router(users_router)
app.include_router(face_router)
app.include_router(hardware_router)
app.include_router(ai_router)
app.include_router(alerts_router)


def database_status() -> dict:
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    expected = set(ScriptDirectory.from_config(config).get_heads())
    try:
        with engine.connect() as connection:
            connection.exec_driver_sql("SELECT 1")
            current = set(MigrationContext.configure(connection).get_current_heads())
        return {
            "connected": True,
            "migrations_current": current == expected,
            "current_revisions": sorted(current),
            "expected_revisions": sorted(expected),
            "error": None,
        }
    except SQLAlchemyError:
        logger.exception("Database readiness check failed")
        return {
            "connected": False,
            "migrations_current": False,
            "current_revisions": [],
            "expected_revisions": sorted(expected),
            "error": "database connection or migration check failed",
        }


_SINGLE_INSTANCE_HANDLE = None


def _acquire_single_instance():
    """Allow only one backend so a second process cannot fight over the Arduino port."""
    global _SINGLE_INSTANCE_HANDLE
    if (
        "pytest" in sys.modules
        or os.getenv("GUARDIANX_ALLOW_MULTI_INSTANCE") == "1"
        or sys.platform != "win32"
    ):
        return
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel32.CreateMutexW
    create.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    create.restype = wintypes.HANDLE
    handle = create(None, False, "Local\\GuardianX.Server.Singleton")
    if not handle:
        return
    if ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        close = kernel32.CloseHandle
        close.argtypes = (wintypes.HANDLE,)
        close.restype = wintypes.BOOL
        close(handle)
        print(
            f"GUARDIAN-X is already running on http://127.0.0.1:{settings.port} - "
            "open that dashboard instead of starting a second server.",
            file=sys.stderr,
            flush=True,
        )
        os._exit(3)
    _SINGLE_INSTANCE_HANDLE = handle


@app.on_event("startup")
def startup():
    _acquire_single_instance()
    database = database_status()
    if not database["connected"] or not database["migrations_current"]:
        raise RuntimeError(f"Database is not ready: {database['error'] or 'migrations are not current'}")
    db = SessionLocal()
    try:
        row = db.query(SystemSetting).filter_by(setting_key="ai_rules").one_or_none()
        if row is not None:
            camera.ai.update_rules(json.loads(row.setting_value))
        camera.ai.face.replace_gallery(load_face_gallery(db))
        camera.cleanup_evidence(db=db)
    finally:
        db.close()
    if settings.camera_autostart:
        camera.start()
    arduino.start()

@app.on_event("shutdown")
def shutdown():
    camera.stop()
    arduino.stop()

from starlette.middleware.sessions import SessionMiddleware
if not settings.secret_key or settings.secret_key.startswith("REPLACE_WITH"):
    raise RuntimeError("SECRET_KEY must be configured with a long random value.")
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    https_only=settings.session_https_only,
    same_site="lax",
)

@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    if not request.session.get("admin"):
        return RedirectResponse("/login")
    return (PROJECT_ROOT / "app" / "templates" / "dashboard.html").read_text(encoding="utf-8")

@app.get("/login", response_class=HTMLResponse)
def login_page():
    return (PROJECT_ROOT / "app" / "templates" / "login.html").read_text(encoding="utf-8")

@app.post("/api/auth/login")
def login(request: Request, username: str = Form(...), pin: str = Form(...), db: Session = Depends(get_db)):
    user = db.query(AdminUser).filter_by(username=username, status="active").first()
    if not user or user.role != "admin" or not pwd.verify(pin, user.hashed_pin):
        raise HTTPException(status_code=401, detail="Invalid username or PIN")
    request.session["admin"] = user.username
    request.session["admin_id"] = user.id
    request.session["admin_role"] = user.role
    return {"ok": True}

@app.post("/api/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}

@app.get("/api/health")
def health(response: Response):
    database = database_status()
    camera_state = camera.status()
    arduino_state = arduino.status_snapshot()
    ready = database["connected"] and database["migrations_current"]
    devices_ready = bool(camera_state.get("online") and arduino_state.get("connected"))
    response.status_code = 200 if ready else 503
    return {
        "ok": ready,
        "app": settings.app_name,
        "database": {
            "connected": database["connected"],
            "migrations_current": database["migrations_current"],
        },
        "camera": {"online": camera_state.get("online", False)},
        "arduino": {"connected": arduino_state.get("connected", False)},
        "devices_ready": devices_ready,
    }

@app.post("/api/system/shutdown")
def request_system_shutdown(request: Request, _device: None = Depends(require_device)):
    server = getattr(request.app.state, "server", None)
    if server is None:
        raise HTTPException(status_code=503, detail="Graceful shutdown is unavailable for this server runner")
    server.should_exit = True
    return {"ok": True, "message": "Shutdown requested"}


@app.get("/api/status")
def status(request: Request, response: Response):
    require_admin(request)
    response.headers["Cache-Control"] = "no-store"
    return {"camera": camera.status(), "arduino": arduino.status_snapshot(),
            "sensors": arduino.last_sensor, "whatsapp_enabled": settings.whatsapp_enabled}

@app.get("/api/ai/status")
def ai_status(request: Request, response: Response):
    require_admin(request)
    response.headers["Cache-Control"] = "no-store"
    return {"camera": camera.status(), "models": camera.ai.status, "model_details": camera.ai.details,
            "rules": camera.ai.rules.as_dict(), "inference_ms": camera.ai.last_inference_ms}

@app.post("/api/ai/start")
def ai_start(request: Request):
    require_admin(request)
    if not camera.start():
        status = camera.status()
        raise HTTPException(status_code=503, detail=status.get("error") or "Camera did not produce a frame")
    return {"ok": True, "camera": camera.status()}

@app.post("/api/ai/stop")
def ai_stop(request: Request):
    require_admin(request)
    camera.stop()
    return {"ok": True, "camera": camera.status()}

@app.get("/api/ai/camera")
def ai_camera(request: Request, response: Response):
    require_admin(request)
    response.headers["Cache-Control"] = "no-store"
    return camera.status()

@app.get("/api/ai/stream")
def ai_stream(request: Request):
    return stream(request)

@app.get("/api/cameras")
def cameras(request: Request):
    require_admin(request)
    camera.probe()
    return {"available": camera.available, "active": camera.active_index, "status": camera.status()}

@app.post("/api/camera/select/{index}")
def select_camera(index: int, request: Request):
    require_admin(request)
    try:
        camera.select(index)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"ok": True, "active": index, "camera": camera.status()}

@app.post("/api/camera/start")
def start_camera(request: Request):
    require_admin(request)
    if not camera.start():
        status = camera.status()
        raise HTTPException(status_code=503, detail=status.get("error") or "Camera did not produce a frame")
    return {"ok": True, "camera": camera.status()}

@app.post("/api/camera/stop")
def stop_camera(request: Request):
    require_admin(request)
    camera.stop()
    return {"ok": True, "camera": camera.status()}

@app.get("/api/camera/status")
def camera_status(request: Request, response: Response):
    require_admin(request)
    response.headers["Cache-Control"] = "no-store"
    return camera.status()

@app.get("/api/camera/snapshot")
def camera_snapshot(request: Request):
    require_admin(request)
    if not camera.is_online():
        status = camera.status()
        raise HTTPException(status_code=503, detail=status.get("error") or "No fresh camera frame is available")
    data = camera.snapshot()
    if not data:
        raise HTTPException(status_code=503, detail="No fresh camera frame is available")
    return StreamingResponse(iter([data]), media_type="image/jpeg")

@app.get("/api/camera/stream")
def stream(request: Request):
    require_admin(request)
    if not camera.is_online():
        status = camera.status()
        raise HTTPException(status_code=503, detail=status.get("error") or "No fresh camera frame is available")
    def frames():
        # MJPEG is more broadly reliable than browser WebSockets for a local
        # laptop camera, and the source image is never served from storage.
        while camera.is_running() and camera.is_online():
            data = camera.jpeg()
            if data:
                yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + data + b"\r\n"
            else:
                break
            time.sleep(0.05)
    return StreamingResponse(frames(), media_type="multipart/x-mixed-replace; boundary=frame")

@app.get("/api/events")
def events(request: Request, limit: int = 100, db: Session = Depends(get_db)):
    require_admin(request)
    rows = (
        db.query(Event)
        .options(joinedload(Event.user))
        .order_by(Event.created_at.desc())
        .limit(min(limit, 500))
        .all()
    )
    return [{"id": e.id, "created_at": dashboard_time(e.created_at), "type": e.event_type,
             "event_type": e.event_type, "model_result": (e.metadata_json or {}).get("model_result"),
             "severity": e.severity, "description": e.description, "camera_id": e.camera_id,
             "confidence": float(e.confidence) if e.confidence is not None else None,
             "detection_class": e.detection_class,
             "bounding_box": (e.metadata_json or {}).get("box"),
             "user_id": e.user_id,
             "verification_status": e.verification_status, "notified": e.notified,
             **_association_fields(e),
             "photo_url": f"/api/events/{e.id}/evidence/photo" if _evidence_path(e, "photo") else None,
             "video_url": f"/api/events/{e.id}/evidence/video" if _evidence_path(e, "video") else None,
             "thumbnail_url": f"/api/events/{e.id}/evidence/thumbnail" if _evidence_path(e, "thumbnail") else None}
            for e in rows]

@app.get("/api/ai/events")
def ai_events(request: Request, limit: int = 100, db: Session = Depends(get_db)):
    return events(request=request, limit=limit, db=db)

@app.get("/api/events/{event_id}")
def event_detail(event_id: int, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    item = db.get(Event, event_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return {
        "id": item.id, "event_type": item.event_type, "description": item.description,
        "model_result": (item.metadata_json or {}).get("model_result"),
        "captured_at": (item.metadata_json or {}).get("captured_at"),
        "severity": item.severity, "camera_id": item.camera_id,
        "confidence": float(item.confidence) if item.confidence is not None else None,
        "detection_class": item.detection_class,
        "bounding_box": (item.metadata_json or {}).get("box"),
        "user_id": item.user_id,
        "verification_status": item.verification_status, "created_at": dashboard_time(item.created_at),
        **_association_fields(item),
        "metadata": item.metadata_json or {},
        "photo_url": f"/api/events/{item.id}/evidence/photo" if _evidence_path(item, "photo") else None,
        "video_url": f"/api/events/{item.id}/evidence/video" if _evidence_path(item, "video") else None,
        "thumbnail_url": f"/api/events/{item.id}/evidence/thumbnail" if _evidence_path(item, "thumbnail") else None,
    }

@app.get("/api/ai/events/{event_id}")
def ai_event_detail(event_id: int, request: Request, db: Session = Depends(get_db)):
    return event_detail(event_id, request, db)

@app.put("/api/events/{event_id}/verification")
def update_event_verification(
    event_id: int,
    payload: EventVerificationUpdate,
    request: Request,
    db: Session = Depends(get_db),
):
    """Administrator review for AI-generated (especially weapon) alerts."""
    require_admin(request)
    reviewer_id = request.session.get("admin_id")
    result = review_event(db, event_id, payload.verification_status, reviewer_id, payload.note)
    if result is None:
        raise HTTPException(status_code=404, detail="Event not found")
    item, review = result
    camera.update_latest_event_review(event_id, item.verification_status)
    return {"ok": True, "event_id": event_id, "verification_status": item.verification_status,
            "review_id": review.id, "alert_status": "closed" if item.verification_status == "dismissed" else "acknowledged"}

@app.post("/api/ai/events/{event_id}/verify")
def ai_verify_event(
    event_id: int,
    payload: EventVerificationUpdate,
    request: Request,
    db: Session = Depends(get_db),
):
    require_admin(request)
    reviewer_id = request.session.get("admin_id")
    result = review_event(db, event_id, "confirmed", reviewer_id, payload.note)
    if result is None:
        raise HTTPException(status_code=404, detail="Event not found")
    item, review = result
    camera.update_latest_event_review(event_id, item.verification_status)
    return {"ok": True, "event_id": event_id, "verification_status": item.verification_status,
            "review_id": review.id, "alert_status": "acknowledged"}

@app.post("/api/ai/events/{event_id}/dismiss")
def ai_dismiss_event(event_id: int, request: Request, db: Session = Depends(get_db), payload: EventDismissal | None = None):
    require_admin(request)
    reviewer_id = request.session.get("admin_id")
    result = review_event(db, event_id, "dismissed", reviewer_id, payload.note if payload else None)
    if result is None:
        raise HTTPException(status_code=404, detail="Event not found")
    item, review = result
    camera.update_latest_event_review(event_id, item.verification_status)
    return {"ok": True, "event_id": event_id, "verification_status": item.verification_status,
            "review_id": review.id, "alert_status": "closed"}

@app.get("/api/events/{event_id}/evidence/{kind}")
def event_evidence(event_id: int, kind: str, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    item = db.get(Event, event_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Event not found")
    path = _evidence_path(item, kind)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="Evidence is unavailable")
    return FileResponse(path, content_disposition_type="inline")

@app.get("/api/ai/events/{event_id}/evidence")
def ai_event_evidence(event_id: int, request: Request, kind: str = "photo", db: Session = Depends(get_db)):
    return event_evidence(event_id, kind, request, db)

@app.delete("/api/events/{event_id}")
def delete_event(event_id: int, request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    item = db.get(Event, event_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Event not found")
    paths = [_evidence_path(item, kind) for kind in ("photo", "video", "thumbnail")]
    db.delete(item)
    db.commit()
    camera.clear_latest_event(event_id)
    removed = 0
    for path in paths:
        if path and path.exists():
            try:
                path.unlink()
                removed += 1
            except OSError:
                pass
    return {"ok": True, "event_id": event_id, "evidence_files_removed": removed}

@app.post("/api/evidence/retention")
def apply_evidence_retention(
    request: Request,
    days: int = Query(default=settings.evidence_retention_days, ge=1, le=3650),
    db: Session = Depends(get_db),
):
    require_admin(request)
    result = camera.cleanup_evidence(days, db=db)
    return {"ok": not result["errors"], "retention_days": days, **result}

@app.get("/api/analytics")
def analytics(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    rows = db.query(Event).order_by(Event.created_at.desc()).limit(500).all()
    counts = {}
    for e in rows: counts[e.event_type] = counts.get(e.event_type,0)+1
    return {"labels":list(counts.keys()),"values":list(counts.values()),"total":len(rows)}

@app.get("/api/access-logs")
def access_logs(request: Request, limit: int = Query(default=200, ge=1, le=500), db: Session = Depends(get_db)):
    """Return real MySQL-backed authentication/access history for the dashboard."""
    require_admin(request)
    rows = (
        db.query(AccessLog, User)
        .outerjoin(User, User.id == AccessLog.user_id)
        .order_by(AccessLog.created_at.desc())
        .limit(limit)
        .all()
    )
    result = []
    failure_reasons = {
        "granted": None,
        "denied": "Authentication failed",
        "locked_out": "Authentication locked out",
        "error": "Access audit error",
    }
    for access, user in rows:
        result.append({
            "id": access.id,
            "user_id": access.user_id,
            "user_name": user.full_name if user else None,
            "authentication_method": "fingerprint+pin",
            "result": "success" if access.access_result == "granted" else access.access_result,
            "failure_reason": failure_reasons.get(access.access_result),
            "timestamp": dashboard_time(access.created_at),
            "access_result": access.access_result,
            "fingerprint_verified": access.fingerprint_verified,
            "pin_verified": access.pin_verified,
            "door_status": access.door_status,
        })
    return result

@app.get("/api/media/{filename}")
def media(filename: str, request: Request):
    require_admin(request)
    safe_name = Path(filename).name
    for folder in (settings.captures_dir, settings.recordings_dir, settings.thumbnails_dir):
        for candidate in folder.rglob(safe_name):
            if candidate.is_file():
                return FileResponse(candidate, content_disposition_type="inline")
    raise HTTPException(status_code=404, detail="Media not found")

@app.post("/api/access/unlock")
def manual_unlock(request: Request):
    require_admin(request)
    arduino.unlock()
    return {"ok": False, "message":"Two-factor authentication is required; no unlock was requested"}

@app.get("/api/access/credentials")
def credentials(request: Request, db: Session = Depends(get_db)):
    require_admin(request)
    from app.models import User
    return [{"id": x.id, "type": "fingerprint", "value": x.fingerprint_template_id,
             "label": x.full_name, "enabled": x.status == "active" and x.fingerprint_enrolled}
            for x in db.query(User).filter(User.fingerprint_template_id.is_not(None)).all()]

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host=settings.host, port=settings.port)







