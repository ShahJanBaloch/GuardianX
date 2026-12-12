"""Configurable, non-accusatory AI event rules and sensor fusion."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone

from app.config import settings


def _timestamp(value) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None
    return parsed.replace(tzinfo=timezone.utc) if parsed.tzinfo is None else parsed.astimezone(timezone.utc)


@dataclass
class EventRules:
    face_match_threshold: float = settings.face_threshold
    person_confidence: float = settings.person_confidence
    mask_confidence: float = settings.mask_confidence
    weapon_confidence: float = settings.yolo_confidence
    recognized_face_events: bool = settings.recognized_face_events
    unknown_face_events: bool = settings.unknown_face_events
    mask_events: bool = settings.mask_events
    mask_event_classes: tuple[str, ...] = field(default_factory=lambda: tuple(settings.mask_event_classes))
    weapon_events: bool = settings.weapon_events
    intrusion_events: bool = settings.intrusion_events
    intrusion_requires_sensor: bool = settings.intrusion_requires_sensor
    sensor_motion_ttl: float = float(settings.sensor_motion_ttl)
    sensor_door_ttl: float = float(settings.sensor_door_ttl)

    def as_dict(self) -> dict:
        value = asdict(self)
        value["mask_event_classes"] = list(self.mask_event_classes)
        return value

    @classmethod
    def from_dict(cls, value: dict) -> "EventRules":
        defaults = cls().as_dict()
        if not isinstance(value, dict):
            raise ValueError("AI rules must be an object")
        unknown = set(value) - set(defaults)
        if unknown:
            raise ValueError(f"unknown AI rule fields: {', '.join(sorted(unknown))}")
        defaults.update(value)
        for key in ("face_match_threshold",):
            defaults[key] = min(1.0, max(-1.0, float(defaults[key])))
        for key in ("person_confidence", "mask_confidence", "weapon_confidence"):
            defaults[key] = min(1.0, max(0.05, float(defaults[key])))
        for key in ("sensor_motion_ttl", "sensor_door_ttl"):
            defaults[key] = min(300.0, max(1.0, float(defaults[key])))
        for key in ("recognized_face_events", "unknown_face_events", "mask_events", "weapon_events", "intrusion_events", "intrusion_requires_sensor"):
            if not isinstance(defaults[key], bool):
                raise ValueError(f"{key} must be boolean")
        classes = defaults["mask_event_classes"]
        if not isinstance(classes, (list, tuple)) or any(not isinstance(item, str) for item in classes):
            raise ValueError("mask_event_classes must be a list of strings")
        normalized = tuple(dict.fromkeys(item.strip().lower() for item in classes if item.strip()))
        if not normalized or not set(normalized).issubset({"mask", "no_mask"}):
            raise ValueError("mask_event_classes must contain mask and/or no_mask")
        defaults["mask_event_classes"] = normalized
        return cls(**defaults)

    def sensor_state(self, sensors: dict | None, now: datetime | None = None) -> dict:
        sensors = sensors if isinstance(sensors, dict) else {}
        now = now or datetime.now(timezone.utc)
        motion_at = _timestamp(sensors.get("pir_updated_at") or sensors.get("updated_at"))
        door_at = _timestamp(sensors.get("door_updated_at") or sensors.get("updated_at"))
        motion_age = (now - motion_at).total_seconds() if motion_at else None
        door_age = (now - door_at).total_seconds() if door_at else None
        motion_fresh = motion_age is not None and 0 <= motion_age <= self.sensor_motion_ttl
        door_fresh = door_age is not None and 0 <= door_age <= self.sensor_door_ttl
        door = str(sensors.get("door", "unknown")).lower()
        if not door_fresh:
            door = "unknown"
        authorized = bool(sensors.get("door_authorized", False)) if door_fresh else False
        return {
            "pir_motion": bool(sensors.get("pir_motion", sensors.get("motion", False))) if motion_fresh else False,
            "pir_fresh": motion_fresh,
            "pir_age_seconds": round(motion_age, 3) if motion_age is not None else None,
            "door": door,
            "door_authorized": authorized,
            "door_fresh": door_fresh,
            "door_age_seconds": round(door_age, 3) if door_age is not None else None,
            "unauthorized_door": door_fresh and door == "open" and not authorized,
        }

    def events_for_detections(self, detections: list[dict], sensors: dict | None = None) -> list[dict]:
        sensor_state = self.sensor_state(sensors)
        events = []
        for item in detections:
            kind = item.get("type")
            if kind == "face" and item.get("identity_status") == "unknown" and self.unknown_face_events:
                events.append({
                    **item,
                    "type": "identity_verification",
                    "label": "Unknown face requires identity verification",
                    "severity": "info",
                })
            elif kind == "face" and item.get("identity_status") == "recognized" and self.recognized_face_events:
                identity = str(item.get("identity") or item.get("label") or "").strip()
                if identity:
                    events.append({
                        **item,
                        "type": "face_recognition",
                        "label": f"Face recognition match: {identity}; not an access decision",
                        "severity": "info",
                    })
            elif kind == "mask" and self.mask_events and item.get("reliable", True):
                if item.get("condition", "uncertain") in self.mask_event_classes:
                    events.append({**item, "type": "mask"})
            elif kind == "weapon" and self.weapon_events:
                events.append({**item, "type": "weapon", "severity": "critical"})
        return events

    def intrusion_event(self, person: dict, sensors: dict | None = None) -> dict | None:
        if not self.intrusion_events:
            return None
        state = self.sensor_state(sensors)
        pir_corroborated = state["pir_fresh"] and state["pir_motion"]
        if self.intrusion_requires_sensor and not (pir_corroborated or state["unauthorized_door"]):
            return None
        label = "Person entered restricted zone"
        if state["unauthorized_door"]:
            label += "; reed switch also reports an unauthorized open door"
        elif pir_corroborated:
            label += "; PIR motion is contemporaneous"
        return {
            **person,
            "type": "person_zone_entry",
            "label": label,
            "severity": "warning" if state["unauthorized_door"] else "info",
            "sensor_context": state,
            "sensor_corroborated": pir_corroborated or state["unauthorized_door"],
        }
