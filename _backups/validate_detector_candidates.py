from __future__ import annotations

import importlib
import json
import math
import os
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import torch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.evaluate_ai_models import detection_metrics, read_ground_truth

ALLOWED = [
    ("ultralytics.nn.tasks", "DetectionModel"),
    ("collections", "OrderedDict"),
    ("builtins", "set"),
    ("torch.nn.modules.container", "Sequential"),
    ("torch.nn.modules.container", "ModuleList"),
    ("ultralytics.nn.modules.conv", "Conv"),
    ("ultralytics.nn.modules", "Conv"),
    ("torch.nn.modules.conv", "Conv2d"),
    ("torch._utils", "_rebuild_parameter"),
    ("torch._utils", "_rebuild_tensor_v2"),
    ("torch", "HalfStorage"),
    ("torch", "FloatStorage"),
    ("torch", "LongStorage"),
    ("torch.nn.modules.batchnorm", "BatchNorm2d"),
    ("torch.nn.modules.activation", "SiLU"),
    ("ultralytics.nn.modules.block", "C2f"),
    ("ultralytics.nn.modules", "C2f"),
    ("ultralytics.nn.modules.block", "Bottleneck"),
    ("ultralytics.nn.modules", "Bottleneck"),
    ("ultralytics.nn.modules.block", "SPPF"),
    ("ultralytics.nn.modules", "SPPF"),
    ("torch.nn.modules.pooling", "MaxPool2d"),
    ("torch.nn.modules.upsampling", "Upsample"),
    ("ultralytics.nn.modules.conv", "Concat"),
    ("ultralytics.nn.modules", "Concat"),
    ("ultralytics.nn.modules.head", "Detect"),
    ("ultralytics.nn.modules", "Detect"),
    ("ultralytics.nn.modules.block", "DFL"),
    ("ultralytics.nn.modules", "DFL"),
    ("torch", "Size"),
    ("torch", "device"),
    ("ultralytics.utils", "IterableSimpleNamespace"),
    ("ultralytics.utils.loss", "v8DetectionLoss"),
    ("torch.nn.modules.loss", "BCEWithLogitsLoss"),
    ("ultralytics.utils.tal", "TaskAlignedAssigner"),
    ("ultralytics.utils.loss", "BboxLoss"),
]

CANDIDATES = {
    "mask_yolov8n": ROOT / "models/Real-time-face-mask-detection-main/runs/train/face_mask_detector/weights/best.pt",
    "mask_yolov8s": ROOT / "models/Real-time-face-mask-detection-main/runs/s_runs/s_train/face_mask_detector_s/weights/best.pt",
    "weapon_yolov8s": ROOT / "models/realtime-weapon-detection-main/best.pt",
}


def allow_known_classes():
    classes = [getattr(importlib.import_module(module), name) for module, name in ALLOWED]
    torch.serialization.add_safe_globals(classes)


def load_candidate(path):
    allow_known_classes()
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    model = checkpoint["model"].float().eval()
    raw_names = checkpoint.get("names") or model.names
    names = {int(key): str(value) for key, value in raw_names.items()}
    return checkpoint, model, names


def normalize_class(name):
    return name.strip().lower().replace("-", "_").replace(" ", "_")


def predict(model, names, frame, threshold):
    height, width = frame.shape[:2]
    scale = min(640 / width, 640 / height)
    resized_width = max(1, round(width * scale))
    resized_height = max(1, round(height * scale))
    pad_left = (640 - resized_width) // 2
    pad_top = (640 - resized_height) // 2
    resized = cv2.resize(frame, (resized_width, resized_height), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((640, 640, 3), 114, dtype=np.uint8)
    canvas[pad_top:pad_top + resized_height, pad_left:pad_left + resized_width] = resized
    blob = cv2.dnn.blobFromImage(canvas, scalefactor=1 / 255.0, size=(640, 640), swapRB=True)
    tensor = torch.from_numpy(blob)
    with torch.inference_mode():
        output = model(tensor)
    if isinstance(output, (tuple, list)):
        output = output[0]
    output = output.detach().cpu().numpy()
    if output.ndim != 3 or output.shape[0] != 1:
        raise ValueError(f"unexpected raw output shape: {output.shape}")
    output = output[0]
    class_count = len(names)
    if output.shape[0] not in {4 + class_count, 5 + class_count}:
        raise ValueError(f"unexpected raw output width: {output.shape}")
    output = output.T
    has_objectness = output.shape[1] == 5 + class_count
    class_scores = output[:, 5 if has_objectness else 4:]
    class_ids = np.argmax(class_scores, axis=1)
    confidences = class_scores[np.arange(len(output)), class_ids]
    if has_objectness:
        confidences = confidences * output[:, 4]
    keep = np.flatnonzero(np.isfinite(output).all(axis=1) & (confidences >= threshold))
    rows = []
    for index in keep:
        center_x, center_y, box_width, box_height = map(float, output[index, :4])
        rows.append([
            center_x - box_width / 2,
            center_y - box_height / 2,
            box_width,
            box_height,
            float(confidences[index]),
            int(class_ids[index]),
        ])
    results = []
    for class_id in range(class_count):
        class_rows = [row for row in rows if row[5] == class_id]
        if not class_rows:
            continue
        indices = cv2.dnn.NMSBoxes(
            [row[:4] for row in class_rows],
            [row[4] for row in class_rows],
            threshold,
            0.45,
        )
        for index in np.asarray(indices).reshape(-1):
            x, y, box_width, box_height, confidence, _ = class_rows[int(index)]
            left = int(round((x - pad_left) / scale))
            top = int(round((y - pad_top) / scale))
            right = int(round((x + box_width - pad_left) / scale))
            bottom = int(round((y + box_height - pad_top) / scale))
            left, top = max(0, left), max(0, top)
            right, bottom = min(width, right), min(height, bottom)
            if right <= left or bottom <= top:
                continue
            results.append({
                "class_name": names[class_id],
                "class": normalize_class(names[class_id]),
                "confidence": float(confidence),
                "box": [left, top, right - left, bottom - top],
            })
    return sorted(results, key=lambda item: item["confidence"], reverse=True)


def latency_stats(samples):
    if not samples:
        return {}
    ordered = sorted(samples)
    return {
        "mean_ms": round(sum(samples) / len(samples), 3),
        "median_ms": round(ordered[len(ordered) // 2], 3),
        "p95_ms": round(ordered[min(len(ordered) - 1, math.ceil(len(ordered) * 0.95) - 1)], 3),
        "min_ms": round(ordered[0], 3),
        "max_ms": round(ordered[-1], 3),
    }


def annotate(frame, detections, title):
    output = frame.copy()
    for item in detections:
        x, y, width, height = item["box"]
        color = (0, 180, 0) if item["class"] == "mask" else (0, 0, 255)
        cv2.rectangle(output, (x, y), (x + width, y + height), color, 2)
        text = f"{item['class_name']} {item['confidence']:.2f}"
        cv2.putText(output, text, (x, max(18, y - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 1, cv2.LINE_AA)
    cv2.putText(output, title, (8, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 1, cv2.LINE_AA)
    return output


def make_sheet(records, output_path, columns=4, cell_width=360, cell_height=250):
    rows = math.ceil(len(records) / columns)
    sheet = np.zeros((rows * cell_height, columns * cell_width, 3), dtype=np.uint8)
    for index, (title, frame) in enumerate(records):
        row, column = divmod(index, columns)
        resized = cv2.resize(frame, (cell_width, cell_height), interpolation=cv2.INTER_AREA)
        sheet[row * cell_height:(row + 1) * cell_height, column * cell_width:(column + 1) * cell_width] = resized
        cv2.putText(sheet, title, (column * cell_width + 6, row * cell_height + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (255, 255, 255), 1, cv2.LINE_AA)
    cv2.imwrite(str(output_path), sheet)


def evaluate_mask(candidate_name, model, names):
    source = ROOT / "models/Real-time-face-mask-detection-main/data"
    images_dir = source / "test/images"
    labels_dir = source / "test/labels"
    classes = ["mask", "no_mask"]
    truths = []
    predictions = []
    timings = []
    sheet_records = []
    per_class_examples = {"mask": 0, "no_mask": 0}
    image_count = 0
    for image_path in sorted(images_dir.iterdir()):
        if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png"}:
            continue
        frame = cv2.imread(str(image_path))
        if frame is None:
            raise ValueError(f"cannot decode {image_path}")
        start = time.perf_counter()
        detections = predict(model, names, frame, 0.5)
        timings.append((time.perf_counter() - start) * 1000)
        image_count += 1
        image_truths = read_ground_truth(labels_dir / f"{image_path.stem}.txt", frame.shape, classes)
        truths.extend(image_truths)
        for item in detections:
            predictions.append({"sample_id": image_path.stem, **item})
        expected = {item["class"] for item in image_truths}
        for class_name in ("mask", "no_mask"):
            if class_name in expected and per_class_examples[class_name] < 6:
                sheet_records.append((f"{candidate_name}: {image_path.stem}", annotate(frame, detections, class_name)))
                per_class_examples[class_name] += 1
    metrics = detection_metrics(truths, predictions, 0.5)
    make_sheet(sheet_records, ROOT / f"_backups/{candidate_name}_validation_sheet.jpg")
    return {
        "dataset": str((source / "test").relative_to(ROOT)),
        "evaluation_scope": "repository validation folder; used for model selection, not an independent held-out test",
        "images": image_count,
        "confidence_threshold": 0.5,
        "iou_threshold": 0.5,
        "metrics": metrics,
        "latency": latency_stats(timings),
        "parameter_count": sum(parameter.numel() for parameter in model.parameters()),
    }


def evaluate_weapon(model, names):
    image_paths = [ROOT / "models/realtime-weapon-detection-main/weapon_detection.png"]
    image_paths.extend(sorted((ROOT / "models/realtime-weapon-detection-main/weapon_detection_server/media/images").glob("*.*")))
    negative_paths = sorted((ROOT / "models/Real-time-face-mask-detection-main/data/test/images").glob("*.jpg"))
    timings = []
    negative_timings = []
    detections_by_image = []
    class_counts = {}
    threshold_counts = {str(value): 0 for value in (0.45, 0.55, 0.65, 0.75)}
    negative_images_with_detections = 0
    negative_detections = []
    negative_threshold_counts = {str(value): 0 for value in (0.45, 0.55, 0.65, 0.75)}
    sheet_records = []
    for image_path in image_paths:
        if image_path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp", ".bmp"}:
            continue
        frame = cv2.imread(str(image_path))
        if frame is None:
            continue
        start = time.perf_counter()
        detections = predict(model, names, frame, 0.45)
        timings.append((time.perf_counter() - start) * 1000)
        for threshold in (0.45, 0.55, 0.65, 0.75):
            if any(item["confidence"] >= threshold for item in detections):
                threshold_counts[str(threshold)] += 1
        if detections:
            detections_by_image.append({"image": image_path.name, "detections": detections})
            for item in detections:
                class_counts[item["class_name"]] = class_counts.get(item["class_name"], 0) + 1
        if len(sheet_records) < 20:
            sheet_records.append((image_path.name, annotate(frame, detections, "weapon candidate")))
    for image_path in negative_paths:
        frame = cv2.imread(str(image_path))
        if frame is None:
            continue
        start = time.perf_counter()
        detections = predict(model, names, frame, 0.45)
        negative_timings.append((time.perf_counter() - start) * 1000)
        for threshold in (0.45, 0.55, 0.65, 0.75):
            if any(item["confidence"] >= threshold for item in detections):
                negative_threshold_counts[str(threshold)] += 1
        if detections:
            negative_images_with_detections += 1
            negative_detections.append({"image": image_path.name, "detections": detections})
    make_sheet(sheet_records, ROOT / "_backups/weapon_candidate_validation_sheet.jpg")
    return {
        "evaluation_scope": "unlabeled local sample images; prediction review only, no accuracy claim",
        "images": len(timings),
        "confidence_threshold": 0.45,
        "images_with_detection_at_threshold": threshold_counts,
        "latency": latency_stats(timings),
        "detections_by_class": class_counts,
        "detections_by_image": detections_by_image,
        "negative_screening": {
            "scope": "mask validation images manually treated as non-weapon screening inputs; not a formal negative benchmark",
            "images": len(negative_timings),
            "images_with_detection_at_threshold": negative_threshold_counts,
            "images_with_any_detection": negative_images_with_detections,
            "detections": negative_detections,
            "latency": latency_stats(negative_timings),
        },
        "parameter_count": sum(parameter.numel() for parameter in model.parameters()),
    }


def main():
    torch.set_num_threads(min(8, os.cpu_count() or 4))
    report = {}
    for candidate_name, path in CANDIDATES.items():
        checkpoint, model, names = load_candidate(path)
        warmup = np.zeros((480, 640, 3), dtype=np.uint8)
        for _ in range(3):
            predict(model, names, warmup, 0.5)
        entry = {
            "path": str(path.relative_to(ROOT)),
            "safe_load": "passed",
            "names": names,
            "recorded_metrics": checkpoint.get("train_metrics"),
            "checkpoint_license": checkpoint.get("license"),
        }
        if candidate_name.startswith("mask_"):
            entry.update(evaluate_mask(candidate_name, model, names))
        else:
            entry.update(evaluate_weapon(model, names))
        report[candidate_name] = entry
        print(candidate_name, "complete", flush=True)
    output = ROOT / "_backups/candidate_validation.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
