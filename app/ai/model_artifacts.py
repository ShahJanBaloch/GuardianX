"""Checksum and provenance gates for local pretrained model artifacts."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

from app.config import settings


@dataclass(frozen=True)
class VerifiedArtifact:
    kind: str
    path: Path
    labels: tuple[str, ...]
    source_url: str
    license_name: str
    format: str = "onnx"
    backend: str = "opencv-dnn"
    config: dict = field(default_factory=dict)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _valid_hash(value: object) -> bool:
    return isinstance(value, str) and len(value) == 64 and all(ch in "0123456789abcdef" for ch in value.lower())


def _https_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    parsed = urlparse(value)
    return parsed.scheme == "https" and bool(parsed.netloc) and parsed.username is None and parsed.password is None


def _valid_size(value: object) -> bool:
    return type(value) is int and value > 0


def _valid_classifier_config(labels: tuple[str, ...], config: dict) -> bool:
    input_config = config.get("input", {})
    output_indices = config.get("output_indices", {})
    if not isinstance(input_config, dict) or not isinstance(output_indices, dict):
        return False
    shape = input_config.get("shape")
    if not isinstance(shape, list) or len(shape) != 4:
        return False
    if any(type(value) is not int or value < 1 for value in shape) or shape[0] != 1:
        return False
    layout = input_config.get("layout")
    if layout == "NHWC":
        valid_shape = shape[3] == 3
    elif layout == "NCHW":
        valid_shape = shape[1] == 3
    else:
        return False
    if not valid_shape or input_config.get("color") not in {"RGB", "BGR"}:
        return False
    if input_config.get("normalization") not in {"x / 127.5 - 1", "x / 255", "none"}:
        return False
    if config.get("output_activation") not in {"softmax", "none"}:
        return False
    if set(output_indices) != set(labels):
        return False
    indices = list(output_indices.values())
    return (
        all(type(value) is int for value in indices)
        and set(indices) == set(range(len(labels)))
    )


def catalog_entry(name: str) -> dict:
    try:
        catalog = json.loads(settings.pretrained_catalog.read_text(encoding="utf-8"))
        item = catalog["models"][name]
    except (OSError, KeyError, TypeError, json.JSONDecodeError) as exc:
        raise ValueError(f"pretrained catalog entry {name!r} is unavailable: {exc}") from exc
    if not isinstance(item, dict):
        raise ValueError(f"pretrained catalog entry {name!r} is invalid")
    return item


def verify_catalog_file(name: str, filename: str | None = None) -> tuple[Path | None, str]:
    try:
        item = catalog_entry(name)
        if item.get("enabled") is False:
            reason = str(item.get("reason") or item.get("status") or "disabled by publisher verification")
            return None, f"unavailable: {reason}"
        if filename is None:
            relative = item["path"]
            expected = item
        else:
            relative = filename
            expected = item["files"][filename]
        if Path(relative).name != relative:
            return None, "unavailable: catalog path must be a filename"
        candidate = (settings.pretrained_catalog.parent / relative).resolve()
        candidate.relative_to(settings.pretrained_catalog.parent.resolve())
        expected_hash = str(expected["sha256"]).lower()
        expected_size = int(expected["size"])
    except (KeyError, TypeError, ValueError, OSError) as exc:
        return None, f"unavailable: invalid {name} catalog entry ({exc})"
    if not _valid_hash(expected_hash) or not _valid_size(expected_size):
        return None, f"unavailable: invalid {name} checksum metadata"
    if not candidate.is_file():
        return None, f"unavailable: {name} weights missing"
    if candidate.stat().st_size != expected_size:
        return None, f"unavailable: {name} size does not match catalog"
    if sha256_file(candidate) != expected_hash:
        return None, f"unavailable: {name} SHA-256 does not match catalog"
    return candidate, "ready"


def verify_artifact(kind: str) -> tuple[VerifiedArtifact | None, str]:
    if kind not in {"mask", "weapon"}:
        return None, "unsupported artifact kind"
    manifest_path = settings.model_manifest
    if not manifest_path.is_file():
        return None, "unavailable: verified model manifest not configured"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if manifest.get("schema_version") != 2:
            return None, "unavailable: model manifest schema_version must be 2"
        item = manifest["models"][kind]
        if item.get("approved") is not True:
            return None, f"unavailable: {kind} artifact is not administrator-approved"
        relative_path = item["path"]
        expected_hash = str(item["sha256"]).lower()
        expected_size = item["size"]
        raw_labels = item["labels"]
        source_url = str(item["source_url"]).strip()
        license_name = str(item["license"]).strip()
        artifact_format = str(item.get("format", "onnx")).lower()
        backend = str(item.get("backend", "opencv-dnn")).lower()
        config = item.get("config", {})
    except (AttributeError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        return None, f"unavailable: invalid {kind} manifest ({exc})"
    if not isinstance(relative_path, str) or not relative_path.strip() or Path(relative_path).is_absolute():
        return None, "unavailable: model path must be relative to the models directory"
    if not _valid_hash(expected_hash) or not _valid_size(expected_size):
        return None, "unavailable: manifest SHA-256 and size are invalid"
    if not isinstance(raw_labels, list) or not raw_labels:
        return None, "unavailable: manifest labels must be a non-empty list"
    if any(not isinstance(label, str) or not label.strip() for label in raw_labels):
        return None, "unavailable: manifest labels must be non-empty strings"
    labels = tuple(label.strip().lower() for label in raw_labels)
    if len(set(labels)) != len(labels):
        return None, "unavailable: manifest labels must be unique"
    if not _https_url(source_url) or not license_name:
        return None, "unavailable: manifest requires an HTTPS source URL and license"
    if artifact_format != "onnx" or Path(relative_path).suffix.lower() != ".onnx":
        return None, "unavailable: only non-pickle ONNX artifacts are accepted"
    if backend not in {"opencv-dnn", "face-classifier"} or (kind == "weapon" and backend != "opencv-dnn"):
        return None, "unavailable: unsupported ONNX backend"
    if not isinstance(config, dict):
        return None, "unavailable: manifest config must be an object"
    if backend == "face-classifier" and not _valid_classifier_config(labels, config):
        return None, "unavailable: invalid face-classifier input/output configuration"
    candidate = (manifest_path.parent / relative_path).resolve()
    try:
        candidate.relative_to(manifest_path.parent.resolve())
    except ValueError:
        return None, "unavailable: model path must remain inside models directory"
    if not candidate.is_file():
        return None, "unavailable: approved model file is missing"
    if candidate.stat().st_size != expected_size:
        return None, "unavailable: model size does not match manifest"
    if sha256_file(candidate) != expected_hash:
        return None, "unavailable: model SHA-256 does not match manifest"
    return VerifiedArtifact(
        kind=kind,
        path=candidate,
        labels=labels,
        source_url=source_url,
        license_name=license_name,
        format=artifact_format,
        backend=backend,
        config=config,
    ), "ready"
