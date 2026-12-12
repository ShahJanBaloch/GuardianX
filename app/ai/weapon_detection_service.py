"""Optional verified ONNX weapon detector; every result is an unverified alert."""

from __future__ import annotations

from app.ai.model_artifacts import verify_artifact
from app.ai.onnx_detector import VerifiedOnnxDetector
from app.config import settings


class WeaponDetectionService:
    name = "Administrator-approved ONNX weapon detector"

    def __init__(self):
        self.artifact = None
        self.detector = None
        self.status = "unavailable"
        self.backend = "none"
        self._load()

    @property
    def details(self) -> dict:
        return {
            "name": self.name,
            "status": self.status,
            "backend": self.backend,
            "classes": list(self.artifact.labels) if self.artifact else [],
            "confidence_threshold": settings.weapon_confidence,
            "source": self.artifact.source_url if self.artifact else None,
            "license": self.artifact.license_name if self.artifact else None,
            "alert_semantics": "UNVERIFIED AI ALERT; administrator confirmation or dismissal required",
        }

    def _load(self):
        artifact, status = verify_artifact("weapon")
        if artifact is None:
            self.status = status
            return
        required = set(settings.weapon_names)
        if not required or not required.issubset(set(artifact.labels)):
            self.status = "unavailable: documented model labels do not cover configured weapon classes"
            return
        if not any(name in artifact.labels for name in ("gun", "pistol", "rifle", "firearm")):
            self.status = "unavailable: model has no documented firearm class"
            return
        try:
            self.detector = VerifiedOnnxDetector(artifact)
            self.artifact = artifact
            self.backend = "opencv-dnn-cpu"
            self.status = "ready"
        except Exception as exc:
            self.status = f"error: {exc}"

    def analyze(self, frame, threshold: float | None = None) -> list[dict]:
        if self.detector is None or self.artifact is None:
            return []
        threshold = settings.weapon_confidence if threshold is None else threshold
        results = []
        try:
            predictions = self.detector.predict(frame, threshold)
        except Exception as exc:
            self.status = f"inference error: {exc}"
            return []
        for class_name, confidence, box in predictions:
            if class_name not in settings.weapon_names:
                continue
            results.append({
                "type": "weapon",
                "label": f"UNVERIFIED AI ALERT: possible {class_name}",
                "class_name": class_name,
                "confidence": round(confidence, 3),
                "box": box,
                "severity": "critical",
                "verification_status": "unverified",
                "model_source": self.artifact.source_url,
                "model_license": self.artifact.license_name,
            })
        self.status = "ready"
        return results
