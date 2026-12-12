from __future__ import annotations

import importlib
import json
from pathlib import Path

import torch

ROOT = Path(__file__).resolve().parents[1]
PATHS = [
    ROOT / "models/Real-time-face-mask-detection-main/runs/s_runs/s_train/face_mask_detector_s/weights/best.pt",
    ROOT / "models/Real-time-face-mask-detection-main/runs/train/face_mask_detector/weights/best.pt",
    ROOT / "models/realtime-weapon-detection-main/best.pt",
]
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

classes = []
for module_name, class_name in ALLOWED:
    classes.append(getattr(importlib.import_module(module_name), class_name))
torch.serialization.add_safe_globals(classes)

report = {}
for path in PATHS:
    try:
        checkpoint = torch.load(path, map_location="cpu", weights_only=True)
        model = checkpoint.get("model") if isinstance(checkpoint, dict) else None
        names = checkpoint.get("names") if isinstance(checkpoint, dict) else None
        report[str(path.relative_to(ROOT))] = {
            "safe_load": "passed",
            "checkpoint_keys": sorted(checkpoint) if isinstance(checkpoint, dict) else [],
            "epoch": checkpoint.get("epoch") if isinstance(checkpoint, dict) else None,
            "best_fitness": checkpoint.get("best_fitness") if isinstance(checkpoint, dict) else None,
            "names": names or (getattr(model, "names", None) if model is not None else None),
            "class_count": checkpoint.get("nc") if isinstance(checkpoint, dict) else None,
            "checkpoint_license": checkpoint.get("license") if isinstance(checkpoint, dict) else None,
            "checkpoint_docs": checkpoint.get("docs") if isinstance(checkpoint, dict) else None,
            "train_results_shape": list(checkpoint.get("train_results", {}).shape) if hasattr(checkpoint.get("train_results", {}), "shape") else None,
            "train_metrics": checkpoint.get("train_metrics") if isinstance(checkpoint, dict) else None,
            "train_args": {
                key: checkpoint.get("train_args", {}).get(key)
                for key in ("imgsz", "batch", "epochs", "optimizer", "seed", "data")
            } if isinstance(checkpoint, dict) else {},
            "model_class": type(model).__name__ if model is not None else None,
            "model_yaml": getattr(model, "yaml", None) if model is not None else None,
            "parameter_count": sum(p.numel() for p in model.parameters()) if model is not None else None,
            "state_dict_tensors": len(model.state_dict()) if model is not None else None,
            "ema_present": isinstance(checkpoint, dict) and checkpoint.get("ema") is not None,
        }
    except Exception as exc:
        report[str(path.relative_to(ROOT))] = {
            "safe_load": "failed",
            "exception_type": type(exc).__name__,
            "exception": str(exc),
        }

print(json.dumps(report, indent=2, default=str))
