"""CPU ONNX detector for common YOLO export layouts, without pickle loading."""

from __future__ import annotations

import cv2
import numpy as np

from app.ai.model_artifacts import VerifiedArtifact
from app.config import settings


class VerifiedOnnxDetector:
    def __init__(self, artifact: VerifiedArtifact):
        self.artifact = artifact
        self.net = cv2.dnn.readNetFromONNX(str(artifact.path))
        self.input_size = settings.onnx_input_size

    def predict(self, frame, confidence_threshold: float | None = None) -> list[tuple[str, float, list[int]]]:
        height, width = frame.shape[:2]
        scale = min(self.input_size / width, self.input_size / height)
        resized_width = max(1, round(width * scale))
        resized_height = max(1, round(height * scale))
        pad_left = (self.input_size - resized_width) // 2
        pad_top = (self.input_size - resized_height) // 2
        resized = cv2.resize(frame, (resized_width, resized_height), interpolation=cv2.INTER_LINEAR)
        canvas = np.full((self.input_size, self.input_size, 3), 114, dtype=np.uint8)
        canvas[pad_top:pad_top + resized_height, pad_left:pad_left + resized_width] = resized
        blob = cv2.dnn.blobFromImage(canvas, scalefactor=1 / 255.0, size=(self.input_size, self.input_size), swapRB=True)
        self.net.setInput(blob)
        output = np.asarray(self.net.forward())
        if output.ndim == 3 and output.shape[0] == 1:
            output = output[0]
        if output.ndim != 2:
            raise ValueError(f"unsupported ONNX output rank: {output.shape}")
        threshold = settings.yolo_confidence if confidence_threshold is None else confidence_threshold
        rows = self._decode(output, threshold)
        if not rows:
            return []
        selected = []
        for class_id in range(len(self.artifact.labels)):
            class_rows = [row for row in rows if row[5] == class_id]
            if not class_rows:
                continue
            indices = cv2.dnn.NMSBoxes(
                [row[:4] for row in class_rows],
                [row[4] for row in class_rows],
                threshold,
                0.45,
            )
            selected.extend(class_rows[int(index)] for index in np.asarray(indices).reshape(-1))
        results = []
        for x, y, box_width, box_height, confidence, class_id in selected:
            left = int(round((x - pad_left) / scale))
            top = int(round((y - pad_top) / scale))
            right = int(round((x + box_width - pad_left) / scale))
            bottom = int(round((y + box_height - pad_top) / scale))
            left, top = max(0, left), max(0, top)
            right, bottom = min(width, right), min(height, bottom)
            if right <= left or bottom <= top:
                continue
            class_name = self.artifact.labels[int(class_id)]
            results.append((class_name, float(confidence), [left, top, right - left, bottom - top]))
        return results

    def _decode(self, output: np.ndarray, threshold: float) -> list[list[float]]:
        class_count = len(self.artifact.labels)
        channels_first = output.shape[0] in {4 + class_count, 5 + class_count} and output.shape[1] > 32
        end_to_end = not channels_first and output.shape[1] == 6 and output.shape[0] > 32
        if channels_first:
            output = output.T
        channels = output.shape[1]
        if end_to_end:
            return [
                [float(row[0]), float(row[1]), float(row[2] - row[0]), float(row[3] - row[1]), float(row[4]), int(row[5])]
                for row in output
                if float(row[4]) >= threshold and 0 <= int(row[5]) < class_count
            ]
        if channels not in {4 + class_count, 5 + class_count}:
            raise ValueError(
                f"ONNX output width {channels} does not match {class_count} manifest labels; "
                "expected a raw YOLO or end-to-end NMS export"
            )
        has_objectness = channels == 5 + class_count
        rows = []
        for row in output:
            if not np.isfinite(row).all():
                continue
            class_scores = row[5 if has_objectness else 4:]
            class_id = int(np.argmax(class_scores))
            confidence = float(class_scores[class_id])
            if has_objectness:
                confidence *= float(row[4])
            if confidence < threshold:
                continue
            center_x, center_y, box_width, box_height = map(float, row[:4])
            rows.append([
                center_x - box_width / 2,
                center_y - box_height / 2,
                box_width,
                box_height,
                confidence,
                class_id,
            ])
        return rows
