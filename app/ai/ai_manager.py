"""Sampled CPU inference coordinator with a bounded asynchronous worker."""

from __future__ import annotations

import threading
import time
from collections import deque

from app.ai.event_rules import EventRules
from app.ai.face_recognition_service import FaceRecognitionService
from app.ai.mask_detection_service import MaskDetectionService
from app.ai.person_detection_service import PersonDetectionService
from app.ai.weapon_detection_service import WeaponDetectionService
from app.config import settings


class AIManager:
    def __init__(self):
        self.face = FaceRecognitionService()
        self.person = PersonDetectionService()
        self.mask = MaskDetectionService()
        self.weapon = WeaponDetectionService()
        self.rules = EventRules.from_dict({})
        self.last_inference_ms: dict[str, float] = {}
        self.last_services_run: set[str] = set()
        self.last_analysis_at: float | None = None
        self._inference_lock = threading.Lock()
        self._condition = threading.Condition()
        self._result_lock = threading.Lock()
        self._pending = None
        self._results = deque(maxlen=2)
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_face_boxes: list[list[int]] = []
        self._last_face_frame = -10**9

    @property
    def status(self) -> dict[str, str]:
        return {
            "face": self.face.status,
            "person": self.person.status,
            "mask": self.mask.status,
            "weapon": self.weapon.status,
        }

    @property
    def details(self) -> dict:
        models = {name: service.details for name, service in {
            "face": self.face,
            "person": self.person,
            "mask": self.mask,
            "weapon": self.weapon,
        }.items()}
        models["face"]["similarity_threshold"] = self.rules.face_match_threshold
        models["person"]["confidence_threshold"] = self.rules.person_confidence
        models["mask"]["confidence_threshold"] = self.rules.mask_confidence
        models["weapon"]["confidence_threshold"] = self.rules.weapon_confidence
        return {
            "models": models,
            "rules": self.rules.as_dict(),
            "sampling": {
                "outer_every_n_frames": settings.ai_every_n_frames,
                "person_every_n_frames": settings.person_every_n_frames,
                "face_every_n_frames": settings.face_every_n_frames,
                "mask_every_n_frames": settings.mask_every_n_frames,
                "weapon_every_n_frames": settings.weapon_every_n_frames,
            },
            "execution": "single bounded worker; latest frame wins; CPU only",
            "worker_running": self.is_running(),
            "last_analysis_at": self.last_analysis_at,
            "analysis_age_seconds": self.analysis_age_seconds(),
        }

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def analysis_age_seconds(self) -> float | None:
        if self.last_analysis_at is None:
            return None
        return round(max(0.0, time.time() - self.last_analysis_at), 3)

    def update_rules(self, values: dict) -> dict:
        with self._inference_lock:
            merged = EventRules.from_dict({**self.rules.as_dict(), **values})
            self.rules = merged
        return merged.as_dict()

    def start(self):
        with self._condition:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop_event.clear()
            self._thread = threading.Thread(target=self._worker, name="guardianx-ai", daemon=True)
            self._thread.start()

    def stop(self):
        self._stop_event.set()
        with self._condition:
            self._pending = None
            self._condition.notify_all()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self._thread = None
        with self._result_lock:
            self._results.clear()
        self.last_inference_ms.clear()
        self.last_services_run.clear()
        self.last_analysis_at = None

    def submit(self, frame, frame_number: int):
        if self._thread is None or not self._thread.is_alive():
            return
        with self._condition:
            self._pending = (frame, frame_number, time.monotonic())
            self._condition.notify()

    def drain_results(self) -> list[dict]:
        with self._result_lock:
            results = list(self._results)
            self._results.clear()
        return results

    def _worker(self):
        while not self._stop_event.is_set():
            with self._condition:
                while self._pending is None and not self._stop_event.is_set():
                    self._condition.wait(timeout=0.5)
                if self._stop_event.is_set():
                    return
                frame, frame_number, captured_at = self._pending
                self._pending = None
            detections, services_run, errors = self._analyze_with_metadata(frame, frame_number)
            with self._result_lock:
                self._results.append({
                    "frame": frame,
                    "frame_number": frame_number,
                    "captured_at": captured_at,
                    "detections": detections,
                    "services_run": services_run,
                    "services_skipped": sorted({"person", "face", "mask", "weapon"} - services_run),
                    "errors": errors,
                })

    def analyze(self, frame, frame_number: int) -> list[dict]:
        detections, _, _ = self._analyze_with_metadata(frame, frame_number)
        return detections

    def analyze_with_metadata(self, frame, frame_number: int, record_state: bool = True) -> dict:
        timings: dict[str, float] = {}
        detections, services_run, errors = self._analyze_with_metadata(
            frame, frame_number, timings=timings, record_state=record_state
        )
        return {
            "frame_number": frame_number,
            "detections": detections,
            "services_run": sorted(services_run),
            "services_skipped": sorted({"person", "face", "mask", "weapon"} - services_run),
            "errors": errors,
            "inference_ms": timings if not record_state else dict(self.last_inference_ms),
            "rules": self.rules.as_dict(),
        }

    def _analyze_with_metadata(
        self,
        frame,
        frame_number: int,
        timings: dict[str, float] | None = None,
        record_state: bool = True,
    ) -> tuple[list[dict], set[str], list[str]]:
        timings = {} if timings is None else timings
        service_names = ("person", "face", "mask", "weapon")
        status_snapshot = {name: getattr(self, name).status for name in service_names}
        with self._inference_lock:
            rules = EventRules.from_dict(self.rules.as_dict())
            results = []
            services_run = set()
            errors = []
            face_boxes = self._last_face_boxes
            last_face_frame = self._last_face_frame
            if frame_number % settings.person_every_n_frames == 0 and self._runnable("person"):
                services_run.add("person")
                results += self._run("person", lambda: self.person.analyze(frame, rules.person_confidence), errors, timings, record_state)
            if frame_number % settings.face_every_n_frames == 0 and self._runnable("face"):
                services_run.add("face")
                faces = self._run("face", lambda: self.face.analyze(frame, rules.face_match_threshold), errors, timings, record_state)
                results += faces
                face_boxes = [item["box"] for item in faces]
                last_face_frame = frame_number
            if frame_number % settings.mask_every_n_frames == 0 and self._runnable("mask"):
                services_run.add("mask")
                active_face_boxes = face_boxes if frame_number - last_face_frame <= settings.face_every_n_frames * 2 else None
                results += self._run(
                    "mask",
                    lambda: self.mask.analyze(frame, face_boxes=active_face_boxes, threshold=rules.mask_confidence),
                    errors, timings, record_state,
                )
            if frame_number % settings.weapon_every_n_frames == 0 and self._runnable("weapon"):
                services_run.add("weapon")
                results += self._run(
                    "weapon",
                    lambda: self.weapon.analyze(frame, rules.weapon_confidence),
                    errors, timings, record_state,
                )
            if record_state:
                self.last_inference_ms = dict(timings)
                self.last_services_run = services_run
                self.last_analysis_at = time.time()
                self._last_face_boxes = face_boxes
                self._last_face_frame = last_face_frame
            else:
                for name, status in status_snapshot.items():
                    getattr(self, name).status = status
            return results, services_run, errors

    def _runnable(self, name: str) -> bool:
        status = getattr(self, name).status
        return status == "ready" or status.startswith("inference error")

    def _run(
        self,
        name: str,
        operation,
        errors: list[str],
        timings: dict[str, float],
        record_state: bool = True,
    ) -> list[dict]:
        started = time.perf_counter()
        service = getattr(self, name)
        previous_status = service.status
        try:
            results = operation()
            if record_state and previous_status.startswith("inference error") and service.status == previous_status:
                service.status = "ready"
        except Exception as exc:
            errors.append(f"{name}: {exc}")
            results = []
            if record_state:
                service.status = f"inference error: {exc}"
        timings[name] = round((time.perf_counter() - started) * 1000, 1)
        return results
