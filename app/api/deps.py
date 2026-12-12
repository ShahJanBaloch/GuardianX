import hmac

from fastapi import HTTPException, Request, WebSocket

from app.config import settings


def require_admin(request: Request) -> str:
    username = request.session.get("admin")
    if not username or request.session.get("admin_role") != "admin":
        raise HTTPException(status_code=401, detail="Admin login required")
    return username


def require_device(request: Request) -> None:
    token = request.headers.get("x-device-token", "")
    if not settings.device_api_token or not hmac.compare_digest(token, settings.device_api_token):
        raise HTTPException(status_code=401, detail="Device authentication required")


def get_face_service(request: Request):
    return request.app.state.camera.ai.face


def websocket_admin(websocket: WebSocket) -> bool:
    return bool(websocket.session.get("admin"))
