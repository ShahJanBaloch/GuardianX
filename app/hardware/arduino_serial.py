"""Fail-closed USB serial bridge for the GUARDIAN-X Mega controller.

The Mega emits newline-delimited JSON at 115200 baud. This worker is the
trusted application endpoint: it resolves fingerprint IDs against MySQL,
verifies PINs against bcrypt hashes, and sends an AUTH_RESULT before the Mega
can unlock. Plaintext PINs are never logged or persisted.
"""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable

from passlib.context import CryptContext
from passlib.exc import UnknownHashError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError

from app.config import settings
from app.database import SessionLocal
from app.models import AccessLog, AuthenticationLog, SystemLog, User
from app.services.auth_flow import ChallengeStore
from app.services.events import create_event
from app.services.face_profiles import load_face_gallery
from app.services.security_state import SecurityState
from app.hardware.serial_protocol import (
    FrameBuffer,
    MAX_FRAME_BYTES,
    MAX_FRAME_PAYLOAD_BYTES,
    decode_frame,
    encode_frame,
    valid_request_id,
    validate_inbound,
)


pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")


class ArduinoService:
    """USB serial worker; every unlock requires a current two-factor grant."""

    def __init__(self):
        self.serial = None
        self.thread: threading.Thread | None = None
        self.running = False
        self.status = "disconnected"
        self.configured_port = settings.arduino_port.strip() or "auto"
        self.active_port: str | None = None
        self.last_error: str | None = None
        self.last_sensor: dict[str, Any] = {}
        self.last_message_at = 0.0
        self.last_heartbeat_at = 0.0
        self.lock = threading.Lock()
        self._state_lock = threading.RLock()
        self._frame_buffer = FrameBuffer(MAX_FRAME_PAYLOAD_BYTES)
        self.challenges = ChallengeStore(settings.access_challenge_ttl)
        self.security = SecurityState(settings.access_lockout_seconds, settings.threat_clear_seconds)
        self.pending_user_id: int | None = None
        self.pending_fingerprint_id: int | None = None
        self.pending_request_id: str | None = None
        self.pending_challenge_id: str | None = None
        self.pending_since = 0.0
        self.enrollment_user_id: int | None = None
        self.enrollment_template_id: int | None = None
        self.enrollment_started_at = 0.0
        self.consecutive_failures = 0
        self._last_fingerprint_event: tuple[int, float] | None = None
        self._last_lockout_event = 0.0
        self.sensor_observer: Callable[[dict[str, Any]], None] | None = None
        self.event_observer: Callable[..., object] | None = None
        self.face_gallery_observer: Callable[[list[dict[str, Any]]], object] | None = None

    def start(self):
        with self._state_lock:
            if self.running:
                return
            self.running = True
        self.thread = threading.Thread(target=self._run, name="guardianx-arduino", daemon=True)
        self.thread.start()

    @staticmethod
    def discover_ports() -> list[dict[str, Any]]:
        """Return serial ports, ranking Arduino-compatible USB devices first."""
        try:
            from serial.tools import list_ports
        except ImportError:
            return []
        ports = []
        for item in list_ports.comports():
            description = item.description or ""
            manufacturer = item.manufacturer or ""
            text = f"{description} {manufacturer} {item.hwid}".lower()
            likely = any(token in text for token in ("arduino", "mega", "ch340", "usb serial", "usb-sio", "2341:"))
            ports.append({
                "port": item.device,
                "description": description,
                "manufacturer": manufacturer,
                "hwid": item.hwid,
                "likely_arduino": likely,
            })
        return sorted(ports, key=lambda item: (not item["likely_arduino"], item["port"]))

    def _preferred_port(self) -> str | None:
        configured = self.configured_port.strip()
        if configured and configured.lower() != "auto":
            return configured
        ports = self.discover_ports()
        likely = [item for item in ports if item["likely_arduino"]]
        return likely[0]["port"] if likely else None

    def select_port(self, port: str) -> dict[str, Any]:
        """Select `auto` or an explicit COM/device path and reconnect safely."""
        selected = (port or "").strip()
        if not selected or len(selected) > 80 or any(ord(c) < 32 for c in selected):
            raise ValueError("invalid serial port")
        if selected.lower() != "auto" and not (selected.upper().startswith("COM") or selected.startswith("/dev/")):
            raise ValueError("serial port must be auto, COM<n>, or /dev/tty*")
        with self._state_lock:
            self._send({"type": "LOCK_DOOR"})
            self.configured_port = selected
            self._close_serial_locked("port selection changed")
        return self.status_snapshot()

    def reconnect(self):
        with self._state_lock:
            self._send({"type": "LOCK_DOOR"})
            self._close_serial_locked("manual reconnect requested")
        if not self.running:
            self.start()

    def set_sensor_observer(self, observer: Callable[[dict[str, Any]], None] | None):
        """Attach the surveillance context sink without coupling serial to camera code."""
        self.sensor_observer = observer

    def set_event_observer(self, observer: Callable[..., object] | None):
        self.event_observer = observer

    def set_face_gallery_observer(self, observer: Callable[[list[dict[str, Any]]], object] | None):
        self.face_gallery_observer = observer

    def _publish_sensor(self, message: dict[str, Any]):
        if self.sensor_observer is None:
            return
        try:
            self.sensor_observer(dict(message))
        except Exception as exc:
            self.last_error = f"sensor observer failed: {exc}"

    def status_snapshot(self) -> dict[str, Any]:
        with self._state_lock:
            return {
                "status": self.status,
                "configured_port": self.configured_port,
                "active_port": self.active_port,
                "baud": settings.arduino_baud,
                "connected": bool(self.serial and getattr(self.serial, "is_open", False)),
                "last_message_age_seconds": None if not self.last_message_at else max(0.0, time.monotonic() - self.last_message_at),
                "last_heartbeat_age_seconds": None if not self.last_heartbeat_at else max(0.0, time.monotonic() - self.last_heartbeat_at),
                "last_error": self.last_error,
                "sensors": dict(self.last_sensor),
                "pending_user_id": self.pending_user_id,
                "enrollment_template_id": self.enrollment_template_id,
                "failed_attempts": self.consecutive_failures,
                "security": self.security.snapshot(),
            }

    def _close_serial_locked(self, reason: str | None = None):
        serial_obj = self.serial
        self.serial = None
        self.active_port = None
        if serial_obj:
            try:
                serial_obj.close()
            except Exception:
                pass
        self.pending_user_id = None
        self.pending_fingerprint_id = None
        self.pending_request_id = None
        self.pending_challenge_id = None
        self.pending_since = 0.0
        self.challenges.clear()
        self.enrollment_user_id = None
        self.enrollment_template_id = None
        self.enrollment_started_at = 0.0
        self._frame_buffer = FrameBuffer(MAX_FRAME_PAYLOAD_BYTES)
        self.last_heartbeat_at = 0.0
        if reason:
            self.last_error = reason
        self.status = "disconnected"

    def _connect(self):
        port = self._preferred_port()
        if not port:
            with self._state_lock:
                self.status = "disconnected (no serial port detected)"
            return False
        try:
            import serial

            with self._state_lock:
                if self.serial and self.serial.is_open:
                    return True
                self.status = f"connecting {port}"
            serial_obj = serial.Serial(port, settings.arduino_baud, timeout=0.25, write_timeout=1)
            # Mega resets when its USB serial port opens. Give setup() time to
            # finish before accepting protocol traffic.
            time.sleep(2)
            with self._state_lock:
                self.serial = serial_obj
                self.active_port = port
                self.status = "connected"
                self.last_error = None
                self.last_message_at = time.monotonic()
                self.last_heartbeat_at = self.last_message_at
            return True
        except Exception as exc:
            with self._state_lock:
                self.status = f"disconnected: {exc}"
                self.last_error = str(exc)
                self.serial = None
                self.active_port = None
            return False

    def _send(self, payload: dict[str, Any]) -> bool:
        """Send one framed JSON object; failures leave the bridge fail-closed."""
        try:
            data = encode_frame(payload)
        except ValueError:
            return False
        with self.lock:
            if not self.serial or not self.serial.is_open:
                return False
            try:
                self.serial.write(data)
                self.serial.flush()
                return True
            except Exception as exc:
                self.status = f"serial write error: {exc}"
                self.last_error = str(exc)
                return False

    def start_enrollment(self, user_id: int) -> int:
        """Reserve an unused R307 slot and ask the Mega to capture it."""
        db = SessionLocal()
        try:
            user = db.get(User, user_id)
            if user is None or user.status == "disabled":
                raise ValueError("User cannot be enrolled")
            used = {int(value) for (value,) in db.query(User.fingerprint_template_id).filter(
                User.fingerprint_template_id.is_not(None)
            ).all()}
            template_id = next((candidate for candidate in range(1, 128) if candidate not in used), None)
            if template_id is None:
                raise RuntimeError("No R307 template slots are available")
            self.enrollment_user_id = user_id
            self.enrollment_template_id = template_id
            self.enrollment_started_at = time.monotonic()
            if not self._send({"type": "ENROLL_START", "fingerprint_id": template_id}):
                self.enrollment_user_id = None
                self.enrollment_template_id = None
                raise RuntimeError("Arduino is not connected")
            return template_id
        finally:
            db.close()

    def cancel_enrollment(self):
        self._send({"type": "ENROLL_CANCEL"})
        with self._state_lock:
            self.enrollment_user_id = None
            self.enrollment_template_id = None
            self.enrollment_started_at = 0.0

    def unlock(self, seconds=None):
        """Deprecated manual route: never bypass the two-factor state machine."""
        # A bare unlock command is intentionally rejected by the Mega. Keep
        # this method for compatibility with the existing admin endpoint, but
        # send only a safe display message rather than an unlock request.
        self._send({"type": "DISPLAY", "line1": "AUTH REQUIRED", "line2": "Scan fingerprint"})

    def reset_alarm(self) -> bool:
        """Request the firmware's latched-alarm reset from an authenticated admin."""
        return self._send({"type": "ALARM_RESET"})

    def _clear_pending(self) -> None:
        self.pending_user_id = None
        self.pending_fingerprint_id = None
        self.pending_request_id = None
        self.pending_challenge_id = None
        self.pending_since = 0.0

    def _deny(self, request_id: str, reason: str, challenge_id: str | None = None) -> None:
        payload = {"type": "AUTH_RESULT", "success": False, "request_id": request_id, "reason": reason}
        if challenge_id:
            payload["challenge_id"] = challenge_id
        self._send(payload)

    def _sync_security_status(self) -> None:
        self._send({"type": "SYSTEM_STATUS", "access_enabled": not self.security.access_blocked()})

    def report_threat(self, details: dict[str, Any] | None = None) -> dict[str, Any]:
        transitioned, threat_id = self.security.report_threat()
        if transitioned:
            self._clear_pending()
            self._send({"type": "SYSTEM_STATUS", "access_enabled": False})
            self._send({"type": "LOCK_DOOR"})
            self._send({
                "type": "THREAT_LOCKOUT",
                "threat_id": threat_id,
                "duration_ms": settings.access_lockout_seconds * 1000,
            })
        return {"transitioned": transitioned, "threat_id": threat_id, **self.security.snapshot()}

    def _record_auth(self, user_id: int | None, result: str, reason: str | None = None,
                     fingerprint_verified: bool = False, pin_verified: bool = False) -> bool:
        db = SessionLocal()
        try:
            with db.begin():
                db.add(AuthenticationLog(
                    user_id=user_id,
                    authentication_method="fingerprint+pin",
                    result=result,
                    failure_reason=reason,
                ))
                access_result = "granted" if result == "success" else "locked_out" if result == "locked_out" else "denied"
                db.add(AccessLog(
                    user_id=user_id,
                    access_result=access_result,
                    fingerprint_verified=fingerprint_verified,
                    pin_verified=pin_verified,
                    door_status="closed",
                ))
        except Exception as exc:
            db.rollback()
            self.last_error = f"database auth transaction failed: {exc}"
            return False
        finally:
            db.close()
        return True

    def _record_event(self, event_type: str, description: str, severity: str = "info", user_id=None, metadata=None):
        details = {"source": "hardware", "model_result": {"type": "hardware", "result": event_type}, **(metadata or {})}
        if self.event_observer is not None:
            try:
                self.event_observer(event_type, description, severity, user_id, details)
                return
            except Exception as exc:
                self.last_error = f"event observer failed: {exc}"
        db = SessionLocal()
        try:
            create_event(db, event_type, description, severity, user_id=user_id, metadata=details)
        except Exception as exc:
            db.rollback()
            self.last_error = f"database event transaction failed: {exc}"
        finally:
            db.close()

    def _handle(self, msg: Any):
        valid, reason = validate_inbound(msg)
        if not valid:
            self.last_error = f"invalid Arduino message: {reason}"
            return
        self.last_message_at = time.monotonic()
        typ = msg["type"]

        if typ == "HEARTBEAT":
            self.last_heartbeat_at = time.monotonic()
            self._send({"type": "HEARTBEAT_ACK"})
            self._sync_security_status()
            return
        if typ == "SYSTEM_READY":
            self.status = "ready"
            self._sync_security_status()
            return
        if typ == "HARDWARE_STATUS":
            self.last_sensor.update({k: v for k, v in msg.items() if k != "type"})
            return
        if typ == "HARDWARE_FAULT":
            self.last_error = "Arduino reported a hardware fault"
            self._record_event("hardware_fault", "Arduino reported a hardware fault", "warning")
            return
        if typ == "MOTION_DETECTED":
            self.last_sensor["motion"] = True
            self._publish_sensor(msg)
            self._record_event("motion_detected", "PIR motion detected", "info", metadata={"class_name": "pir_motion"})
            return
        if typ == "DOOR_CLOSED":
            self.last_sensor["door"] = "closed"
            self._publish_sensor(msg)
            return
        if typ == "DOOR_OPENED":
            authorized = bool(msg.get("authorized", False))
            self.last_sensor["door"] = "open"
            self._publish_sensor(msg)
            if not authorized:
                self._record_event(
                    "unauthorized_entry", "Door opened without an active authorized unlock", "critical",
                    metadata={"class_name": "reed_switch", "confidence": None},
                )
            return
        if typ in {"UNAUTHORIZED_ENTRY", "ALARM_ON"}:
            self.last_sensor["alarm_latched"] = True
            self._publish_sensor(msg)
            if typ == "UNAUTHORIZED_ENTRY":
                self._record_event(
                    "unauthorized_entry", "Door opened without an active authorized unlock", "critical",
                    metadata={"class_name": "reed_switch", "confidence": None},
                )
            return
        if typ == "DOOR_OPENED_AFTER_UNLOCK":
            self.last_sensor["alarm_latched"] = True
            self._publish_sensor(msg)
            self._record_event("door_opened_after_unlock", "Door opened after the authorized unlock window", "warning")
            return
        if typ == "ALARM_RESET_ACK":
            self.last_sensor["alarm_latched"] = False
            self._publish_sensor(msg)
            return
        if typ == "AUTH_FAILED":
            self._publish_sensor(msg)
            return
        if typ == "FINGERPRINT_FAILED":
            request_id = msg["request_id"]
            if not self.challenges.reserve(request_id):
                return
            self._record_auth(None, "failure", "Fingerprint not recognized")
            self._authentication_failure(None, "Fingerprint not recognized")
            self._deny(request_id, "FINGERPRINT_UNKNOWN")
            return
        if typ == "FINGERPRINT_MATCH":
            template_id = msg["fingerprint_id"]
            request_id = msg["request_id"]
            if not self.challenges.reserve(request_id):
                return
            now = time.monotonic()
            if self._last_fingerprint_event and self._last_fingerprint_event[0] == template_id and now - self._last_fingerprint_event[1] < 0.75:
                return
            self._last_fingerprint_event = (template_id, now)
            if self.security.access_blocked(now):
                self._record_auth(None, "locked_out", "Authentication is locked by an active security state")
                self._deny(request_id, "ACCESS_BLOCKED")
                return
            db = SessionLocal()
            try:
                user = db.query(User).filter_by(
                    fingerprint_template_id=template_id,
                    fingerprint_enrolled=True,
                    status="active",
                ).one_or_none()
                if user is None:
                    self._record_auth(None, "failure", "Fingerprint not authorized")
                    self._authentication_failure(None, "Fingerprint not authorized")
                    self._deny(request_id, "FINGERPRINT_UNKNOWN")
                    return
                challenge_id = self.challenges.issue_reserved(user.id, request_id)
                if challenge_id is None:
                    self._deny(request_id, "DUPLICATE_REQUEST")
                    return
                self.pending_fingerprint_id = template_id
                self.pending_request_id = request_id
                self.pending_challenge_id = challenge_id
                self.pending_user_id = user.id
                self.pending_since = now
                self._send({
                    "type": "AUTH_CHALLENGE",
                    "request_id": request_id,
                    "challenge_id": challenge_id,
                    "expires_ms": settings.access_challenge_ttl * 1000,
                })
            except SQLAlchemyError as exc:
                self.last_error = f"database fingerprint lookup failed: {exc}"
                self._clear_pending()
                self._deny(request_id, "DATABASE_UNAVAILABLE")
            finally:
                db.close()
            return
        if typ == "PIN_SUBMITTED":
            self._handle_pin(msg)
            return
        if typ == "ENROLL_SUCCESS":
            self._complete_enrollment(msg.get("fingerprint_id"))
            return
        if typ == "ENROLL_FAILED":
            self.cancel_enrollment()
            return
        if typ in {"ENROLL_REJECTED", "ENROLL_CANCEL_ACK"}:
            self.enrollment_user_id = None
            self.enrollment_template_id = None
            self.enrollment_started_at = 0.0
            return

    def _handle_pin(self, message: dict[str, Any]):
        pin_value = message.get("pin")
        request_id = message.get("request_id")
        challenge_id = message.get("challenge_id")
        user_id = self.challenges.consume(challenge_id, request_id)
        self._clear_pending()
        if user_id is None:
            if valid_request_id(request_id):
                self._deny(request_id, "INVALID_CHALLENGE", challenge_id)
            return
        if not isinstance(pin_value, str) or not pin_value.isdigit() or not 4 <= len(pin_value) <= 8:
            self._record_auth(user_id, "failure", "Invalid PIN shape", fingerprint_verified=True)
            self._authentication_failure(user_id, "Invalid PIN shape")
            self._deny(request_id, "INVALID_PIN", challenge_id)
            return
        with self.security.decision_lock:
            if self.security.access_blocked():
                self._record_auth(user_id, "locked_out", "Authentication is locked by an active security state", fingerprint_verified=True)
                self._deny(request_id, "ACCESS_BLOCKED", challenge_id)
                return
            db = SessionLocal()
            user = None
            database_error = False
            try:
                user = db.query(User).filter_by(id=user_id, status="active").one_or_none()
                valid = bool(user and pwd.verify(pin_value, user.pin_hash))
            except (UnknownHashError, ValueError, TypeError):
                valid = False
            except SQLAlchemyError as exc:
                database_error = True
                valid = False
                self.last_error = f"database PIN verification failed: {exc}"
            finally:
                db.close()
            if database_error:
                self._deny(request_id, "DATABASE_UNAVAILABLE", challenge_id)
                return
            if valid and user:
                self.security.reset_failures()
                self.consecutive_failures = 0
                if not self._record_auth(user.id, "success", fingerprint_verified=True, pin_verified=True):
                    self._authentication_failure(user.id, "Database audit transaction failed")
                    self._deny(request_id, "AUDIT_UNAVAILABLE", challenge_id)
                    return
                self._record_event("access_granted", f"Access granted to {user.full_name}", "info", user.id)
                self._send({
                    "type": "AUTH_RESULT",
                    "success": True,
                    "request_id": request_id,
                    "challenge_id": challenge_id,
                    "name": user.full_name[:16],
                })
            else:
                self._record_auth(user_id, "failure", "PIN verification failed", fingerprint_verified=True, pin_verified=False)
                self._authentication_failure(user_id, "PIN verification failed")
                self._deny(request_id, "INVALID_PIN", challenge_id)

    def _authentication_failure(self, user_id: int | None, reason: str) -> bool:
        locked = self.security.register_failure(settings.auth_failure_threshold)
        self.consecutive_failures = self.security.snapshot()["consecutive_failures"]
        self._record_event(
            "authentication_failure", reason, "warning", user_id,
            {"class_name": "authentication", "failure_count": self.consecutive_failures, "confidence": None},
        )
        if locked:
            self._record_event(
                "access_denial",
                f"Access denied after {self.consecutive_failures} consecutive authentication failures",
                "critical", user_id,
                {"class_name": "authentication", "failure_count": self.consecutive_failures,
                 "threshold": settings.auth_failure_threshold, "confidence": None},
            )
            self._send({"type": "ACCESS_LOCKOUT", "duration_ms": settings.access_lockout_seconds * 1000})
        return locked

    def _complete_enrollment(self, raw_template_id: Any):
        try:
            template_id = int(raw_template_id)
        except (TypeError, ValueError):
            return
        if template_id != self.enrollment_template_id or self.enrollment_user_id is None:
            return
        db = SessionLocal()
        try:
            user = db.get(User, self.enrollment_user_id)
            if user is None or user.status == "disabled":
                return
            duplicate = db.query(User).filter(
                User.fingerprint_template_id == template_id,
                User.id != user.id,
            ).first()
            if duplicate:
                return
            user.fingerprint_template_id = template_id
            user.fingerprint_enrolled = True
            user.fingerprint_enrolled_at = db.execute(select(func.current_timestamp(6))).scalar_one()
            user.status = "active"
            db.add(SystemLog(component="hardware", status="info", message=f"Fingerprint enrollment completed for user {user.id}"))
            db.commit()
            if self.face_gallery_observer is not None:
                try:
                    self.face_gallery_observer(load_face_gallery(db))
                except Exception as exc:
                    self.last_error = f"user activated but face gallery refresh failed: {exc}"
        except Exception as exc:
            db.rollback()
            self.last_error = f"database enrollment transaction failed: {exc}"
            self._send({"type": "DISPLAY", "line1": "ENROLLMENT ERROR", "line2": "Try again"})
        finally:
            db.close()
            self.enrollment_user_id = None
            self.enrollment_template_id = None
            self.enrollment_started_at = 0.0

    def _run(self):
        while self.running:
            if self.serial is None:
                if not self._connect():
                    time.sleep(settings.arduino_reconnect_seconds)
                    continue
            try:
                raw = self.serial.read(MAX_FRAME_BYTES + 1)
                if raw:
                    for frame in self._frame_buffer.feed(raw):
                        try:
                            self._handle(decode_frame(frame))
                        except ValueError as exc:
                            self.last_error = f"invalid Arduino frame: {exc}"
                if self.enrollment_started_at and time.monotonic() - self.enrollment_started_at > settings.arduino_enrollment_timeout:
                    self.cancel_enrollment()
                    self.last_error = "fingerprint enrollment timed out"
                if self.pending_since and time.monotonic() - self.pending_since > settings.access_challenge_ttl:
                    self._clear_pending()
                cleared_threat = self.security.refresh_threat()
                if cleared_threat:
                    self._sync_security_status()
                    self._record_event("threat_cleared", "AI threat state cleared after the configured quiet interval", "info", metadata={"threat_id": cleared_threat})
                if self.last_heartbeat_at and time.monotonic() - self.last_heartbeat_at > settings.arduino_heartbeat_timeout:
                    with self._state_lock:
                        self._close_serial_locked("Arduino heartbeat timeout")
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
                # Drop malformed frames; the Mega remains fail-locked.
                continue
            except Exception as exc:
                with self._state_lock:
                    self._close_serial_locked(f"serial error: {exc}")

    def stop(self):
        with self._state_lock:
            self._send({"type": "LOCK_DOOR"})
            self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        with self._state_lock:
            self._close_serial_locked("service stopped")


# One process-wide bridge is shared by the API routes and the application
# lifecycle. This avoids a second serial worker opening the same COM port.
arduino_service = ArduinoService()
