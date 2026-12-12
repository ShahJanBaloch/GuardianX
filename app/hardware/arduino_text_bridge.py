"""USB serial bridge for the GUARDIAN-X Mega controller (plain-text protocol).

The user's Arduino Mega firmware prints newline-delimited *plain text* status
messages at 9600 baud (it cannot be changed).  This worker reads that text,
maps it to security events, and persists them to the guardian_x MySQL database
so the FastAPI dashboard can display real-time hardware status.

No Arduino code is modified.  The bridge is fail-closed: if the serial port is
unavailable it reports disconnected and keeps retrying.
"""

from __future__ import annotations

import re
import threading
import time
from typing import Any, Callable, Optional

import serial
from sqlalchemy import func, select

from app.config import settings
from app.database import SessionLocal
from app.models import AccessLog, SecurityEvent, SystemLog, User

MIN_SLOT_ID = 1
MAX_SLOT_ID = 127  # firmware MAX_FINGER_ID
LOCKOUT_SECONDS = 10  # firmware LOCKOUT_TIME


class ArduinoTextBridge:
    """Reads plain-text serial lines from the Arduino and logs them to MySQL."""

    def __init__(self):
        self.serial: Optional[serial.Serial] = None
        self.thread: Optional[threading.Thread] = None
        self.running = False
        self.status = "disconnected"
        self.configured_port = settings.arduino_port.strip() or "auto"
        self.active_port: Optional[str] = None
        self.last_error: Optional[str] = None
        self.last_message_at = 0.0
        self.last_heartbeat_at = 0.0
        self.lock = threading.Lock()
        self._state_lock = threading.RLock()

        self.last_sensor: dict[str, Any] = {}
        self.consecutive_failures = 0
        self.door_open = False
        self.door_armed = False
        self.door_alarm_active = False
        self.system_state = "AUTHENTICATION"
        self.lockout_started_at = 0.0

        # Frontend-triggered enrollment (serial command E<slot>).
        self.enrollment_user_id: Optional[int] = None
        self.enrollment_template_id: Optional[int] = None
        self.enrollment_started_at = 0.0
        self.enrollment_error: Optional[str] = None
        self._enrollment_seen_id: Optional[int] = None
        self._clearing_slot: Optional[int] = None
        self._known_used_slots: set[int] = set()

        # Access attribution: firmware prints "FINGERPRINT MATCHED." then "USER ID: n".
        self.pending_template_id: Optional[int] = None
        self.pending_user_id: Optional[int] = None
        self._awaiting_user_id = False

        self.sensor_observer: Optional[Callable[[dict[str, Any]], None]] = None
        self.event_observer: Optional[Callable[..., object]] = None
        self.face_gallery_observer: Optional[Callable[[list[dict[str, Any]]], object]] = None

        # Regex parsers for Arduino plain-text output
        self._re_user_id = re.compile(r"^USER ID:\s*(\d+)$", re.IGNORECASE)
        self._re_attempt = re.compile(r"ATTEMPT:\s*(\d+)", re.IGNORECASE)
        self._re_reason = re.compile(r"ACCESS DENIED:\s*(.+)", re.IGNORECASE)
        self._re_reason_unknown = re.compile(r"UNKNOWN FINGERPRINT", re.IGNORECASE)
        self._re_reason_pin_not_reg = re.compile(r"USER PIN NOT REGISTERED", re.IGNORECASE)
        self._re_reason_incorrect = re.compile(r"INCORRECT PIN", re.IGNORECASE)

    # ------------------------------------------------------------------ #
    # Lifecycle
    # ------------------------------------------------------------------ #
    def start(self):
        with self._state_lock:
            if self.running:
                return
            self.running = True
        self.thread = threading.Thread(target=self._run, name="guardianx-arduino-text", daemon=True)
        self.thread.start()

    def stop(self):
        with self._state_lock:
            self.running = False
        if self.thread:
            self.thread.join(timeout=2)
        self._close_serial("service stopped")

    # ------------------------------------------------------------------ #
    # Observer wiring (same interface as the JSON ArduinoService)
    # ------------------------------------------------------------------ #
    def set_sensor_observer(self, observer: Optional[Callable[[dict[str, Any]], None]]):
        self.sensor_observer = observer

    def set_event_observer(self, observer: Optional[Callable[..., object]]):
        self.event_observer = observer

    def set_face_gallery_observer(self, observer: Optional[Callable[[list[dict[str, Any]]], object]]):
        self.face_gallery_observer = observer

    def _publish_sensor(self, message: dict[str, Any]):
        if self.sensor_observer is None:
            return
        try:
            self.sensor_observer(dict(message))
        except Exception as exc:
            self.last_error = f"sensor observer failed: {exc}"

    # ------------------------------------------------------------------ #
    # Status snapshot
    # ------------------------------------------------------------------ #
    def status_snapshot(self) -> dict[str, Any]:
        with self._state_lock:
            connected = bool(self.serial and getattr(self.serial, "is_open", False))
            lockout_remaining = 0.0
            if self.system_state == "LOCKOUT" and self.lockout_started_at:
                lockout_remaining = max(
                    0.0, LOCKOUT_SECONDS - (time.monotonic() - self.lockout_started_at)
                )
            return {
                "status": self.status,
                "configured_port": self.configured_port,
                "active_port": self.active_port,
                "baud": settings.arduino_baud,
                "connected": connected,
                "last_message_age_seconds": None if not self.last_message_at else max(0.0, time.monotonic() - self.last_message_at),
                "last_heartbeat_age_seconds": None if not self.last_heartbeat_at else max(0.0, time.monotonic() - self.last_heartbeat_at),
                "last_error": self.last_error,
                "sensors": dict(self.last_sensor),
                "door_open": self.door_open,
                "door_armed": self.door_armed,
                "door_alarm_active": self.door_alarm_active,
                "system_state": self.system_state,
                "failed_attempts": self.consecutive_failures,
                "pending_user_id": self.pending_user_id,
                "enrollment_template_id": self.enrollment_template_id,
                "enrollment_error": self.enrollment_error,
                "security": {
                    "access_blocked": self.system_state == "LOCKOUT",
                    "threat_active": False,
                    "lockout_remaining_seconds": lockout_remaining,
                    "consecutive_failures": self.consecutive_failures,
                },
            }
    # ------------------------------------------------------------------ #
    # Serial connection
    # ------------------------------------------------------------------ #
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

    def _preferred_port(self) -> Optional[str]:
        configured = self.configured_port.strip()
        if configured and configured.lower() != "auto":
            return configured
        ports = self.discover_ports()
        likely = [item for item in ports if item["likely_arduino"]]
        if likely:
            return likely[0]["port"]
        return ports[0]["port"] if ports else None

    def _connect(self) -> bool:
        port = self._preferred_port()
        if not port:
            with self._state_lock:
                self.status = "disconnected (no serial port detected)"
            return False

        try:
            serial_obj = serial.Serial(port, settings.arduino_baud, timeout=0.25, write_timeout=1)
            # Opening the port resets the Mega; give setup() time to finish.
            time.sleep(2.0)
            with self._state_lock:
                if self.serial and self.serial.is_open:
                    try:
                        serial_obj.close()
                    except Exception:
                        pass
                    return True
                self.serial = serial_obj
                self.active_port = port
                self.status = "connected"
                self.last_error = None
                now = time.monotonic()
                self.last_message_at = now
                self.last_heartbeat_at = now
            return True
        except Exception as exc:
            message = str(exc)
            if isinstance(exc, PermissionError) or "access is denied" in message.lower():
                message = (
                    f"{port} is held by another program; close the other GUARDIAN-X window "
                    f"or the Arduino Serial Monitor ({message})"
                )
            with self._state_lock:
                self.status = f"disconnected: {message}"
                self.last_error = message
                self.serial = None
                self.active_port = None
            return False

    def _close_serial(self, reason: Optional[str] = None):
        serial_obj = self.serial
        self.serial = None
        self.active_port = None
        if serial_obj:
            try:
                serial_obj.close()
            except Exception:
                pass
        self._clear_pending()
        self._clear_enrollment()
        self.last_heartbeat_at = 0.0
        if reason:
            self.last_error = reason
        self.status = "disconnected"

    def _send_line(self, line: str) -> bool:
        """Write one newline-terminated command; failures leave the bridge fail-closed."""
        try:
            data = f"{line}\n".encode("ascii")
        except UnicodeEncodeError:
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

    def select_port(self, port: str) -> dict[str, Any]:
        """Select `auto` or an explicit COM/device path and reconnect safely."""
        selected = (port or "").strip()
        if not selected or len(selected) > 80 or any(ord(c) < 32 for c in selected):
            raise ValueError("invalid serial port")
        if selected.lower() != "auto" and not (selected.upper().startswith("COM") or selected.startswith("/dev/")):
            raise ValueError("serial port must be auto, COM<n>, or /dev/tty*")
        with self._state_lock:
            self.configured_port = selected
            self._close_serial("port selection changed")
        return self.status_snapshot()

    def reconnect(self):
        with self._state_lock:
            self._close_serial("manual reconnect requested")
        if not self.running:
            self.start()

    def reset_alarm(self) -> bool:
        """The plain-text firmware only clears the latched alarm locally."""
        return False

    def unlock(self):
        """Deprecated manual route: the firmware grants access only after 2FA."""
        return False

    # ------------------------------------------------------------------ #
    # Enrollment
    # ------------------------------------------------------------------ #
    def start_enrollment(self, user_id: int) -> int:
        """Reserve an unused R307 slot and ask the Mega to capture it via E<slot>."""
        db = SessionLocal()
        try:
            user = db.get(User, user_id)
            if user is None or user.status == "disabled":
                raise ValueError("User cannot be enrolled")
            used = {int(value) for (value,) in db.query(User.fingerprint_template_id).filter(
                User.fingerprint_template_id.is_not(None)
            ).all()}
            with self._state_lock:
                used |= set(self._known_used_slots)
            template_id = next(
                (candidate for candidate in range(MIN_SLOT_ID, MAX_SLOT_ID + 1) if candidate not in used),
                None,
            )
            if template_id is None:
                raise RuntimeError("No R307 template slots are available")
        finally:
            db.close()

        with self._state_lock:
            self.enrollment_user_id = user_id
            self.enrollment_template_id = template_id
            self.enrollment_started_at = time.monotonic()
            self.enrollment_error = None
            self._enrollment_seen_id = None
        if not self._send_line(f"E{template_id}"):
            detail = self.status or "serial port is not open"
            self._fail_enrollment(f"Arduino is not connected: {detail}")
            raise RuntimeError(f"Arduino is not connected: {detail}")
        return template_id

    def cancel_enrollment(self):
        with self._state_lock:
            self._clear_enrollment()

    def _clear_enrollment(self):
        self.enrollment_user_id = None
        self.enrollment_template_id = None
        self.enrollment_started_at = 0.0
        self._enrollment_seen_id = None
        self._clearing_slot = None

    def _fail_enrollment(self, reason: str):
        with self._state_lock:
            self.enrollment_error = reason
            self._clear_enrollment()

    def _clear_occupied_slot(self) -> bool:
        """Reclaim a slot that the R307 holds but the database never linked.

        The controller refuses E<slot> when the slot is occupied, so the stale
        template is deleted first and the same finger is enrolled into that
        exact slot.  Reusing the lowest free slot keeps the new template from
        being shadowed by an older copy of the same finger.
        """
        with self._state_lock:
            if self.enrollment_user_id is None or self.enrollment_template_id is None:
                return False
            slot = self.enrollment_template_id
            if self._clearing_slot == slot:
                return False
            self._clearing_slot = slot
            self._enrollment_seen_id = None
        self._record_system_log(
            "hardware",
            f"Clearing unlinked fingerprint slot {slot} before enrolling user {self.enrollment_user_id}",
            "warning",
        )
        return self._send_line(f"D{slot}")

    def _reuse_cleared_slot(self) -> bool:
        with self._state_lock:
            slot = self._clearing_slot
        return self._send_line(f"E{slot}") if slot is not None else False

    def _complete_enrollment(self, template_id: int):
        db = SessionLocal()
        try:
            user = db.get(User, self.enrollment_user_id) if self.enrollment_user_id else None
            if user is None or user.status == "disabled":
                self.enrollment_error = "Enrollment user is no longer available"
                return
            duplicate = db.query(User).filter(
                User.fingerprint_template_id == template_id,
                User.id != user.id,
            ).first()
            if duplicate:
                self.enrollment_error = f"Template {template_id} is already linked to another user"
                return
            user.fingerprint_template_id = template_id
            user.fingerprint_enrolled = True
            user.fingerprint_enrolled_at = db.execute(select(func.current_timestamp(6))).scalar_one()
            user.status = "active"
            db.add(SystemLog(component="hardware", status="info", message=f"Fingerprint enrollment completed for user {user.id}"))
            db.commit()
            self._known_used_slots.add(template_id)
            self._refresh_face_gallery()
        except Exception as exc:
            db.rollback()
            self.enrollment_error = f"database enrollment transaction failed: {exc}"
        finally:
            db.close()
            with self._state_lock:
                self._clear_enrollment()

    def _refresh_face_gallery(self):
        if self.face_gallery_observer is None:
            return
        db = SessionLocal()
        try:
            from app.services.face_profiles import load_face_gallery
            self.face_gallery_observer(load_face_gallery(db))
        except Exception as exc:
            self.last_error = f"user activated but face gallery refresh failed: {exc}"
        finally:
            db.close()
    # ------------------------------------------------------------------ #
    # Database persistence helpers
    # ------------------------------------------------------------------ #
    def _db_add(self, obj) -> bool:
        db = SessionLocal()
        try:
            db.add(obj)
            db.commit()
            return True
        except Exception as exc:
            db.rollback()
            self.last_error = f"database write failed: {exc}"
            return False
        finally:
            db.close()

    def _record_security_event(
        self,
        event_type: str,
        description: str,
        severity: str = "info",
        user_id: Optional[int] = None,
        metadata: Optional[dict] = None,
    ):
        details = {"source": "arduino_serial", "model_result": {"type": "hardware", "result": event_type}}
        if metadata:
            details.update(metadata)
        if self.event_observer is not None:
            try:
                self.event_observer(event_type, description, severity, user_id, details)
                return
            except Exception as exc:
                self.last_error = f"event observer failed: {exc}"
        self._db_add(SecurityEvent(
            event_type=event_type,
            severity=severity,
            description=description,
            user_id=user_id,
            metadata_json=details,
        ))

    def _record_access_log(
        self,
        user_id: Optional[int],
        access_result: str,
        fingerprint_verified: bool = False,
        pin_verified: bool = False,
        door_status: str = "unknown",
    ):
        self._db_add(AccessLog(
            user_id=user_id,
            access_result=access_result,
            fingerprint_verified=fingerprint_verified,
            pin_verified=pin_verified,
            door_status=door_status,
        ))

    def _record_system_log(self, component: str, message: str, status: str = "info"):
        self._db_add(SystemLog(component=component, message=message, status=status))

    def _resolve_user_by_template_id(self, template_id: int) -> Optional[tuple[int, str]]:
        db = SessionLocal()
        try:
            user = db.query(User).filter_by(
                fingerprint_template_id=template_id,
                fingerprint_enrolled=True,
                status="active",
            ).one_or_none()
            return (user.id, user.full_name) if user else None
        except Exception:
            return None
        finally:
            db.close()
    # ------------------------------------------------------------------ #
    # Line parsing
    # ------------------------------------------------------------------ #
    def _clear_pending(self):
        self.pending_template_id = None
        self.pending_user_id = None
        self._awaiting_user_id = False

    def _handle_line(self, line: str):
        """Parse one plain-text line from the Arduino and act on it."""
        now = time.monotonic()
        self.last_message_at = now
        self.last_heartbeat_at = now
        text = line.strip()
        if not text:
            return
        low = text.lower()

        # --- Enrollment responses ----------------------------------------
        if "fingerprint id already exists" in low:
            if self.enrollment_user_id is None:
                return
            if self._clear_occupied_slot():
                return
            self._fail_enrollment("Fingerprint slot is occupied on the panel and could not be cleared")
            return
        if "fingerprint and pin deleted" in low and self._clearing_slot is not None:
            if self._reuse_cleared_slot():
                return
            self._fail_enrollment("Arduino is not connected")
            return
        if "delete error" in low and self._clearing_slot is not None:
            self._fail_enrollment(f"Panel could not clear the existing fingerprint ({text})")
            return
        if self.enrollment_user_id is not None and any(token in low for token in (
            "invalid fingerprint id",
            "fingerprint sensor not ready",
            "fingerprint storage failed",
            "fingerprints did not match",
            "fingerprint timeout",
            "remove finger timeout",
            "image conversion error",
            "system busy",
        )):
            self._fail_enrollment(text)
            return

        user_match = self._re_user_id.match(text)
        if user_match:
            template_id = int(user_match.group(1))
            if self.enrollment_user_id is not None:
                self._enrollment_seen_id = template_id
                return
            if self._awaiting_user_id:
                self._awaiting_user_id = False
                self.pending_template_id = template_id
                resolved = self._resolve_user_by_template_id(template_id)
                self.pending_user_id = resolved[0] if resolved else None
            return
        if "user registered successfully" in low:
            if self.enrollment_user_id is not None:
                template_id = self._enrollment_seen_id or self.enrollment_template_id
                if template_id is not None:
                    self._complete_enrollment(template_id)
            return

        # --- System boot / sensor status ---------------------------------
        if "fingerprint sensor connected" in low:
            self.status = "ready"
            self.last_sensor["fingerprint_ready"] = True
            self._record_system_log("hardware", "Fingerprint sensor connected", "info")
            self._publish_sensor(self.last_sensor)
            return
        if "fingerprint sensor not found" in low:
            self.status = "sensor_error"
            self.last_sensor["fingerprint_ready"] = False
            self._record_system_log("hardware", "Fingerprint sensor not found", "error")
            self._publish_sensor(self.last_sensor)
            return
        if "reed sensor initialized" in low:
            self._record_system_log("hardware", "Reed sensor initialized", "info")
            return
        if "door detected closed" in low:
            self.door_open = False
            self.last_sensor["door"] = "closed"
            self._record_security_event("door_closed", "Door closed (reed sensor)", "info",
                                        metadata={"class_name": "reed_switch"})
            self._publish_sensor(self.last_sensor)
            return
        if "door not detected closed" in low:
            self.door_open = True
            self.last_sensor["door"] = "open"
            self._record_security_event("door_opened", "Door open at startup", "warning",
                                        metadata={"class_name": "reed_switch"})
            self._publish_sensor(self.last_sensor)
            return
        if "reed sensor armed" in low or "door security active" in low:
            self.door_armed = True
            self.last_sensor["armed"] = True
            self._record_security_event("sensor_armed", "Reed sensor armed", "info")
            self._publish_sensor(self.last_sensor)
            return
        # --- Alarm / unauthorized entry ----------------------------------
        if "unauthorized door opening" in low or "security alert" in low:
            self.door_alarm_active = True
            self.last_sensor["alarm_latched"] = True
            self.last_sensor["door"] = "open"
            self._record_security_event("unauthorized_entry",
                                        "Door opened without authorized unlock", "critical",
                                        metadata={"class_name": "reed_switch"})
            self._publish_sensor(self.last_sensor)
            return
        if "door alarm activated" in low:
            self.door_alarm_active = True
            self.last_sensor["alarm_latched"] = True
            self._record_security_event("alarm_on", "Door alarm activated", "critical")
            self._publish_sensor(self.last_sensor)
            return
        if "door alarm stopped" in low:
            self.door_alarm_active = False
            self.last_sensor["alarm_latched"] = False
            self._record_security_event("alarm_off", "Door alarm stopped", "info")
            self._publish_sensor(self.last_sensor)
            return

        # --- Access denied ------------------------------------------------
        if "access denied" in low:
            reason_match = self._re_reason.search(text)
            reason = reason_match.group(1).strip() if reason_match else "authentication failed"
            attempt_match = self._re_attempt.search(text)
            attempt = attempt_match.group(1) if attempt_match else "?"

            resolved = None
            if self.pending_template_id is not None:
                resolved = self._resolve_user_by_template_id(self.pending_template_id)
            user_id = resolved[0] if resolved else self.pending_user_id
            fingerprint_verified = self.pending_template_id is not None

            if self._re_reason_unknown.search(text):
                self._record_security_event("fingerprint_unknown", f"Unknown fingerprint ({reason})", "warning",
                                            user_id=user_id, metadata={"reason": reason})
            elif self._re_reason_pin_not_reg.search(text):
                self._record_security_event("pin_not_registered", "User PIN not registered", "warning",
                                            user_id=user_id, metadata={"reason": reason})
            elif self._re_reason_incorrect.search(text):
                self._record_security_event("incorrect_pin", f"Incorrect PIN ({reason})", "warning",
                                            user_id=user_id, metadata={"reason": reason})
            else:
                self._record_security_event("access_denied", f"Access denied: {reason} (attempt {attempt})", "warning",
                                            user_id=user_id)
            self._record_access_log(user_id, "denied", fingerprint_verified=fingerprint_verified,
                                    pin_verified=False, door_status="closed")
            self.consecutive_failures += 1
            self._clear_pending()
            self._publish_sensor(self.last_sensor)
            return
        # --- System locked ------------------------------------------------
        if "system locked" in low or low == "lockout":
            self.system_state = "LOCKOUT"
            self.lockout_started_at = now
            self._record_security_event("system_lockout", "System locked after failed attempts", "critical")
            self._publish_sensor(self.last_sensor)
            return
        if "lockout finished" in low:
            self.system_state = "AUTHENTICATION"
            self.lockout_started_at = 0.0
            self.consecutive_failures = 0
            self._record_security_event("lockout_finished", "Lockout period finished", "info")
            self._publish_sensor(self.last_sensor)
            return

        # --- Access granted ----------------------------------------------
        if "access granted" in low:
            resolved = None
            if self.pending_template_id is not None:
                resolved = self._resolve_user_by_template_id(self.pending_template_id)
            user_id = resolved[0] if resolved else self.pending_user_id
            name = resolved[1] if resolved else None
            self.system_state = "ACCESS_GRANTED"
            self.door_open = False
            self.last_sensor["door"] = "closed"
            self.consecutive_failures = 0
            self._record_security_event(
                "access_granted",
                f"Access granted to {name}" if name else "Access granted",
                "info",
                user_id=user_id,
            )
            self._record_access_log(user_id, "granted", fingerprint_verified=True, pin_verified=True,
                                    door_status="closed")
            self._clear_pending()
            self._publish_sensor(self.last_sensor)
            return

        # --- Door relay locked again -------------------------------------
        if "door relay locked again" in low:
            self.system_state = "AUTHENTICATION"
            self._record_security_event("door_locked", "Door relay locked again", "info",
                                        metadata={"class_name": "relay"})
            self._publish_sensor(self.last_sensor)
            return

        # --- Fingerprint matched / enrolled ------------------------------
        if "fingerprint matched" in low:
            self._clear_pending()
            self._awaiting_user_id = True
            self._publish_sensor(self.last_sensor)
            return
        if "fingerprint enrolled successfully" in low or "fingerprint saved" in low:
            self._record_security_event("fingerprint_enrolled", "Fingerprint enrolled successfully", "info")
            self._publish_sensor(self.last_sensor)
            return
        if "fingerprint and pin deleted" in low or "user deleted" in low:
            self._record_security_event("user_deleted", "User fingerprint and PIN deleted", "info")
            self._publish_sensor(self.last_sensor)
            return

        # --- Standby / ready ---------------------------------------------
        if "fingerprint scanning enabled" in low:
            if self.system_state != "LOCKOUT":
                self.system_state = "AUTHENTICATION"
            return

        # --- Generic heartbeat-ish / status lines ------------------------
        # Ignore everything else (LCD messages, help text, etc.)
    # ------------------------------------------------------------------ #
    # Main read loop
    # ------------------------------------------------------------------ #
    def _run(self):
        while self.running:
            if self.serial is None:
                if not self._connect():
                    time.sleep(settings.arduino_reconnect_seconds)
                    continue

            try:
                assert self.serial is not None
                raw = self.serial.readline()
                if raw:
                    line = raw.decode("ascii", errors="replace").rstrip("\r\n")
                    self._handle_line(line)

                if (self.enrollment_started_at
                        and time.monotonic() - self.enrollment_started_at > settings.arduino_enrollment_timeout):
                    self._fail_enrollment("Enrollment timed out")

            except (serial.SerialException, OSError) as exc:
                with self._state_lock:
                    self._close_serial(f"serial error: {exc}")
                time.sleep(settings.arduino_reconnect_seconds)
            except Exception as exc:
                with self._state_lock:
                    self._close_serial(f"unexpected error: {exc}")
                time.sleep(settings.arduino_reconnect_seconds)


# One process-wide bridge shared by the API routes and application lifecycle.
arduino_text_service = ArduinoTextBridge()

# Backwards-compatible alias so existing imports of `arduino_service` keep working.
arduino_service = arduino_text_service