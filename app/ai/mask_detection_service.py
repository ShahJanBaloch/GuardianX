"""Verified ONNX mask/no-mask classification or detection."""

from __future__ import annotations

import cv2
import numpy as np

from app.ai.model_artifacts import verify_artifact, verify_catalog_file
from app.ai.onnx_detector import VerifiedOnnxDetector
from app.config import settings


class MaskDetectionService:
    name = "Administrator-approved ONNX mask/no-mask model"

    def __init__(self):
        self.artifact = None
        self.net = None
        self.detector = None
        self.object_detector = None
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
            "confidence_threshold": settings.mask_confidence,
            "source": self.artifact.source_url if self.artifact else None,
            "license": self.artifact.license_name if self.artifact else None,
            "limitations": "Classifier boxes are YuNet face ROIs, not independently trained mask boxes; uncertain/low-quality crops do not raise compliance events.",
        }

    def _load(self):
        artifact, status = verify_artifact("mask")
        if artifact is None:
            self.status = status
            return
        try:
            if artifact.backend == "face-classifier":
                self._load_classifier(artifact)
            else:
                self.object_detector = VerifiedOnnxDetector(artifact)
            self.artifact = artifact
            self.backend = artifact.backend
            self.status = "ready"
        except Exception as exc:
            self.status = f"error: {exc}"

    def _load_classifier(self, artifact):
        labels = set(artifact.labels)
        if not labels.intersection(settings.mask_names) or not labels.intersection(settings.no_mask_names):
            raise ValueError("manifest labels do not map to configured mask and no-mask classes")
        input_config = artifact.config.get("input", {})
        if input_config.get("layout") not in {"NHWC", "NCHW"} or input_config.get("color") not in {"RGB", "BGR"}:
            raise ValueError("face classifier manifest must declare NHWC or NCHW RGB/BGR input")
        if artifact.config.get("output_activation") not in {"softmax", "none"}:
            raise ValueError("face classifier manifest must declare output_activation as softmax or none")
        indices = artifact.config.get("output_indices", {})
        if set(indices) != labels:
            raise ValueError("face classifier manifest requires an output index for every label")
        yunet, _ = verify_catalog_file("yunet")
        if yunet is None:
            raise ValueError("verified YuNet weights are required for mask face crops")
        self.detector = cv2.FaceDetectorYN.create(
            str(yunet), "", (320, 320), settings.face_detection_score, 0.3, 5000
        )
        self.net = cv2.dnn.readNetFromONNX(str(artifact.path))
        self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
        self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)

    def _face_boxes(self, frame) -> list[list[int]]:
        if self.detector is None:
            return []
        height, width = frame.shape[:2]
        self.detector.setInputSize((width, height))
        _, faces = self.detector.detect(frame)
        if faces is None:
            return []
        return [[int(value) for value in face[:4]] for face in faces]

    @staticmethod
    def _quality(crop) -> list[str]:
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        flags = []
        if float(cv2.Laplacian(gray, cv2.CV_64F).var()) < 12:
            flags.append("blur")
        brightness = float(gray.mean())
        if brightness < 25 or brightness > 245:
            flags.append("extreme_exposure")
        return flags

    def analyze(self, frame, face_boxes: list[list[int]] | None = None, threshold: float | None = None) -> list[dict]:
        if self.artifact is None:
            return []
        if self.backend == "face-classifier":
            return self._analyze_classifier(frame, self._face_boxes(frame) if face_boxes is None else face_boxes, threshold)
        return self._analyze_detector(frame, threshold)

    def _analyze_classifier(self, frame, boxes: list[list[int]], threshold: float | None = None) -> list[dict]:
        if self.net is None:
            return []
        height, width = frame.shape[:2]
        threshold = settings.mask_confidence if threshold is None else threshold
        input_config = self.artifact.config["input"]
        if input_config["layout"] == "NHWC":
            _, input_height, input_width, _ = input_config["shape"]
        else:
            _, _, input_height, input_width = input_config["shape"]
        indices = self.artifact.config["output_indices"]
        results = []
        for x, y, box_width, box_height in boxes:
            if box_width < settings.mask_min_face_size or box_height < settings.mask_min_face_size:
                continue
            left, top = max(0, x), max(0, y)
            right, bottom = min(width, x + box_width), min(height, y + box_height)
            crop = frame[top:bottom, left:right]
            if crop.size == 0:
                continue
            quality_flags = self._quality(crop)
            resized = cv2.resize(crop, (input_width, input_height), interpolation=cv2.INTER_LINEAR)
            if input_config["color"] == "RGB":
                resized = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
            tensor = resized.astype(np.float32)
            normalization = input_config["normalization"]
            if normalization == "x / 127.5 - 1":
                tensor = tensor / 127.5 - 1.0
            elif normalization == "x / 255":
                tensor = tensor / 255.0
            try:
                tensor = tensor[None, ...] if input_config["layout"] == "NHWC" else tensor.transpose(2, 0, 1)[None, ...]
                self.net.setInput(tensor)
                probabilities = np.asarray(self.net.forward()).reshape(-1)
            except Exception as exc:
                self.status = f"inference error: {exc}"
                return []
            if probabilities.size != len(self.artifact.labels) or not np.isfinite(probabilities).all():
                self.status = "inference error: mask classifier returned invalid output"
                return []
            if self.artifact.config["output_activation"] == "softmax":
                if float(probabilities.min()) < 0 or not np.isclose(float(probabilities.sum()), 1.0, atol=1e-3):
                    self.status = "inference error: mask classifier returned invalid softmax probabilities"
                    return []
            else:
                probabilities = probabilities - probabilities.max()
                probabilities = np.exp(probabilities)
                probabilities /= probabilities.sum()
            scored = sorted(
                ((float(probabilities[int(indices[label])]), label) for label in self.artifact.labels),
                reverse=True,
            )
            confidence, class_name = scored[0]
            margin = confidence - scored[1][0] if len(scored) > 1 else confidence
            if confidence < threshold:
                continue
            condition = "mask" if class_name in settings.mask_names else "no_mask"
            reliable = not quality_flags and margin >= settings.mask_min_margin
            if not reliable and "low_margin" not in quality_flags and margin < settings.mask_min_margin:
                quality_flags.append("low_margin")
            results.append({
                "type": "mask",
                "label": "Mask detected" if condition == "mask" else "No mask detected",
                "class_name": class_name,
                "condition": condition if reliable else "uncertain",
                "predicted_condition": condition,
                "confidence": round(confidence, 3),
                "margin": round(margin, 3),
                "reliable": reliable,
                "quality_flags": quality_flags,
                "box": [left, top, right - left, bottom - top],
                "severity": "warning" if condition == "no_mask" and reliable else "info",
                "verification_status": "unverified",
                "model_source": self.artifact.source_url,
                "box_source": "YuNet face ROI",
            })
        self.status = "ready"
        return results

    def _analyze_detector(self, frame, threshold: float | None = None) -> list[dict]:
        height, width = frame.shape[:2]
        results = []
        try:
            predictions = self.object_detector.predict(frame, threshold)
        except Exception as exc:
            self.status = f"inference error: {exc}"
            return []
        for class_name, confidence, box in predictions:
            if class_name in settings.mask_names:
                condition, label, severity = "mask", "Mask detected", "info"
            elif class_name in settings.no_mask_names:
                condition, label, severity = "no_mask", "No mask detected", "warning"
            else:
                continue
            x, y, box_width, box_height = box
            left, top = max(0, x), max(0, y)
            right, bottom = min(width, x + box_width), min(height, y + box_height)
            if right <= left or bottom <= top:
                continue
            quality_flags = self._quality(frame[top:bottom, left:right])
            reliable = not quality_flags
            results.append({
                "type": "mask",
                "label": label,
                "class_name": class_name,
                "condition": condition if reliable else "uncertain",
                "predicted_condition": condition,
                "confidence": round(confidence, 3),
                "reliable": reliable,
                "quality_flags": quality_flags,
                "box": [left, top, right - left, bottom - top],
                "severity": severity if reliable else "info",
                "verification_status": "unverified",
                "model_source": self.artifact.source_url,
                "box_source": "detector",
            })
        self.status = "ready"
        return results
