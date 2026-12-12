from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

import cv2
import numpy as np
import onnx
import onnxsim
import torch

from validate_detector_candidates import CANDIDATES, ROOT, load_candidate, predict
from app.ai.model_artifacts import VerifiedArtifact
from app.ai.onnx_detector import VerifiedOnnxDetector
from scripts.evaluate_ai_models import detection_metrics, iou, read_ground_truth


SELECTED = {
    "mask": ("mask_yolov8s", "mask_yolov8s.onnx", ("mask", "no_mask")),
    "weapon": ("weapon_yolov8s", "weapon_yolov8s.onnx", ("grenade", "knife", "pistol", "rifle", "shotgun")),
}


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def export_candidate(kind, candidate_name, filename, labels):
    source = CANDIDATES[candidate_name]
    checkpoint, model, names = load_candidate(source)
    destination = ROOT / "models/deployed" / filename
    dummy = torch.zeros((1, 3, 640, 640), dtype=torch.float32)
    torch.onnx.export(
        model,
        (dummy,),
        str(destination),
        input_names=["images"],
        output_names=["detections"],
        opset_version=12,
        dynamo=False,
        external_data=False,
        do_constant_folding=True,
        verbose=False,
    )
    graph = onnx.load(str(destination))
    graph, valid = onnxsim.simplify(graph)
    if not valid:
        raise ValueError(f"{kind} simplified ONNX graph failed validation")
    onnx.checker.check_model(graph)
    license_name = str(checkpoint.get("license") or "MIT License claimed by upstream README; no LICENSE file supplied")
    onnx.helper.set_model_props(graph, {
        "guardianx.kind": kind,
        "guardianx.labels": json.dumps(list(labels)),
        "guardianx.source_checkpoint": str(source.relative_to(ROOT)),
        "guardianx.source_checkpoint_sha256": sha256_file(source),
        "guardianx.license": license_name,
    })
    onnx.save(graph, str(destination))
    output_shape = [dim.dim_value for dim in graph.graph.output[0].type.tensor_type.shape.dim]
    expected_shape = [1, 4 + len(labels), 8400]
    if output_shape != expected_shape:
        raise ValueError(f"{kind} ONNX output shape {output_shape} does not match {expected_shape}")
    return destination, {
        "path": str(destination.relative_to(ROOT)),
        "size": destination.stat().st_size,
        "sha256": sha256_file(destination),
        "input_shape": [1, 3, 640, 640],
        "output_shape": output_shape,
        "labels": list(labels),
        "source_checkpoint": str(source.relative_to(ROOT)),
        "source_checkpoint_sha256": sha256_file(source),
        "source_checkpoint_names": names,
        "embedded_license": license_name,
    }


def prediction_dicts(detector, frame, threshold):
    return [
        {"class_name": class_name, "class": class_name, "confidence": confidence, "box": box}
        for class_name, confidence, box in detector.predict(frame, threshold)
    ]


def compare_predictions(torch_model, torch_names, detector, image_paths, threshold):
    compared = 0
    matched = 0
    max_confidence_delta = 0.0
    for image_path in image_paths:
        frame = cv2.imread(str(image_path))
        if frame is None:
            continue
        expected = predict(torch_model, torch_names, frame, threshold)
        actual = prediction_dicts(detector, frame, threshold)
        compared += 1
        remaining = list(actual)
        for item in expected:
            best = None
            best_iou = 0.0
            for candidate in remaining:
                if candidate["class"] != item["class"]:
                    continue
                overlap = iou(item["box"], candidate["box"])
                if overlap > best_iou:
                    best, best_iou = candidate, overlap
            if best is not None and best_iou >= 0.8:
                delta = abs(float(item["confidence"]) - float(best["confidence"]))
                max_confidence_delta = max(max_confidence_delta, delta)
                if delta <= 0.02:
                    matched += 1
                    remaining.remove(best)
    return {"images_compared": compared, "matched_detections": matched, "max_confidence_delta": round(max_confidence_delta, 6)}


def validate_mask(detector, torch_model, torch_names):
    source = ROOT / "models/Real-time-face-mask-detection-main/data/test"
    classes = ["mask", "no_mask"]
    threshold_reports = {}
    parity_images = []
    timings = {str(value): [] for value in (0.5, 0.6)}
    for image_path in sorted((source / "images").glob("*.jpg")):
        frame = cv2.imread(str(image_path))
        if frame is None:
            continue
        if len(parity_images) < 20:
            parity_images.append(image_path)
        for threshold in (0.5, 0.6):
            start = time.perf_counter()
            detections = prediction_dicts(detector, frame, threshold)
            timings[str(threshold)].append((time.perf_counter() - start) * 1000)
            threshold_reports.setdefault(str(threshold), {"truths": [], "predictions": []})
            threshold_reports[str(threshold)]["truths"].extend(
                read_ground_truth(source / "labels" / f"{image_path.stem}.txt", frame.shape, classes)
            )
            threshold_reports[str(threshold)]["predictions"].extend(
                {"sample_id": image_path.stem, **item} for item in detections
            )
    report = {}
    for threshold, values in threshold_reports.items():
        samples = timings[threshold]
        report[threshold] = {
            "metrics": detection_metrics(values["truths"], values["predictions"], 0.5),
            "latency": {
                "mean_ms": round(sum(samples) / len(samples), 3),
                "p95_ms": round(sorted(samples)[int(len(samples) * 0.95) - 1], 3),
            },
        }
    report["torch_onnx_parity"] = compare_predictions(torch_model, torch_names, detector, parity_images, 0.5)
    return report


def validate_weapon(detector, torch_model, torch_names):
    positive_paths = [ROOT / "models/realtime-weapon-detection-main/weapon_detection.png"]
    positive_paths.extend(sorted((ROOT / "models/realtime-weapon-detection-main/weapon_detection_server/media/images").glob("*.jpg")))
    negative_paths = sorted((ROOT / "models/Real-time-face-mask-detection-main/data/test/images").glob("*.jpg"))
    positive_detections = 0
    negative_detections = 0
    positive_class_counts = {}
    timings = []
    for image_path in positive_paths:
        frame = cv2.imread(str(image_path))
        if frame is None:
            continue
        start = time.perf_counter()
        detections = prediction_dicts(detector, frame, 0.65)
        timings.append((time.perf_counter() - start) * 1000)
        if detections:
            positive_detections += 1
        for item in detections:
            positive_class_counts[item["class_name"]] = positive_class_counts.get(item["class_name"], 0) + 1
    for image_path in negative_paths:
        frame = cv2.imread(str(image_path))
        if frame is None:
            continue
        if prediction_dicts(detector, frame, 0.65):
            negative_detections += 1
    return {
        "confidence_threshold": 0.65,
        "positive_sample_images": len(positive_paths),
        "positive_images_with_detection": positive_detections,
        "positive_detections_by_class": positive_class_counts,
        "negative_screening_images": len(negative_paths),
        "negative_images_with_detection": negative_detections,
        "positive_latency": {
            "mean_ms": round(sum(timings) / len(timings), 3),
            "p95_ms": round(sorted(timings)[int(len(timings) * 0.95) - 1], 3),
        },
        "torch_onnx_parity": compare_predictions(torch_model, torch_names, detector, positive_paths[:6], 0.65),
        "scope": "unlabeled local prediction review and non-weapon screening; no independent accuracy claim",
    }


def main():
    torch.set_num_threads(min(8, 4))
    report = {}
    for kind, (candidate_name, filename, labels) in SELECTED.items():
        destination, metadata = export_candidate(kind, candidate_name, filename, labels)
        artifact = VerifiedArtifact(
            kind=kind,
            path=destination,
            labels=labels,
            source_url="https://github.com/AksharKher-30/Real-time-face-mask-detection" if kind == "mask" else "https://github.com/kmvishn/realtime-weapon-detection",
            license_name=metadata["embedded_license"],
            backend="opencv-dnn",
        )
        detector = VerifiedOnnxDetector(artifact)
        _, torch_model, torch_names = load_candidate(CANDIDATES[candidate_name])
        metadata["opencv_validation"] = validate_mask(detector, torch_model, torch_names) if kind == "mask" else validate_weapon(detector, torch_model, torch_names)
        report[kind] = metadata
        print(kind, "exported and validated", flush=True)
    output = ROOT / "_backups/onnx_export_validation.json"
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
