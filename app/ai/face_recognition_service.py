"""OpenCV Zoo YuNet detection and SFace embedding verification."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import cv2
import numpy as np

from app.ai.model_artifacts import catalog_entry, verify_catalog_file
from app.config import settings


class FaceRecognitionService:
    name = "OpenCV Zoo YuNet + SFace"

    def __init__(self):
        self.detector = None
        self.recognizer = None
        self.gallery: list[dict] = []
        self.status = "unavailable"
        self.backend = "opencv-dnn-cpu"
        self._gallery_lock = threading.RLock()
        self._database_gallery = False
        self._gallery_mtime_ns = 0
        self._load()

    @property
    def details(self) -> dict:
        return {
            "name": self.name,
            "status": self.status,
            "backend": self.backend,
            "classes": ["face", "128-dimensional embedding"],
            "enrolled_people": len({
                item.get("user_id", item["label"]) for item in self.gallery
            }),
            "reference_embeddings": len(self.gallery),
            "detection_threshold": settings.face_detection_score,
            "similarity_threshold": settings.face_threshold,
            "license": "YuNet MIT; SFace Apache-2.0",
        }

    def _load(self):
        yunet, yunet_status = verify_catalog_file("yunet")
        sface, sface_status = verify_catalog_file("sface")
        if yunet is None or sface is None:
            self.status = yunet_status if yunet is None else sface_status
            return
        if yunet != settings.yunet_model.resolve() or sface != settings.sface_model.resolve():
            self.status = "unavailable: configured face paths do not match the verified catalog"
            return
        try:
            self.detector = cv2.FaceDetectorYN.create(
                str(yunet), "", (320, 320), settings.face_detection_score, 0.3, 5000
            )
            self.recognizer = cv2.FaceRecognizerSF.create(str(sface), "")
            self.gallery = self._load_gallery(settings.face_gallery)
            self._gallery_mtime_ns = self._mtime()
            self.status = "ready"
        except Exception as exc:
            self.detector = None
            self.recognizer = None
            self.status = f"error: {exc}"

    def _mtime(self) -> int:
        try:
            return settings.face_gallery.stat().st_mtime_ns
        except OSError:
            return 0

    def _refresh_gallery(self):
        if self._database_gallery:
            return
        mtime = self._mtime()
        if mtime != self._gallery_mtime_ns:
            self.replace_gallery(self._load_gallery(settings.face_gallery), database=False)
            self._gallery_mtime_ns = mtime

    def replace_gallery(self, entries: list[dict], database: bool = True):
        normalized = []
        for item in entries:
            try:
                label = str(item["label"]).strip()
                vector = np.asarray(item["embedding"], dtype=np.float32)
            except (KeyError, TypeError, ValueError):
                continue
            if label and vector.ndim == 1 and vector.size == 128 and np.isfinite(vector).all():
                normalized.append({
                    "label": label,
                    "user_id": item.get("user_id"),
                    "profile_id": item.get("profile_id"),
                    "embedding": vector,
                })
        with self._gallery_lock:
            self.gallery = normalized
            self._database_gallery = database
            self._gallery_mtime_ns = 0 if database else self._mtime()

    @staticmethod
    def _load_gallery(path: Path) -> list[dict]:
        if not path.is_file():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        entries = []
        if not isinstance(raw, list):
            return entries
        for item in raw:
            try:
                label = str(item["label"]).strip()
                vector = np.asarray(item["embedding"], dtype=np.float32)
            except (KeyError, TypeError, ValueError):
                continue
            if label and vector.ndim == 1 and vector.size == 128 and np.isfinite(vector).all():
                entries.append({"label": label, "embedding": vector})
        return entries

    def encode_face(self, image: np.ndarray) -> tuple[np.ndarray, dict]:
        if self.detector is None or self.recognizer is None:
            raise RuntimeError(f"Face models are unavailable: {self.status}")
        height, width = image.shape[:2]
        self.detector.setInputSize((width, height))
        _, faces = self.detector.detect(image)
        if faces is None or len(faces) != 1:
            found = 0 if faces is None else len(faces)
            raise ValueError(f"Expected exactly one face, found {found}")
        face = faces[0]
        x, y, box_width, box_height = [float(value) for value in face[:4]]
        detection_confidence = float(face[-1])
        if detection_confidence < settings.face_detection_score:
            raise ValueError("Face detection confidence is below the configured enrollment threshold")
        if min(box_width, box_height) < settings.face_min_face_size:
            raise ValueError(
                f"Face is too small; minimum width and height are {settings.face_min_face_size} pixels"
            )
        left = max(0, int(x))
        top = max(0, int(y))
        right = min(width, int(x + box_width))
        bottom = min(height, int(y + box_height))
        crop = image[top:bottom, left:right]
        if crop.size == 0:
            raise ValueError("Face crop is outside the image")
        sharpness = float(cv2.Laplacian(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), cv2.CV_64F).var())
        if sharpness < settings.face_min_face_sharpness:
            raise ValueError("Face image is too blurry for enrollment")
        aligned = self.recognizer.alignCrop(image, face)
        embedding = self.recognizer.feature(aligned).flatten().astype(np.float32)
        if embedding.size != 128 or not np.isfinite(embedding).all() or float(np.linalg.norm(embedding)) == 0:
            raise RuntimeError("SFace returned an invalid embedding")
        self.status = "ready"
        return embedding, {
            "width": width,
            "height": height,
            "face_box": [left, top, right - left, bottom - top],
            "detection_confidence": min(1.0, max(0.0, detection_confidence)),
            "sharpness": sharpness,
        }

    def analyze(self, frame, threshold: float | None = None) -> list[dict]:
        if self.detector is None or self.recognizer is None:
            return []
        self._refresh_gallery()
        try:
            height, width = frame.shape[:2]
            self.detector.setInputSize((width, height))
            _, faces = self.detector.detect(frame)
            self.status = "ready"
        except Exception as exc:
            self.status = f"inference error: {exc}"
            return []
        if faces is None:
            return []
        match_threshold = settings.face_threshold if threshold is None else threshold
        results = []
        for face in faces:
            try:
                aligned = self.recognizer.alignCrop(frame, face)
                embedding = self.recognizer.feature(aligned).flatten().astype(np.float32)
                if embedding.size != 128 or not np.isfinite(embedding).all() or float(np.linalg.norm(embedding)) == 0:
                    self.status = "inference error: SFace returned an invalid embedding"
                    continue
            except Exception as exc:
                self.status = f"inference error: {exc}"
                continue
            self.status = "ready"
            best, similarity = self._match_best(embedding)
            label = best["label"] if best is not None else None
            known = label is not None and similarity >= match_threshold
            x, y, box_width, box_height = [int(value) for value in face[:4]]
            confidence = min(1.0, max(0.0, similarity))
            results.append({
                "type": "face",
                "label": label if known else "UNKNOWN USER",
                "identity": label if known else None,
                "identity_status": "recognized" if known else "unknown",
                "user_id": best.get("user_id") if known and best is not None else None,
                "profile_id": best.get("profile_id") if known and best is not None else None,
                "class_name": "face",
                "confidence": round(confidence, 3),
                "similarity": round(similarity, 6),
                "similarity_threshold": round(match_threshold, 6),
                "detection_confidence": round(float(face[-1]), 3),
                "box": [x, y, box_width, box_height],
                "severity": "info",
                "model": self.name,
            })
        return results

    def _match_best(self, embedding: np.ndarray) -> tuple[dict | None, float]:
        best = None
        best_score = -1.0
        norm = float(np.linalg.norm(embedding))
        if norm == 0:
            return None, best_score
        with self._gallery_lock:
            gallery = list(self.gallery)
        for item in gallery:
            ref = item["embedding"]
            denominator = norm * float(np.linalg.norm(ref))
            if denominator == 0:
                continue
            score = float(np.dot(embedding, ref) / denominator)
            if score > best_score:
                best, best_score = item, score
        return best, best_score

    def _match(self, embedding: np.ndarray) -> tuple[str | None, float]:
        best, score = self._match_best(embedding)
        return (best["label"] if best is not None else None), score

    def match(self, embedding: np.ndarray, threshold: float | None = None):
        match_threshold = settings.face_threshold if threshold is None else threshold
        label, similarity = self._match(embedding)
        if label is None or similarity < match_threshold:
            return None, similarity
        return label, similarity
