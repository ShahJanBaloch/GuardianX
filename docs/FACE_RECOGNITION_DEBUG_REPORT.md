# FACE RECOGNITION DEBUG REPORT

- Date: 2026-11-25
- Scope: existing GUARDIAN-X face enrollment, gallery state, preprocessing, live inference, dashboard reporting, and camera lifecycle.
- Result: the original live `UNKNOWN USER` problem was caused by lifecycle/gallery state, not by an invalid SFace model or a broken cosine calculation. Real webcam inference subsequently recognized the enrolled person. The browser-discovered Start/probe race is fixed and retested.

## Evidence and limitations

This report distinguishes four kinds of evidence:

1. Automated tests against the existing Python/JavaScript code.
2. Authenticated API inference on real stored images using the installed YuNet and SFace models.
3. Real Windows DirectShow webcam frames and live server state.
4. Browser DOM, network, and console inspection.

No raw embedding values were printed. The word “unknown” below means that an observed face did not meet the configured identity-similarity threshold; it is not a safety verdict or an access decision.

## Root cause: enrollment eligibility was not recognition eligibility

The project allowed face-photo upload only for active users, but the operational registration flow requires a pending user to provide a face photograph before fingerprint enrollment and activation. This produced an HTTP 409 registration failure. After enrollment was made possible, a pending user still could not be recognized because the live gallery intentionally included active users only.

The observed failing account (user ID 10) was pending. Its stored 128-dimensional embedding was valid, but the gallery excluded the user, so every live comparison correctly had no matching identity and displayed `UNKNOWN USER`.

The fix separates two policies in [app/services/face_profiles.py](../app/services/face_profiles.py):

- `ENROLLABLE_STATUSES = {"pending", "active"}` for adding or replacing enrollment photographs.
- `RECOGNIZABLE_STATUSES = {"active"}` for the live recognition gallery.

User 10 was then changed to the intended active state, with the existing name `SHAH JAN A. REHMAN`, role `operator`, fingerprint fields, and PIN left unchanged. `fingerprint_enrolled` remains false. This repair does not simulate fingerprint enrollment and does not grant access.

## Fingerprint activation now refreshes the face gallery

Before this fix, activating a user after R307 enrollment committed the database status but did not reload the process-wide face gallery. A newly active user could therefore remain unrecognized until a restart or unrelated gallery reload.

[app/hardware/arduino_serial.py](../app/hardware/arduino_serial.py) now supports a face-gallery observer, and [app/main.py](../app/main.py) wires it to the live face service. After fingerprint activation commits, the gallery is reloaded. If that reload fails, activation remains committed and the error is retained rather than hidden or falsely reported as fully successful.

## Model, preprocessing, and embedding audit

The face pipeline uses OpenCV Zoo YuNet for detection/alignment and SFace for 128-dimensional embeddings, both on CPU. The inspected artifacts are present and the live service reports `ready`.

Verified properties:

- Gallery samples are 512 raw bytes: 128 float32 values.
- Stored-photo inference returned a finite, nonzero embedding with the expected 128 dimensions.
- Database samples are stored as little-endian float32 bytes.
- Gallery loading rejects malformed length, non-finite values, and zero-norm embeddings without logging vectors.
- Live SFace inference now applies the same dimension, finite-value, and nonzero-norm checks.
- Similarity uses normalized cosine distance with the existing threshold `0.363`; the threshold was not lowered.
- Detection threshold remains `0.8`.
- Recognition includes active users only.

## Authentication and still-image verification

A controlled server ran on `http://127.0.0.1:8017`. A temporary active administrator was created only for authenticated API verification; it was disabled and then deleted after browser verification. A signed session cookie was received. Health reported MySQL connected, migrations current, camera initially offline, and Arduino disconnected.

Database observation for user 10:

| Field | Observed value |
|---|---|
| Name | SHAH JAN A. REHMAN |
| Status | active |
| Stored samples | 1 |
| Embedding dimensions | 128 |
| Raw embeddings recorded in report | No |

Authenticated API results from [docs/ai_live_api_verification_2026-11-25.json](ai_live_api_verification_2026-11-25.json):

| Input | Identity | Cosine similarity | Threshold | Face detection confidence | Result |
|---|---|---:|---:|---:|---|
| Enrolled stored photograph | SHAH JAN A. REHMAN | 0.994800 | 0.363 | 0.925 | PASS |
| Non-enrolled dataset face | UNKNOWN USER | 0.025059 | 0.363 | 0.927 | Correct non-match |
| Webcam snapshot 1 | SHAH JAN A. REHMAN | 0.532304 | 0.363 | 0.928 | PASS |
| Webcam snapshots 2 and 3 | SHAH JAN A. REHMAN | 0.532304 | 0.363 | 0.928 | PASS |

The three JPEGs were inspected visually and contain the enrolled person. The stored-photo similarity is expected to be higher than webcam similarity because the stored input is the enrollment photograph itself. One known enrollment image and one non-enrolled image are insufficient for false-accept/false-reject calibration; no accuracy percentage is claimed.

## Real webcam verification

Camera 0 opened through DirectShow at 1280×720. The device-reported capture FPS property was 20.0. Live status reached:

```text
state: recognized
identity: SHAH JAN A. REHMAN
camera_index: 0
backend: DSHOW
resolution: [1280, 720]
read_failures: 0
```

The final direct-API camera run recorded 37 frames, zero read failures, and inference times of 331.5 ms for HOG person detection and 152.6 ms for face analysis. These are measured CPU timings, not throughput guarantees.

The MJPEG endpoint returned HTTP 200, `multipart/x-mixed-replace; boundary=frame`, a valid boundary, and a JPEG frame within the first 4096 bytes read. Camera Stop returned HTTP 200, followed by `online: false`, `connection: stopped`, and `live_face.state: offline`.

Saved webcam evidence:

- [docs/live_verification_2026-11-25_snapshot_1.jpg](live_verification_2026-11-25_snapshot_1.jpg)
- [docs/live_verification_2026-11-25_snapshot_2.jpg](live_verification_2026-11-25_snapshot_2.jpg)
- [docs/live_verification_2026-11-25_snapshot_3.jpg](live_verification_2026-11-25_snapshot_3.jpg)

## Camera Start/probe race found in the browser

The initial browser run selected camera 0 and `/api/cameras` returned `[0]`, yet Start returned HTTP 503 with `Camera 1 did not open`. The dashboard refreshes `/api/cameras` periodically while Start probes/selects a device. Both operations previously opened the webcam without one shared lifecycle lock, allowing a secondary probe to race with selection.

The minimal fix in [app/camera/manager.py](../app/camera/manager.py) adds one reentrant `_capture_lock` and uses it to serialize probe, selection, and capture cleanup. Start holds it across probing and selection, tries all successfully probed devices instead of stopping after the first failed candidate, and aborts if Stop occurs before capture opening.

The repeated browser verification clicked Start from Surveillance. `/api/camera/start` returned HTTP 200; the dashboard showed `Online · Cam 0 · 1280×720`. Six subsequent status samples over approximately eight seconds showed:

- Camera 0 online throughout.
- Frame count increasing from 753 to 879.
- Zero read failures.
- Fresh AI analysis.
- `live_face.state: no_face` because no enrolled face was in the camera during this particular run.
- Stop returned HTTP 200 and left `online: false`, `running: false`, and `live_face.state: offline`.

This is honest behavior: when a person is absent, the UI says `No face detected` rather than reusing an old recognized identity.

## Dashboard truthfulness fixes

[app/static/js/dashboard.js](../app/static/js/dashboard.js) now derives the overview identity from current `camera.live_face`, not from historical recognition events. The possible states include `offline`, `pending`, `no_face`, `recognized`, `unknown`, `stale`, and `error`.

The browser confirmed:

- Face and person badges were green only when ready and fresh.
- Mask and weapon badges were warning badges reading `unavailable: verified model manifest not configured`.
- A live no-face frame displayed `Face: No face detected`.
- The camera stream request returned HTTP 200.
- `/api/status`, `/api/cameras`, and `/api/ai/models` returned HTTP 200 after the fix.
- The only console message was the existing Tailwind CDN production-use warning; no JavaScript exception was observed.

Administrator status/model endpoints and camera-status endpoints return `Cache-Control: no-store` so a previous green or recognized state is not reused from a cached response.

## Automated verification

Final focused camera result:

```text
24 passed, 4 warnings, 12 subtests passed in 9.54s
```

Final complete suite after the camera lifecycle changes:

```text
191 passed, 6 warnings, 28 subtests passed in 17.28s
```

The suite includes enrollment/activation behavior, malformed embedding handling, recognition threshold behavior, non-match handling, hardware-triggered gallery refresh, AI scheduling, model status, detector safety semantics, camera fallback, shared capture locking, and the start/stop race guard.

Syntax checks completed successfully:

```text
python -m compileall -q app tests scripts
node --check app/static/js/dashboard.js
```

The six warnings are existing dependency/deprecation/ORM warnings; they do not represent failed tests.

## Safety and unresolved limitations

- A recognized face is telemetry, not authentication, and does not unlock the door.
- Unknown faces remain `UNKNOWN USER`; no guessed name or automatic registration occurs.
- Unknown face recognition alone is not an authorization or buzzer/lockout decision.
- Live `UNKNOWN USER` with a non-enrolled person physically present in front of the webcam: NOT TESTED. A real non-enrolled image was tested through the production API and correctly returned unknown.
- Multi-person live recognition, pose/lighting robustness, and production false-accept/false-reject rates: NOT TESTED due to insufficient controlled subjects and enrollment samples.
- Physical Mega, R307, keypad, LCD, PIR, reed, relay, solenoid, RGB, and buzzer behavior: NOT TESTED.
- The first live API report ends with a `KeyError: 'live_face'` in the temporary report-printer script after the JSON report had already been saved. The server, image inference, webcam capture, stream, and Stop operations completed. The printer was not used as evidence and was removed after final browser verification.

## Checkpoints

Before the debugging changes, a source ZIP and MySQL checkpoint were created:

- [_backups/guardian_x_source_pre_ai_debug_2026-11-24.zip](../_backups/guardian_x_source_pre_ai_debug_2026-11-24.zip): 923 files, 3,043,040 bytes, excluding `.env`, virtual environment, models, data, storage, and caches.
- [_backups/guardian_x_pre_ai_debug_2026-11-24.sql](../_backups/guardian_x_pre_ai_debug_2026-11-24.sql): 490,156 bytes.

The project has no Git metadata, so these files are the checkpoint mechanism.
