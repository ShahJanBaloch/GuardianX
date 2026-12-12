"""CPU person detection using Intel's retail SSD model or an OpenCV HOG fallback."""

from __future__ import annotations

import cv2
import numpy as np

from app.ai.model_artifacts import verify_catalog_file
from app.config import settings


class PersonDetectionService:
    name = "Intel person-detection-retail-0013"

    def __init__(self):
        self.detector = None
        self.net = None
        self.status = "unavailable"
        self.backend = "none"
        self.input_width = 544
        self.input_height = 320
        self._load()

    @property
    def details(self) -> dict:
        return {
            "name": self.name if self.backend == "intel-ssd" else "OpenCV default HOG people detector",
            "status": self.status,
            "backend": self.backend,
            "classes": ["person"],
            "confidence_threshold": settings.person_confidence,
            "license": "Apache-2.0",
            "input_shape": [1, 3, self.input_height, self.input_width] if self.net is not None else None,
            "limitations": "Retail SSD expects mostly upright, full-body pedestrians; HOG is a lower-accuracy fallback.",
        }

    def _load(self):
        backend = settings.person_backend
        if backend not in {"auto", "intel", "hog"}:
            self.status = "error: PERSON_BACKEND must be auto, intel or hog"
            return
        if backend != "hog":
            xml, xml_status = verify_catalog_file("person", "person-detection-retail-0013.xml")
            binary, bin_status = verify_catalog_file("person", "person-detection-retail-0013.bin")
            if xml is not None and binary is not None:
                try:
                    if xml != settings.person_model_xml.resolve() or binary != settings.person_model_bin.resolve():
                        raise ValueError("configured person paths do not match the verified catalog")
                    if hasattr(cv2.dnn, "readNetFromOpenVINO"):
                        self.net = cv2.dnn.readNetFromOpenVINO(str(xml), str(binary))
                    else:
                        self.net = cv2.dnn.readNet(str(xml), str(binary))
                    self.net.setPreferableBackend(cv2.dnn.DNN_BACKEND_OPENCV)
                    self.net.setPreferableTarget(cv2.dnn.DNN_TARGET_CPU)
                    self.backend = "intel-ssd"
                    self.status = "ready"
                    return
                except Exception as exc:
                    self.net = None
                    if backend == "intel":
                        self.status = f"error: {exc}"
                        return
            elif backend == "intel":
                self.status = xml_status if xml is None else bin_status
                return
        try:
            self.detector = cv2.HOGDescriptor()
            self.detector.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())
            self.backend = "hog"
            self.status = "ready"
        except Exception as exc:
            self.status = f"error: {exc}"

    def analyze(self, frame, threshold: float | None = None) -> list[dict]:
        if self.net is not None:
            return self._analyze_intel(frame, threshold)
        if self.detector is not None:
            return self._analyze_hog(frame, threshold)
        return []

    def _analyze_intel(self, frame, threshold: float | None = None) -> list[dict]:
        height, width = frame.shape[:2]
        threshold = settings.person_confidence if threshold is None else threshold
        scale = min(self.input_width / width, self.input_height / height)
        resized_width = max(1, round(width * scale))
        resized_height = max(1, round(height * scale))
        pad_left = (self.input_width - resized_width) // 2
        pad_top = (self.input_height - resized_height) // 2
        resized = cv2.resize(frame, (resized_width, resized_height), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((self.input_height, self.input_width, 3), 114, dtype=np.uint8)
        canvas[pad_top:pad_top + resized_height, pad_left:pad_left + resized_width] = resized
        try:
            blob = cv2.dnn.blobFromImage(canvas, scalefactor=1.0, size=(self.input_width, self.input_height), swapRB=False)
            self.net.setInput(blob)
            output = np.asarray(self.net.forward()).reshape(-1, 7)
            candidates = []
            for row in output:
                if int(row[1]) != 1:
                    continue
                confidence = float(row[2])
                if not np.isfinite(confidence) or confidence < threshold:
                    continue
                left = (float(row[3]) - pad_left) / scale
                top = (float(row[4]) - pad_top) / scale
                right = (float(row[5]) - pad_left) / scale
                bottom = (float(row[6]) - pad_top) / scale
                left, top = max(0, left), max(0, top)
                right, bottom = min(width, right), min(height, bottom)
                if right > left and bottom > top:
                    candidates.append(([int(left), int(top), int(right - left), int(bottom - top)], confidence))
            if not candidates:
                self.status = "ready"
                return []
            indices = cv2.dnn.NMSBoxes(
                [item[0] for item in candidates],
                [item[1] for item in candidates],
                threshold,
                0.45,
            )
            self.status = "ready"
            return [self._result(*candidates[int(index)]) for index in np.asarray(indices).reshape(-1)]
        except Exception as exc:
            self.status = f"inference error: {exc}"
            return []

    def _analyze_hog(self, frame, threshold: float | None = None) -> list[dict]:
        height, width = frame.shape[:2]
        threshold = settings.person_confidence if threshold is None else threshold
        if height < 128 or width < 64:
            return []
        try:
            boxes, weights = self.detector.detectMultiScale(
                frame, winStride=(8, 8), padding=(8, 8), scale=1.05
            )
            self.status = "ready"
        except Exception as exc:
            self.status = f"inference error: {exc}"
            return []
        results = []
        for box, weight in zip(boxes, weights):
            score = float(weight)
            if score < max(0.35, threshold):
                continue
            x, y, box_width, box_height = [int(value) for value in box]
            results.append(self._result([x, y, box_width, box_height], min(1.0, score), score))
        return results

    @staticmethod
    def _result(box: list[int], confidence: float, raw_score: float | None = None) -> dict:
        return {
            "type": "person",
            "label": "Person",
            "class_name": "person",
            "confidence": round(min(1.0, max(0.0, confidence)), 3),
            "score_type": "classifier probability" if raw_score is None else "HOG decision score, not probability",
            "box": box,
            "severity": "info",
        }
