"""OpenCV surveillance service with bounded evidence recording.

The camera worker is intentionally independent of authentication and serial
processing. It keeps a short in-memory frame buffer and writes photographs and
short event clips only when a configured event is raised.
"""

from __future__ import annotations

import cv2
import os
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError

from app.ai.ai_manager import AIManager
from app.config import settings
from app.database import SessionLocal
from app.models import Event
from app.services.events import create_event


@dataclass
class PersonTrack:
    track_id: int
    session_id: str
    box: tuple[float, float, float, float]
    first_seen: float
    first_seen_at: str
    last_seen: float
    last_seen_at: str
    last_capture_at: float
    capture_count: int = 0


class CameraManager:
    def __init__(self, notifier):
        self.notifier = notifier
        self.ai = AIManager()
        self.threat_observer = None
        self.lock = threading.RLock()
        self._capture_lock = threading.RLock()
        self._event_lock = threading.RLock()
        self.capture = None
        self.active_index: int | None = None
        self.frame = None
        self.annotated = None
        self.running = False
        self.thread: threading.Thread | None = None
        self.frame_count = 0
        self.last_events: dict[str, float] = {}
        self.available: list[int] = []
        self.camera_status = "stopped"
        self.last_frame_at = 0.0
        self._last_frame_monotonic = 0.0
        self.capture_backend: str | None = None
        self.capture_fps: float | None = None
        self.frame_width: int | None = None
        self.frame_height: int | None = None
        self.last_error: str | None = None
        self.read_failures = 0
        self.next_probe_at = 0.0
        self.latest_event: dict | None = None
        self.sensor_context: dict[str, object] = {
            "pir_motion": False,
            "pir_updated_at": None,
            "door": "unknown",
            "door_authorized": False,
            "door_updated_at": None,
        }

        self.zone = self._parse_zone(settings.surveillance_zone)
        buffer_size = max(1, int(settings.event_prebuffer_seconds * settings.camera_fps))
        self.frame_buffer: deque[tuple[float, object]] = deque(maxlen=buffer_size)
        self.person_in_zone = False
        self._last_detections: list[dict] = []
        self._last_face_analysis_at = 0.0
        self._last_face_error: str | None = None
        self._person_tracks: dict[int, PersonTrack] = {}
        self._next_person_track_id = 1
        self._last_storage_cleanup = time.monotonic()
        self.event_writer = None
        self.event_video_path: Path | None = None
        self.event_record_until = 0.0

    def set_threat_observer(self, observer) -> None:
        self.threat_observer = observer

    def is_running(self) -> bool:
        with self.lock:
            return self.running

    def _is_online_locked(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        return bool(
            self.running
            and self.capture is not None
            and self.capture.isOpened()
            and self.annotated is not None
            and self._last_frame_monotonic > 0
            and now - self._last_frame_monotonic <= settings.camera_frame_timeout_seconds
        )

    def is_online(self) -> bool:
        with self.lock:
            return self._is_online_locked()

    def _mark_frame_locked(self, frame) -> None:
        self.frame = frame
        self.last_frame_at = time.time()
        self._last_frame_monotonic = time.monotonic()
        self.frame_height, self.frame_width = frame.shape[:2]

    def update_latest_event_review(self, event_id: int, verification_status: str) -> None:
        with self.lock:
            if self.latest_event and str(self.latest_event.get("event_id")) == str(event_id):
                self.latest_event["verification_status"] = verification_status
                self.latest_event["review_status"] = verification_status

    def clear_latest_event(self, event_id: int) -> None:
        with self.lock:
            if self.latest_event and str(self.latest_event.get("event_id")) == str(event_id):
                self.latest_event = None

    def update_sensor_context(self, message: dict):
        message_type = message.get("type")
        now = datetime.now(timezone.utc).isoformat()
        with self.lock:
            if message_type == "MOTION_DETECTED":
                self.sensor_context["pir_motion"] = True
                self.sensor_context["pir_updated_at"] = now
            elif message_type in {"MOTION_CLEARED", "NO_MOTION"}:
                self.sensor_context["pir_motion"] = False
                self.sensor_context["pir_updated_at"] = now
            elif message_type == "DOOR_OPENED":
                self.sensor_context["door"] = "open"
                self.sensor_context["door_authorized"] = bool(message.get("authorized", False))
                self.sensor_context["door_updated_at"] = now
            elif message_type == "DOOR_CLOSED":
                self.sensor_context["door"] = "closed"
                self.sensor_context["door_authorized"] = False
                self.sensor_context["door_updated_at"] = now
            elif message_type == "UNAUTHORIZED_ENTRY":
                self.sensor_context["door"] = "open"
                self.sensor_context["door_authorized"] = False
                self.sensor_context["door_updated_at"] = now
            else:
                return

    def _sensor_snapshot(self) -> dict:
        with self.lock:
            raw = dict(self.sensor_context)
        return {**raw, **self.ai.rules.sensor_state(raw)}

    @staticmethod
    def _parse_zone(value: str) -> tuple[float, float, float, float]:
        try:
            parts = [float(item.strip()) for item in value.split(",")]
            if len(parts) != 4:
                raise ValueError
            x, y, width, height = parts
            if not (0 <= x < 1 and 0 <= y < 1 and 0 < width <= 1 and 0 < height <= 1):
                raise ValueError
            return x, y, width, height
        except (TypeError, ValueError):
            return 0.0, 0.0, 1.0, 1.0

    @staticmethod
    def _backend():
        if os.name == "nt" and hasattr(cv2, "CAP_DSHOW"):
            return cv2.CAP_DSHOW
        if hasattr(cv2, "CAP_V4L2"):
            return cv2.CAP_V4L2
        return 0

    def _open_capture(self, index: int):
        cap = None
        validated = False
        try:
            cap = cv2.VideoCapture(int(index), self._backend())
            if not cap.isOpened():
                self.last_error = f"Camera {index} did not open"
                return None
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, settings.camera_width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, settings.camera_height)
            cap.set(cv2.CAP_PROP_FPS, settings.camera_fps)
            for _ in range(settings.camera_open_attempts):
                ok, frame = cap.read()
                if ok and frame is not None and frame.size:
                    validated = True
                    return cap, frame
                time.sleep(0.05)
            self.last_error = f"Camera {index} opened but produced no decodable frame"
            return None
        except cv2.error as exc:
            self.last_error = f"Camera {index} capture error: {exc}"
            return None
        finally:
            if cap is not None and not validated:
                cap.release()

    def probe(self):
        with self._capture_lock:
            with self.lock:
                active_online = self._is_online_locked()
                active_index = self.active_index
                active_error = self.last_error
            found = [active_index] if active_online and active_index is not None else []
            for index in settings.camera_indices:
                if active_online and index == active_index:
                    continue
                opened = self._open_capture(index)
                if opened is None:
                    continue
                cap, _ = opened
                cap.release()
                if int(index) not in found:
                    found.append(int(index))
            with self.lock:
                self.available = found
                if active_online and active_index in found:
                    self.last_error = active_error
                elif not found:
                    self.camera_status = "disconnected" if self.running else "no_camera"
                    if self.last_error is None:
                        self.last_error = "No configured camera produced a decodable frame"
            return found

    def _fail_start(self, message: str) -> bool:
        with self.lock:
            self.running = False
            self.camera_status = "no_camera" if not self.available else "disconnected"
            self.last_error = message
        self.ai.stop()
        return False

    def start(self) -> bool:
        with self.lock:
            if self.running:
                return self._is_online_locked()
            if self.thread is not None and self.thread.is_alive():
                self.camera_status = "stopping"
                self.last_error = "Previous camera worker is still stopping"
                return False
            self.running = True
            self.camera_status = "starting"
            self.last_error = None
        self.ai.start()
        with self._capture_lock:
            with self.lock:
                if not self.running:
                    return False
            self.probe()
            with self.lock:
                available = list(self.available)
            if not available:
                return self._fail_start(self.last_error or "No configured camera produced a decodable frame")
            errors = []
            for index in available:
                try:
                    self.select(index)
                    break
                except RuntimeError as exc:
                    errors.append(str(exc))
            else:
                return self._fail_start("; ".join(errors) or self.last_error or "Camera did not produce a fresh frame")
        if not self.is_online():
            return self._fail_start(self.last_error or "Camera did not produce a fresh frame")
        with self.lock:
            self.thread = threading.Thread(target=self._loop, name="guardianx-camera", daemon=True)
            self.thread.start()
        return True

    def select(self, index):
        try:
            index = int(index)
        except (TypeError, ValueError) as exc:
            raise ValueError("camera index must be an integer") from exc
        if index < 0:
            raise ValueError("camera index must be non-negative")
        with self._capture_lock:
            with self.lock:
                if self.active_index == index and self._is_online_locked():
                    return
            opened = self._open_capture(index)
            if opened is None:
                raise RuntimeError(self.last_error or f"Camera {index} could not produce a frame")
            cap, first_frame = opened
            with self.lock:
                old = self.capture
                self.capture = cap
                self.active_index = index
                self.capture_backend = cap.getBackendName()
                self.capture_fps = float(cap.get(cv2.CAP_PROP_FPS) or 0) or None
                self.camera_status = "connected"
                self.last_error = None
                self.read_failures = 0
                self.frame_count = 0
                self.frame_buffer.clear()
                self.person_in_zone = False
                self._last_detections = []
                self._last_face_analysis_at = 0.0
                self._last_face_error: str | None = None
                self._person_tracks.clear()
                self._mark_frame_locked(first_frame)
                self.annotated = self._annotate(first_frame, [])
                if index not in self.available:
                    self.available.append(index)
            if old is not None and old is not cap:
                old.release()

    def _event_folder(self, root: Path) -> Path:
        folder = root / datetime.now(timezone.utc).strftime("%Y-%m-%d")
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def _clip_path(self, event_token: str) -> Path:
        return self._event_folder(settings.recordings_dir) / f"{event_token}.mp4"

    def _start_event_clip(self, event_token: str, frame, now: float) -> Path | None:
        if self.event_writer is not None:
            return None
        height, width = frame.shape[:2]
        path = self._clip_path(event_token)
        writer = cv2.VideoWriter(
            str(path), cv2.VideoWriter_fourcc(*"mp4v"), settings.camera_fps, (width, height)
        )
        if not writer.isOpened():
            writer.release()
            return None
        self.event_writer = writer
        self.event_video_path = path
        self.event_record_until = now + settings.event_video_seconds
        for _, buffered in list(self.frame_buffer):
            self.event_writer.write(buffered)
        return path

    def _finish_event_clip_if_due(self, now: float):
        if self.event_writer is not None and now >= self.event_record_until:
            self.event_writer.release()
            self.event_writer = None
            self.event_video_path = None
            self.event_record_until = 0.0

    def _in_zone(self, box, frame_shape) -> bool:
        height, width = frame_shape[:2]
        x, y, bw, bh = box
        center_x = (x + bw / 2) / max(width, 1)
        center_y = (y + bh / 2) / max(height, 1)
        zx, zy, zw, zh = self.zone
        return zx <= center_x <= zx + zw and zy <= center_y <= zy + zh

    def _save_event(self, frame, event, now: float, cooldown_seconds: float | None = None):
        with self._event_lock:
            identity_key = event.get("session_id") or event.get("user_id") or event.get("identity") or event.get("class_name", "")
            key = f"{self.active_index}:{event['type']}:{identity_key}"
            cooldown = (
                max(0.0, float(cooldown_seconds))
                if cooldown_seconds is not None
                else settings.unknown_face_cooldown
                if event["type"] == "identity_verification"
                else settings.event_cooldown
            )
            if now - self.last_events.get(key, 0) < cooldown:
                return None
            event_token = uuid.uuid4().hex
            photo_path = None
            thumbnail_path = None
            video_path = None
            owns_clip = False
            if frame is not None:
                photo_path = self._event_folder(settings.captures_dir) / f"{event_token}.jpg"
                thumbnail_path = self._event_folder(settings.thumbnails_dir) / f"{event_token}.jpg"
                if not cv2.imwrite(str(photo_path), frame):
                    return None
                thumbnail = cv2.resize(frame, (320, 180), interpolation=cv2.INTER_AREA)
                if not cv2.imwrite(str(thumbnail_path), thumbnail):
                    photo_path.unlink(missing_ok=True)
                    return None
                owns_clip = self.event_writer is None
                video_path = self._start_event_clip(event_token, frame, now)
            metadata = dict(event)
            metadata.update({
                "event_id": event_token,
                "event_token": event_token,
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "camera_id": self.active_index,
                "camera_source": f"Camera {self.active_index}" if self.active_index is not None else "Unknown camera",
                "camera_backend": self.capture_backend,
                "camera_resolution": [self.frame_width, self.frame_height],
                "photo_path": str(photo_path) if photo_path else None,
                "thumbnail_path": str(thumbnail_path) if thumbnail_path else None,
                "photo_available": photo_path is not None,
                "verification_status": "unverified",
                "sensor_context": self._sensor_snapshot(),
                "model_result": dict(event),
                "rules": self.ai.rules.as_dict(),
            })
            if event.get("person_session") is not None:
                metadata["person_session"] = dict(event["person_session"])
            db = SessionLocal()
            try:
                row = create_event(
                    db,
                    event["type"],
                    event["label"],
                    event.get("severity", "info"),
                    self.active_index,
                    str(photo_path) if photo_path else None,
                    str(video_path) if video_path else None,
                    metadata,
                    user_id=event.get("user_id"),
                )
            except Exception as exc:
                db.rollback()
                for path in (photo_path, thumbnail_path):
                    if path:
                        path.unlink(missing_ok=True)
                if owns_clip and self.event_writer is not None:
                    self.event_writer.release()
                    self.event_writer = None
                    self.event_video_path = None
                    self.event_record_until = 0.0
                    if video_path:
                        video_path.unlink(missing_ok=True)
                self.camera_status = f"event persistence error: {exc}"
                return None
            finally:
                db.close()
            self.last_events[key] = now
            created_at = (
                row.created_at.replace(tzinfo=timezone.utc).isoformat()
                if row.created_at.tzinfo is None
                else row.created_at.astimezone(timezone.utc).isoformat()
            )
            verification_status = getattr(row, "verification_status", "unverified")
            identity_status = event.get("identity_status")
            identity_label = (
                event.get("identity")
                if identity_status == "recognized"
                else "UNKNOWN USER" if identity_status == "unknown" else None
            )
            camera_source = f"Camera {self.active_index}" if self.active_index is not None else "Unknown camera"
            self.latest_event = {
                "event_id": str(row.id),
                "event_token": event_token,
                "event_type": event["type"],
                "identity_label": identity_label,
                "identity_status": identity_status,
                "timestamp": created_at,
                "created_at": created_at,
                "photo_path": str(photo_path) if photo_path else None,
                "thumbnail_path": str(thumbnail_path) if thumbnail_path else None,
                "video_path": str(video_path) if video_path else None,
                "snapshot_url": f"/api/events/{row.id}/evidence/photo" if photo_path else None,
                "thumbnail_url": f"/api/events/{row.id}/evidence/thumbnail" if thumbnail_path else None,
                "camera_id": self.active_index,
                "camera_source": camera_source,
                "camera_backend": self.capture_backend,
                "confidence": event.get("confidence"),
                "person_session": dict(event["person_session"]) if event.get("person_session") else None,
                "verification_status": verification_status,
                "review_status": verification_status,
            }
            self._maintain_evidence_storage(now)
            if event.get("severity") in ("warning", "critical") and photo_path:
                caption = f"GUARDIAN-X: {event['label']}"
                threading.Thread(
                    target=self._notify_event, args=(str(photo_path), caption, row.id), daemon=True
                ).start()
            return row

    def record_external_event(self, event_type: str, description: str, severity: str = "info", user_id=None, metadata=None):
        details = dict(metadata or {})
        with self.lock:
            frame = None if self.frame is None else self.frame.copy()
        event = {
            **details,
            "type": event_type,
            "label": description,
            "class_name": details.get("class_name", event_type),
            "severity": severity,
            "confidence": details.get("confidence"),
            "user_id": user_id,
            "source": "hardware",
        }
        return self._save_event(frame, event, time.monotonic())

    def _notify_event(self, image_path, caption, event_id):
        try:
            ok = self.notifier.send_image(Path(image_path), caption)
            db = SessionLocal()
            try:
                row = db.query(Event).filter_by(id=event_id).first()
                if row:
                    row.notified = bool(ok)
                    db.commit()
            finally:
                db.close()
        except Exception:
            return

    def _draw_zone(self, display):
        height, width = display.shape[:2]
        x, y, zone_width, zone_height = self.zone
        color = (0, 0, 255) if self.person_in_zone else (255, 180, 0)
        cv2.rectangle(display, (int(x * width), int(y * height)),
                      (int((x + zone_width) * width), int((y + zone_height) * height)), color, 2)
        cv2.putText(display, "RESTRICTED ZONE", (int(x * width) + 5, int(y * height) + 20),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)

    def _annotate(self, frame, detections):
        display = frame.copy()
        self._draw_zone(display)
        for item in detections:
            x, y, width, height = item["box"]
            critical = item["type"] == "weapon" or (item["type"] == "person" and self._in_zone(item["box"], frame.shape))
            warning = item.get("severity") == "warning"
            color = (0, 0, 255) if critical else ((0, 165, 255) if warning else (0, 200, 0))
            cv2.rectangle(display, (x, y), (x + width, y + height), color, 2)
            cv2.putText(display, f"{item['label']} {item['confidence']:.2f}",
                        (x, max(20, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
        return display

    @staticmethod
    def _box_iou(first, second) -> float:
        ax, ay, aw, ah = (float(value) for value in first)
        bx, by, bw, bh = (float(value) for value in second)
        intersection_width = max(0.0, min(ax + aw, bx + bw) - max(ax, bx))
        intersection_height = max(0.0, min(ay + ah, by + bh) - max(ay, by))
        intersection = intersection_width * intersection_height
        union = aw * ah + bw * bh - intersection
        return intersection / union if union > 0 else 0.0

    @staticmethod
    def _box_center_distance(first, second) -> float:
        ax, ay, aw, ah = (float(value) for value in first)
        bx, by, bw, bh = (float(value) for value in second)
        return ((ax + aw / 2) - (bx + bw / 2)) ** 2 + ((ay + ah / 2) - (by + bh / 2)) ** 2

    def _expire_person_tracks(self, now: float) -> None:
        timeout = settings.person_absence_timeout_ms / 1000.0
        expired = [track_id for track_id, track in self._person_tracks.items() if now - track.last_seen >= timeout]
        for track_id in expired:
            self._person_tracks.pop(track_id, None)

    def _track_zone_people(self, people: list[dict], now: float):
        self._expire_person_tracks(now)
        unmatched = set(self._person_tracks)
        seen_at = datetime.now(timezone.utc).isoformat()
        for person in sorted(people, key=lambda item: float(item.get("confidence", 0)), reverse=True):
            best_id = None
            best_overlap = -1.0
            best_distance = float("inf")
            for track_id in unmatched:
                track = self._person_tracks[track_id]
                overlap = self._box_iou(person["box"], track.box)
                distance = self._box_center_distance(person["box"], track.box)
                if overlap > best_overlap or (overlap == best_overlap and distance < best_distance):
                    best_id, best_overlap, best_distance = track_id, overlap, distance
            if best_id is None:
                track = PersonTrack(
                    track_id=self._next_person_track_id,
                    session_id=uuid.uuid4().hex,
                    box=tuple(float(value) for value in person["box"]),
                    first_seen=now,
                    first_seen_at=seen_at,
                    last_seen=now,
                    last_seen_at=seen_at,
                    last_capture_at=now - settings.person_photo_interval_ms / 1000.0,
                )
                self._next_person_track_id += 1
                self._person_tracks[track.track_id] = track
            else:
                track = self._person_tracks[best_id]
                unmatched.remove(best_id)
                overlap, distance = best_overlap, best_distance
                largest_side = max(
                    max(float(value) for value in person["box"][2:]),
                    max(track.box[2:]),
                )
                if overlap < 0.15 and distance > max(24.0, largest_side * 0.35):
                    track = None
                if track is not None:
                    track.box = tuple(float(value) for value in person["box"])
                    track.last_seen = now
                    track.last_seen_at = seen_at
            if track is None:
                track = PersonTrack(
                    track_id=self._next_person_track_id,
                    session_id=uuid.uuid4().hex,
                    box=tuple(float(value) for value in person["box"]),
                    first_seen=now,
                    first_seen_at=seen_at,
                    last_seen=now,
                    last_seen_at=seen_at,
                    last_capture_at=now - settings.person_photo_interval_ms / 1000.0,
                )
                self._next_person_track_id += 1
                self._person_tracks[track.track_id] = track
            yield track, person

    def _capture_person_evidence(self, track: PersonTrack, person: dict, frame, now: float) -> None:
        interval = settings.person_photo_interval_ms / 1000.0
        if track.capture_count >= settings.person_max_photos_per_session or now - track.last_capture_at < interval:
            return
        sequence = track.capture_count + 1
        session = {
            "track_id": track.track_id,
            "session_id": track.session_id,
            "first_seen_at": track.first_seen_at,
            "last_seen_at": track.last_seen_at,
            "capture_sequence": sequence,
            "capture_interval_ms": settings.person_photo_interval_ms,
            "absence_timeout_ms": settings.person_absence_timeout_ms,
            "max_photos_per_session": settings.person_max_photos_per_session,
        }
        event = {
            **person,
            "type": "person_evidence",
            "label": "Person evidence capture (AI detection)",
            "severity": "info",
            "session_id": track.session_id,
            "track_id": track.track_id,
            "capture_sequence": sequence,
            "person_session": session,
        }
        saved = self._save_event(frame, event, now, cooldown_seconds=interval)
        track.last_capture_at = now
        if saved is not None:
            track.capture_count = sequence

    def _report_threat(self, event: dict) -> None:
        if event.get("type") not in {"mask", "weapon"} or self.threat_observer is None:
            return
        try:
            self.threat_observer({
                "event_type": event["type"],
                "description": event.get("label"),
                "severity": event.get("severity", "warning"),
                "confidence": event.get("confidence"),
                "camera_id": self.active_index,
                "detection_class": event.get("class_name"),
                "model_prediction": True,
            })
        except Exception as exc:
            self.last_error = f"camera threat observer failed: {exc}"

    def _apply_analysis(self, batch):
        detections = batch["detections"]
        if "face" in batch["services_run"]:
            self._last_face_analysis_at = batch["captured_at"]
            self._last_face_error = next(
                (error for error in batch.get("errors", []) if error.startswith("face:")),
                None,
            )
        for service in ("person", "face", "mask", "weapon"):
            if service in batch["services_run"]:
                self._last_detections = [item for item in self._last_detections if item.get("type") != service]
        self._last_detections.extend(detections)
        if "person" in batch["services_run"]:
            zone_people = [
                item for item in detections
                if item["type"] == "person" and self._in_zone(item["box"], batch["frame"].shape)
            ]
            was_in_zone = self.person_in_zone
            self.person_in_zone = bool(zone_people)
            if zone_people and not was_in_zone:
                person = max(zone_people, key=lambda item: item["confidence"])
                event = self.ai.rules.intrusion_event(person, self._sensor_snapshot())
                if event is not None:
                    self._save_event(batch["frame"], event, batch["captured_at"])
            for track, person in self._track_zone_people(zone_people, batch["captured_at"]):
                self._capture_person_evidence(track, person, batch["frame"], batch["captured_at"])
        for event in self.ai.rules.events_for_detections(detections, self._sensor_snapshot()):
            self._report_threat(event)
            self._save_event(batch["frame"], event, batch["captured_at"])

    def _process_frame(self, frame, now):
        self.frame_count += 1
        self.frame_buffer.append((now, frame.copy()))
        if self.frame_count % settings.ai_every_n_frames == 0:
            self.ai.submit(frame, self.frame_count)
        batches = self.ai.drain_results()
        for batch in batches:
            self._apply_analysis(batch)
        self._expire_person_tracks(now)
        if not self._person_tracks:
            self.person_in_zone = False
        return self._annotate(frame, self._last_detections)

    def _loop(self):
        frame_interval = 1.0 / max(1.0, float(settings.camera_fps))
        while self.running:
            with self.lock:
                cap = self.capture
            if cap is None or not cap.isOpened():
                with self.lock:
                    if self.capture is cap:
                        if cap is not None:
                            cap.release()
                        self.capture = None
                        self.frame = None
                        self.annotated = None
                        self.camera_status = "disconnected"
                        self.last_error = "Camera capture is closed"
                        self.next_probe_at = 0.0
                        self.person_in_zone = False
                        self._last_detections = []
                        self._last_face_analysis_at = 0.0
                        self._last_face_error: str | None = None
                        self._person_tracks.clear()
                now = time.monotonic()
                if now >= self.next_probe_at:
                    self.next_probe_at = now + 5
                    self.probe()
                    with self.lock:
                        available = list(self.available)
                    if available:
                        try:
                            self.select(available[0])
                        except RuntimeError:
                            pass
                time.sleep(0.2)
                continue
            try:
                ok, frame = cap.read()
            except cv2.error as exc:
                ok, frame = False, None
                with self.lock:
                    self.last_error = f"Camera frame read error: {exc}"
            now = time.monotonic()
            if not ok or frame is None:
                with self.lock:
                    self.read_failures += 1
                    if self.last_error is None:
                        self.last_error = "Camera produced no decodable frame"
                    frame_age = now - self._last_frame_monotonic if self._last_frame_monotonic else None
                    expired = frame_age is None or frame_age >= settings.camera_frame_timeout_seconds
                    if self.read_failures >= 10 and expired and self.capture is cap:
                        cap.release()
                        self.capture = None
                        self.frame = None
                        self.annotated = None
                        self.camera_status = "disconnected"
                        self.next_probe_at = 0.0
                        self.person_in_zone = False
                        self._last_detections = []
                        self._last_face_analysis_at = 0.0
                        self._last_face_error: str | None = None
                        self._person_tracks.clear()
                time.sleep(0.05)
                continue
            with self.lock:
                if self.capture is not cap:
                    continue
                self.read_failures = 0
                self._mark_frame_locked(frame)
            display = self._process_frame(frame, now)
            with self._event_lock:
                if self.event_writer is not None:
                    self.event_writer.write(frame)
                self._finish_event_clip_if_due(now)
            with self.lock:
                if self.capture is cap:
                    self.annotated = display
            elapsed = time.monotonic() - now
            if elapsed < frame_interval:
                time.sleep(frame_interval - elapsed)
        with self._event_lock:
            if self.event_writer is not None:
                self.event_writer.release()
                self.event_writer = None

    def jpeg(self):
        if not self.is_online():
            return None
        with self.lock:
            frame = None if self.annotated is None else self.annotated.copy()
        if frame is None:
            return None
        ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 80])
        return buf.tobytes() if ok else None

    def snapshot(self):
        return self.jpeg()

    def _safe_evidence_path(self, raw, root: Path) -> Path | None:
        if not raw:
            return None
        try:
            candidate = Path(raw).resolve()
            candidate.relative_to(root.resolve())
        except (OSError, ValueError):
            return None
        return candidate

    def _event_evidence_paths(self, item: Event) -> set[Path]:
        paths = {
            self._safe_evidence_path(item.photo_path, settings.captures_dir),
            self._safe_evidence_path(item.video_path, settings.recordings_dir),
            self._safe_evidence_path((item.metadata_json or {}).get("thumbnail_path"), settings.thumbnails_dir),
        }
        return {path for path in paths if path is not None}

    def _scan_evidence_files(self) -> list[tuple[str, Path, int, float]]:
        files = []
        for name, root in (("captures", settings.captures_dir), ("videos", settings.recordings_dir), ("thumbnails", settings.thumbnails_dir)):
            for path in root.rglob("*"):
                if not path.is_file():
                    continue
                try:
                    stat = path.stat()
                except OSError:
                    continue
                files.append((name, path.resolve(), stat.st_size, stat.st_mtime))
        return files

    def _remove_evidence_paths(self, paths: set[Path], removed: dict, errors: list[str]) -> None:
        roots = (("captures", settings.captures_dir), ("videos", settings.recordings_dir), ("thumbnails", settings.thumbnails_dir))
        for path in paths:
            try:
                size = path.stat().st_size
                path.unlink()
            except FileNotFoundError:
                continue
            except OSError as exc:
                errors.append(f"{path}: {exc}")
                continue
            for name, root in roots:
                try:
                    path.relative_to(root.resolve())
                except ValueError:
                    continue
                removed[name] += 1
                break
            removed["evidence_files_removed"] += 1
            removed["bytes_removed"] += size

    def _maintain_evidence_storage(self, now: float) -> None:
        if now - self._last_storage_cleanup < 60:
            return
        self._last_storage_cleanup = now
        try:
            result = self.cleanup_evidence()
        except SQLAlchemyError as exc:
            self.last_error = f"evidence cleanup database failed: {exc}"
            return
        if result["errors"]:
            self.last_error = f"evidence cleanup file errors: {'; '.join(result['errors'])}"

    def cleanup_evidence(self, retention_days: int | None = None, db=None) -> dict[str, object]:
        days = settings.evidence_retention_days if retention_days is None else retention_days
        if days < 1 or days > 3650:
            raise ValueError("retention_days must be between 1 and 3650")
        owns_db = db is None
        if owns_db:
            db = SessionLocal()
        removed = {"captures": 0, "videos": 0, "thumbnails": 0, "events_deleted": 0,
                   "evidence_files_removed": 0, "bytes_removed": 0, "errors": []}
        try:
            cutoff = datetime.now(timezone.utc) - timedelta(days=days)
            cutoff_db = cutoff.replace(tzinfo=None)
            expired = db.query(Event).filter(Event.timestamp < cutoff_db).order_by(Event.timestamp.asc()).all()
            expired_paths: set[Path] = set()
            for item in expired:
                db.delete(item)
                expired_paths.update(self._event_evidence_paths(item))
            if expired:
                db.commit()

            rows = db.query(Event).filter(or_(Event.photo_path.is_not(None), Event.video_path.is_not(None))).all()
            path_to_event = {}
            event_paths = {}
            for item in rows:
                paths = self._event_evidence_paths(item)
                event_paths[item.id] = paths
                for path in paths:
                    path_to_event[path] = item

            files = self._scan_evidence_files()
            file_sizes = {path: size for _, path, size, _ in files}
            remove_paths = set(expired_paths)
            for _, path, _, modified_at in files:
                if datetime.fromtimestamp(modified_at, timezone.utc) < cutoff:
                    remove_paths.add(path)
            total_bytes = sum(file_sizes.values())
            limit_bytes = settings.evidence_storage_limit_mb * 1024 * 1024
            items_to_delete = {}
            while total_bytes > limit_bytes:
                candidates = [entry for entry in files if entry[1] not in remove_paths]
                if not candidates:
                    break
                _, oldest_path, oldest_size, _ = min(candidates, key=lambda entry: (entry[3], str(entry[1])))
                remove_paths.add(oldest_path)
                total_bytes -= oldest_size
                item = path_to_event.get(oldest_path)
                if item is None:
                    continue
                items_to_delete[item.id] = item
                for path in event_paths.get(item.id, set()):
                    if path in file_sizes and path not in remove_paths:
                        remove_paths.add(path)
                        total_bytes -= file_sizes[path]
            for item in items_to_delete.values():
                db.delete(item)
            if items_to_delete:
                db.commit()
            self._remove_evidence_paths(remove_paths, removed, removed["errors"])
            removed["events_deleted"] = len(expired) + len(items_to_delete)
            removed["storage_limit_mb"] = settings.evidence_storage_limit_mb
            deleted_ids = {item.id for item in expired} | set(items_to_delete)
            with self.lock:
                if self.latest_event and str(self.latest_event.get("event_id")) in {str(value) for value in deleted_ids}:
                    self.latest_event = None
            return removed
        except Exception:
            db.rollback()
            raise
        finally:
            if owns_db:
                db.close()

    def _live_face_locked(self, now: float) -> dict:
        age = now - self._last_face_analysis_at if self._last_face_analysis_at else None
        max_age = max(2.0, settings.face_every_n_frames / max(1, settings.camera_fps) * 3)
        faces = [item for item in self._last_detections if item.get("type") == "face"]
        recognized = [item for item in faces if item.get("identity_status") == "recognized"]
        model_status = self.ai.status.get("face", "unavailable")
        if not self._is_online_locked(now):
            state = "offline"
        elif self._last_face_error or model_status != "ready":
            state = "error"
        elif age is None:
            state = "pending"
        elif age > max_age:
            state = "stale"
        elif recognized:
            state = "recognized"
        elif faces:
            state = "unknown"
        else:
            state = "no_face"
        return {
            "state": state,
            "identities": sorted({item["label"] for item in recognized}),
            "analysis_age_seconds": round(age, 3) if age is not None else None,
            "error": self._last_face_error or (None if model_status == "ready" else model_status),
        }

    def status(self):
        now = time.monotonic()
        with self.lock:
            online = self._is_online_locked(now)
            frame_age = now - self._last_frame_monotonic if self._last_frame_monotonic else None
            connection = self.camera_status
            if self.running and not online and frame_age is not None and frame_age > settings.camera_frame_timeout_seconds:
                connection = "stale"
            error = self.last_error
            if self.running and not online and error is None:
                error = "Camera is starting" if connection == "starting" else "No fresh camera frame is available"
            return {
                "running": self.running,
                "online": online,
                "camera_index": self.active_index,
                "available_cameras": list(self.available),
                "connection": connection,
                "error": error,
                "last_frame_at": self.last_frame_at or None,
                "frame_age_seconds": round(frame_age, 3) if frame_age is not None else None,
                "frame_timeout_seconds": settings.camera_frame_timeout_seconds,
                "capture_backend": self.capture_backend,
                "capture_fps": self.capture_fps,
                "resolution": [self.frame_width, self.frame_height] if self.frame_width and self.frame_height else None,
                "frame_count": self.frame_count,
                "read_failures": self.read_failures,
                "zone": self.zone,
                "person_detector": self.ai.status.get("person", "unavailable"),
                "person_in_zone": self.person_in_zone,
                "active_person_sessions": len(self._person_tracks),
                "person_evidence": {
                    "photo_interval_ms": settings.person_photo_interval_ms,
                    "absence_timeout_ms": settings.person_absence_timeout_ms,
                    "max_photos_per_session": settings.person_max_photos_per_session,
                    "storage_limit_mb": settings.evidence_storage_limit_mb,
                },
                "ai": self.ai.status,
                "ai_details": self.ai.details,
                "ai_inference_ms": dict(self.ai.last_inference_ms),
                "ai_running": self.ai.is_running(),
                "ai_last_analysis_at": self.ai.last_analysis_at,
                "ai_analysis_age_seconds": self.ai.analysis_age_seconds(),
                "live_face": self._live_face_locked(now),
                "latest_event": dict(self.latest_event) if self.latest_event else None,
            }

    def stop(self):
        with self.lock:
            self.running = False
        if self.thread:
            self.thread.join(timeout=3)
            if not self.thread.is_alive():
                self.thread = None
        self.ai.stop()
        with self._capture_lock:
            with self._event_lock:
                if self.event_writer:
                    self.event_writer.release()
                    self.event_writer = None
            with self.lock:
                if self.capture:
                    self.capture.release()
                    self.capture = None
                self.active_index = None
                self.frame = None
                self.annotated = None
                self.last_frame_at = 0.0
                self._last_frame_monotonic = 0.0
                self.capture_backend = None
                self.capture_fps = None
                self.frame_width = None
                self.frame_height = None
                self.last_error = None
                self.read_failures = 0
                self.frame_count = 0
                self.frame_buffer.clear()
                self.next_probe_at = 0.0
                self.camera_status = "stopped"
                self.person_in_zone = False
                self._last_detections = []
                self._last_face_analysis_at = 0.0
                self._last_face_error: str | None = None
                self._person_tracks.clear()
