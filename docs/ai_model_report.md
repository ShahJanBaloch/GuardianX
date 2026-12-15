# GUARDIAN-X AI model decision and test report

Status date: 2026-11-24. This is a CPU-first prototype decision record, not an
accuracy or safety certification. AI alerts require administrator review, do not
grant door access, do not identify strangers by guessing names, and do not
establish criminal intent.

## Current integration status

| Capability | Runtime model | Status | Supported output |
|---|---|---|---|
| Face detection and recognition | OpenCV Zoo YuNet + SFace | Ready; local hashes verified | Face boxes, 128-dimensional embeddings, enrolled identity or `UNKNOWN USER` |
| Person/intrusion | OpenCV default HOG people detector | Ready | Person boxes and restricted-zone transitions |
| Person/intrusion alternative | Intel `person-detection-retail-0013` | Unavailable; publisher checksum mismatch | Would output person boxes; not loaded |
| Mask/no-mask | Administrator-approved ONNX classifier or detector | Unavailable; no approved artifact | Would output mask condition, box and confidence |
| Weapon | Administrator-approved ONNX detector | Unavailable; no approved artifact | Would output `UNVERIFIED AI ALERT`, weapon class, box and confidence |

No model is claimed to be 100% accurate. Mask, weapon and Intel-DNN accuracy has
not been measured because no approved weights or held-out annotations are
available. The face gallery was empty during the local benchmark, so every
detected face correctly remained `UNKNOWN`.

## Model documentation

### 1. YuNet face detector

- **Model:** `face_detection_yunet_2023mar.onnx`.
- **Official source:** [OpenCV Zoo YuNet model card](https://github.com/opencv/opencv_zoo/blob/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/README.md), pinned to OpenCV Zoo commit `48b10fa505aeb51fbd127fc60a5c660040e823b7`.
- **Classes/output:** face bounding boxes, five landmarks and detection score.
- **Pretrained weights:** bundled locally under `models/`; 232,589 bytes;
  SHA-256 `8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4`.
- **License:** MIT.
- **Dependencies:** Python, NumPy, OpenCV DNN; no GPU runtime.
- **CPU compatibility:** yes, `DNN_BACKEND_OPENCV` / `DNN_TARGET_CPU`.
- **Inference requirements/results:** approximately 0.23 MB of weights plus
  OpenCV runtime overhead. The combined YuNet+SFace service measured a 112.4 ms
  mean on the Windows benchmark below; per-model latency was not separated.
- **Testing:** `scripts/test_ai_models.py --model face`; evaluate face boxes and
  identities with `scripts/evaluate_ai_models.py` and held-out YOLO annotations.
  Test daylight, low light, angle, distance, occlusion and group scenes.

### 2. SFace face embedding model

- **Model:** `face_recognition_sface_2021dec.onnx`.
- **Official source:** [OpenCV Zoo SFace model card](https://github.com/opencv/opencv_zoo/blob/48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_recognition_sface/README.md), same pinned OpenCV Zoo commit.
- **Classes/output:** 128-dimensional face embedding; it is not a classifier and
  has no identity classes. Identities come only from the consented local gallery.
- **Pretrained weights:** bundled locally; 38,696,353 bytes; SHA-256
  `0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79`.
- **License:** Apache-2.0.
- **Dependencies:** Python, NumPy, OpenCV DNN and a verified YuNet crop.
- **CPU compatibility:** yes, CPU only in this application.
- **Inference requirements/results:** approximately 38.7 MB of weights plus
  runtime overhead. Raspberry Pi support and performance are outside this
  Windows-only deployment scope and have not been measured.
- **Matching/test:** cosine similarity against all enrolled reference vectors.
  The best match must meet `FACE_MATCH_THRESHOLD`; otherwise the result is
  `UNKNOWN USER`. Similarity is not a probability. Measure true accepts, false
  accepts, false rejects and unknown-face detections on a held-out consented set.

### 3. OpenCV HOG person detector

- **Model:** OpenCV default HOG people detector with its built-in SVM coefficients.
- **Official source:** [OpenCV HOGDescriptor API](https://docs.opencv.org/4.x/d5/d33/structcv_1_1HOGDescriptor.html).
- **Classes/output:** `person` boxes with HOG decision scores, not probabilities.
- **Pretrained weights:** supplied by the installed OpenCV build; no separate
  download or model file.
- **License:** Apache-2.0.
- **Dependencies:** Python, NumPy and OpenCV.
- **CPU compatibility:** yes; active lightweight fallback.
- **Inference requirements/results:** no external weight download. On the Windows
  benchmark, mean latency was 175.2 ms, p95 186.7 ms and maximum 317.9 ms.
  HOG is less robust than modern DNN detectors, especially for partial bodies,
  unusual poses, occlusion, low light and crowded scenes.
- **Testing:** `scripts/test_ai_models.py --model person` and the annotation
  evaluator. Test actual camera viewpoints, entry/exit, boundary waiting,
  multiple people and empty scenes. Zone entry is based on box-center position;
  tune `SURVEILLANCE_ZONE` to the restricted area.

### 4. Intel person-detection-retail-0013 — rejected for now

- **Model:** Intel Open Model Zoo `person-detection-retail-0013`, FP16 IR.
- **Official source:** [pinned model card](https://github.com/openvinotoolkit/open_model_zoo/blob/27a654e312e7aa89ad72648784753d522e3a0a4e/models/intel/person-detection-retail-0013/README.md) and [pinned release metadata](https://github.com/openvinotoolkit/open_model_zoo/blob/27a654e312e7aa89ad72648784753d522e3a0a4e/models/intel/person-detection-retail-0013/model.yml).
- **Classes/output:** `person`; input shape `[1, 3, 320, 544]`.
- **Pretrained weights:** XML/BIN were not retained. For the 2023.0 FP16 XML,
  publisher metadata specifies 571,233 bytes and SHA-256
  `99ad3d4580a0123bef05ff77b6f46ccec16de974d1f5699fb94cd842e3242c6aa641f4977f9a5bb2f0fab42fe51cbb63`.
  The served XML had the same size but SHA-256
  `19556695d2b18255fe5593d388ae69ba7f9a2f5c3f986bde8356741d0db26e89`.
  Older 2022.1/2022.3 and 2023.0 FP32/FP16 candidates also failed release-pinned
  checksums.
- **License:** Apache-2.0.
- **Dependencies:** OpenCV DNN; OpenVINO IR support in the OpenCV build.
- **CPU compatibility:** intended for CPU, but not integrated or benchmarked.
- **Decision:** fail closed. An observed hash is not substituted for a publisher
  checksum. `enabled: false` in `pretrained_catalog.json` prevents download and
  loading; HOG remains active. Reconsider only after the publisher resolves the
  mismatch or supplies a verifiable release.

### 5. Mask classifier candidate — not approved

- **Model:** community ONNX conversion `mask_detector.onnx` from
  [Dao-Dung/face-mask-detector-onnx](https://huggingface.co/Dao-Dung/face-mask-detector-onnx),
  pinned to revision `7f17625a18e809737e4ac44d39fc949994c4c1d1`.
- **Classes/output:** model-card labels `mask`, `no_mask`; classifier output
  indices 0 and 1. Boxes come from YuNet face ROIs, not an independently trained
  mask detector.
- **Pretrained weights:** not bundled or enabled. Candidate metadata records
  9,564,435 bytes and SHA-256
  `fcc9e8d5a19b8000e11fbae4e2cb40315c477c32c5dbf533d3a00f84fd258c00`.
- **License:** the model card claims MIT, but upstream model/dataset license
  provenance has not been independently established. This is not sufficient for
  activation.
- **Dependencies:** OpenCV DNN, NumPy and verified YuNet weights.
- **CPU compatibility/intended input:** NHWC `[1,224,224,3]`, RGB,
  `x / 127.5 - 1`; approximately 9.6 MB of weights. CPU inference is plausible,
  but no latency or accuracy measurement is available.
- **Limitations/testing:** low-quality, blurred, extremely dark/bright or
  low-margin results are marked uncertain and do not raise compliance events.
  Test with held-out masked/unmasked faces across lighting, angle, occlusion and
  skin tones before approving any artifact.

### 6. Weapon detector — no approved model

- **Model/source/classes/weights/license:** none approved. There is no verified
  lightweight gun/knife artifact with complete publisher, dataset, label and
  license provenance in this workspace.
- **Dependencies/CPU compatibility:** the integration accepts ONNX through
  OpenCV DNN on CPU, but requirements cannot be estimated until an artifact is
  selected and benchmarked.
- **Decision:** standard COCO YOLO weights do not satisfy the weapon requirement.
  Do not enable a detector unless its documented labels cover the configured
  weapon classes and include a firearm class. Every result must remain an
  `UNVERIFIED AI ALERT` until an administrator confirms or dismisses it.
- **Testing:** inspect the model card, label map, dataset and license first;
  then benchmark and evaluate each class on held-out images/video, including
  weapon-like objects and empty scenes. Measure false alerts per hour as well as
  precision, recall, F1 and mAP.

## Verified local CPU smoke benchmark

The generated report is [docs/ai_smoke_report.json](ai_smoke_report.json).
It used one non-held-out bus example image already present in the local Python
environment and repeated it in memory 21 times. The image is a runtime fixture,
not application data, training data or an accuracy annotation set.

- Environment: Windows 10 build 26300, Python 3.11.9, OpenCV 4.11.0,
  NumPy 2.1.1, 12 logical CPUs; CPU inference only.
- YuNet+SFace: ready; mean 112.4 ms, p95 128.4 ms, min 92.9 ms, max 171.0 ms.
  Two faces were returned per repetition, all `UNKNOWN` because the gallery was
  empty.
- HOG: ready; mean 175.2 ms, p95 186.7 ms, min 125.8 ms, max 317.9 ms.
  One person box was returned per repetition.
- Mask and weapon: unavailable because no approved manifest was configured;
  their near-zero timings represent no inference, not model performance.
- `accuracy_measured` is `false`. Detection counts are smoke observations, not
  proof of precision, recall or correct identity.

These figures are not a guarantee for 1280×720 live video or other CPUs.
Measure the Windows deployment host with actual camera footage. Lower
resolution or increase sampling intervals if capture cannot keep up.

## Live-camera verification

On 2026-11-24 the physical Windows webcam was exercised both through the
server-managed camera and through `scripts/test_live_camera.py`. The controlled
benchmark captured 121 frames at 640×360 in 10.328 seconds (11.72 measured FPS),
completed 40 CPU inference cycles and reported no capture or model errors. HOG
person inference averaged 27.94 ms (p95 29.2 ms); the combined face service ran
20 times and averaged 14.44 ms (p95 16.7 ms). These are this host's observations,
not accuracy claims or guarantees at other resolutions.

The application camera opened camera 0 through DirectShow at 1280×720. Start,
fresh snapshot, MJPEG, stop/offline 503 responses, two stop/start cycles, and a
subsequent online restart were verified. The server generated unknown-face
events with photo, thumbnail and MP4 evidence; all 24 evidence files from the
test session decoded successfully. Event 10 rendered in the dashboard as
`UNKNOWN USER` with its event ID, camera source and unverified review status.

Details and remaining limitations are recorded in
[docs/AI_TEST_REPORT.md](AI_TEST_REPORT.md).

## Sampling and event architecture

The camera capture loop submits work only every `AI_EVERY_N_FRAMES`. A single
background AI worker runs person, face, mask and weapon models on their own
intervals. The newest pending frame replaces older pending frames and the result
queue is bounded, preventing inference from stalling capture indefinitely.

With defaults and a sustained 20 FPS, person runs about every 9 captured frames,
face about every 18, and optional mask/weapon about every 36. Real rates depend
on capture and worker throughput. Cached face boxes are supplied to the mask
classifier only while recent.

Events contain a UTC timestamp, captured photo, model result and confidence when
available. Warning/critical events can also create a thumbnail, short MP4 and
administrator alert. Evidence writes are atomic, failed persistence rolls back
owned files, and cooldown is recorded only after a successful database write.

- Unknown face: informational identity-verification event; no guessed name.
- Mask: configurable compliance event; uncertain results are suppressed.
- Weapon: urgent unverified alert; administrator review is mandatory.
- Restricted-zone entry: neutral security event, optionally requiring fresh PIR
  motion or an unauthorized open reed switch. Normal movement is not labeled
  criminal or suspicious.
- Authentication: repeated PIN or fingerprint failures raise an access-denial
  alert at `AUTH_FAILURE_THRESHOLD`; the Arduino remains fail-locked.

## Setup and independent testing

Install dependencies, configure `.env`, then download only the pinned official
face artifacts:

```powershell
.\.venv\Scripts\python.exe scripts/download_face_models.py
```

Run a smoke test without database or evidence writes. `--repeat` repeats a still
image in memory for latency sampling; video uses `--sample-every` and
`--max-frames`:

```powershell
.\.venv\Scripts\python.exe scripts/test_ai_models.py --source path\to\image_or_video.mp4 --model face --repeat 21 --output docs/face-smoke.json
.\.venv\Scripts\python.exe scripts/test_ai_models.py --source path\to\image_or_video.mp4 --model person --sample-every 3 --max-frames 300 --output docs/person-smoke.json
```

Run the automated suite:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The 2026-11-24 final local run passed 174 tests plus 26 subtests with no
failures. Coverage includes artifact provenance, threshold fallback, registration, metric calculations,
sampling/async bounds, evidence rollback, sensor freshness, alert review,
authentication lockouts and authenticated AI/alert APIs. See
[docs/AI_TEST_REPORT.md](AI_TEST_REPORT.md) for exact commands, live-camera
observations and limitations. Tests do not replace physical hardware or
held-out model evaluation.

## Annotation-based accuracy evaluation

Do not infer accuracy from smoke detections. Create a held-out YOLO-style dataset:

```text
dataset/
  classes.txt
  images/test/
  labels/test/
```

Each label line is `class_id center_x center_y width height` with normalized
values from 0 to 1. Use an empty label file only for a verified negative frame.
For a video, annotations are named `<video_stem>_<frame:06d>.txt` or
`<frame:06d>.txt` inside the `--labels` directory.

```powershell
.\.venv\Scripts\python.exe scripts/evaluate_ai_models.py --source dataset --split test --model person --output docs/person-evaluation.json
.\.venv\Scripts\python.exe scripts/evaluate_ai_models.py --source dataset --split test --model all --include-detections --output docs/all-model-evaluation.json
```

The evaluator performs one-to-one IoU matching per class and sample and reports
true positives, false positives, false negatives, precision, recall, F1,
all-point interpolated AP and mAP at the configured IoU threshold (default 0.5).
Face identities map to class names and non-enrolled faces to `unknown`; mask
aliases normalize `with_mask` to `mask` and `without_mask` to `no_mask`.
Uncertain mask results are excluded. Metrics are marked invalid when annotations,
a ready service, analyzed frames or error-free inference are missing.

For deployment evaluation, vary lighting, distance, angle, occlusion, camera
position and crowd density. Keep subjects and recording sessions disjoint across
train/validation/test. Record operating thresholds and model hashes with every
report.

## Optional fine-tuning workflow

No model is trained from scratch by this project. Fine-tuning is optional and
must use a license-compatible documented dataset:

```text
dataset/
  images/train/  images/val/  images/test/
  labels/train/  labels/val/  labels/test/
```

Use YOLO annotation lines as above. Freeze augmentation and hyperparameters,
tune only on validation data, and evaluate once on the held-out test set. Export
the selected model to non-pickle ONNX, inspect its exact output layout and label
order, document model/dataset licenses, then register it:

```powershell
.\.venv\Scripts\python.exe scripts/register_model.py --kind weapon --weight path\to\approved_weapon.onnx --source-url https://publisher.example/model-card --dataset-url https://publisher.example/dataset --license "Model and dataset license notes" --labels gun knife pistol rifle
```

Registration is unapproved by default. After independent testing and
administrator review, rerun with `--replace --approve`. The loader verifies exact
size, SHA-256, path containment, schema, labels, HTTPS provenance, license and ONNX
format before execution. Fine-tuned weights remain separate from application
source under `models/approved/`.

## Deployment verification

- Physical webcam capture, snapshots, MJPEG and CPU inference were verified on
  the Windows host; see [docs/LIVE_CAMERA_SETUP.md](LIVE_CAMERA_SETUP.md) and
  [docs/live_camera_report.json](live_camera_report.json).
- Arduino Mega, R307, keypad, PIR, reed switch, relay and alarm transitions still
  require validation with the physical devices on the deployment machine.
- Live MySQL operations, migrations, retention and backup/restore were exercised;
  repeat backup/restore validation on the deployment host.
- Held-out face, person, mask and weapon datasets with measured error rates are
  still required. This deployment is Windows-only; Raspberry Pi is not supported
  or part of the implementation scope.
- Consent, notice signage, access control, encryption and retention policy for
  biometric images and embeddings remain deployment responsibilities.
