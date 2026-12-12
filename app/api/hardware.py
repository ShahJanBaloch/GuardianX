"""Administrator-protected Arduino serial management endpoints."""

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import require_admin
from app.api.schemas import SerialPortSelect
from app.hardware import arduino_service


router = APIRouter(prefix="/api/hardware", tags=["hardware"])


@router.get("/ports")
def list_serial_ports(_admin: str = Depends(require_admin)):
    return {
        "selected": arduino_service.configured_port,
        "ports": arduino_service.discover_ports(),
    }


@router.get("/status")
def hardware_status(_admin: str = Depends(require_admin)):
    return arduino_service.status_snapshot()


@router.post("/port")
def select_serial_port(payload: SerialPortSelect, _admin: str = Depends(require_admin)):
    try:
        return arduino_service.select_port(payload.port)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/connect")
def reconnect_serial(_admin: str = Depends(require_admin)):
    arduino_service.reconnect()
    return arduino_service.status_snapshot()


@router.post("/alarm-reset")
def reset_hardware_alarm(_admin: str = Depends(require_admin)):
    if not arduino_service.reset_alarm():
        raise HTTPException(
            status_code=503,
            detail="The connected firmware does not support remote alarm reset; clear the alarm at the panel",
        )
    return {"ok": True, "message": "Authenticated alarm reset request sent"}
