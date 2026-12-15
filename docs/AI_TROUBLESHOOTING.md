# AI troubleshooting

Use this guide for GUARDIAN-X on Windows. Preserve logs and evidence while
diagnosing; do not bypass safety checks, invent detection results, or execute
untrusted model files.

## Camera appears connected but no live image

Check `GET /api/status`, not only `isOpened()`:

- `online` must be true.
- `last_frame_at` must be recent and `frame_age_seconds` within
  `CAMERA_FRAME_TIMEOUT_SECONDS`.
- `read_failures`, `error`, backend, index, and actual resolution must be reviewed.

OpenCV may open a device but return no decodable frames. GUARDIAN-X then reports
the camera unavailable and returns 503 for snapshot/stream. Confirm Windows camera
privacy permission, close apps holding the camera, reconnect USB power, and try
the correct `CAMERA_INDICES`. DirectShow warnings that an index cannot be used do
not prove that every camera is unavailable; inspect the active index error.

## Camera start or select fails

A truthful 503 means no usable first frame was obtained. Check `error` in the
response/status, camera permissions, device manager, cable, and index. Open
attempts are bounded by `CAMERA_OPEN_ATTEMPTS`; increasing the count is not a
substitute for fixing device access.

If the error says the previous worker is still stopping, wait until
`connection: stopped`, then start again. The guard intentionally prevents two
capture threads from owning one device. An earlier immediate restart crashed the
server process; the guard and regression tests were added and subsequent cycles
succeeded.

## Snapshot is stale, fails, or returns 503

A snapshot is accepted only while the capture is online and the frame is fresh.
Stop the camera, fix capture, and restart it; do not force stale buffers into the
dashboard. Check `STORAGE_ROOT`, capture paths, free disk space, and filesystem
permissions for evidence writes. Snapshot encoding failures must remain errors,
not fake successful images.

## MJPEG stream fails

Confirm the camera is online before opening `/api/camera/stream`. A 503 while
stopped or stale is expected. A 200 response must have
`multipart/x-mixed-replace; boundary=frame` and changing frame content. Check
browser/network interruptions and server logs. Do not leave multiple consumers
open unnecessarily; stop the stream and camera during device troubleshooting.

## High frame age or poor CPU throughput

Check measured capture FPS, frame age, read failures, and per-service status
latency. At 1280×720, live HOG can cost substantially more than the 640×360
benchmark. Reduce `CAMERA_WIDTH`/`CAMERA_HEIGHT`, increase
`AI_EVERY_N_FRAMES` or the per-model intervals, and avoid extra camera consumers.
Inference uses a bounded worker and latest-frame-wins scheduling; this protects
capture but does not mean every frame is analyzed. CPU latency samples are not
accuracy measurements.

## Face model unavailable

Check the exact local paths configured by `YUNET_MODEL` and `SFACE_MODEL`, their
sizes, and SHA-256 values against [AI_MODEL_AUDIT.md](AI_MODEL_AUDIT.md). Missing
or altered artifacts must fail closed. Do not substitute a similarly named ONNX
file. If an official replacement is needed, audit its source, model card,
license, labels, preprocessing, CPU support, load, and inference before approval.

The system Python and project `.venv` may have different packages. Use
`.\.venv\Scripts\python.exe`; a system `python` reporting `No module named pytest`
does not mean the project environment is incomplete.

## Face enrollment rejected

Enrollment requires an image upload, successful decode, within the configured
size limit, exactly one clear face, minimum face size, and minimum sharpness.
Use a well-lit, sharp, front-facing image with margin around the face. Retake the
image rather than lowering every quality gate to force enrollment.

Only an active administrator can manage biometrics. Enroll with consent and an
existing active user. Duplicate samples, transactional rollback, and gallery
refresh errors must be fixed, not hidden. Do not expose profile images,
embeddings, or storage paths through public responses.

## Every face is UNKNOWN USER

An empty gallery correctly produces unknown results. Confirm the intended active
user has an approved profile and readable samples, and that reference embeddings
were refreshed after changes. Disabled users are excluded from the runtime
gallery.

The verified cosine threshold is 0.363 and YuNet detection score is 0.8. Improve
lighting, angle, distance, and sample quality before changing thresholds. Evaluate
false accepts and false rejects on a consented held-out set; never lower the
threshold merely to force a name. The system must not guess names or
automatically enroll strangers.

## Mask model unavailable

No supplied artifact met the activation policy. The legacy Keras H5 candidate
failed under Keras 3; installing converters or editing labels to bypass that
failure is not an approved fix. The community ONNX candidate lacks independently
established upstream provenance.

Inspect the exact model card, dataset, license, labels, output order,
preprocessing, CPU dependency support, and load/inference tests. Register an
approved non-pickle ONNX artifact with `scripts/register_model.py`, then perform
held-out masked/unmasked evaluation across lighting, angle, occlusion, and skin
tones. Uncertain or low-quality crops must not raise compliance events.

## Weapon model unavailable or alert disputed

No approved lightweight weapon artifact is present. Standard COCO YOLO weights
are not weapon detectors and must not be relabeled as such. A gun/knife folder
name is not evidence of model purpose.

A future prediction must be labeled `UNVERIFIED AI ALERT`, include its documented
class and box, and require administrator confirmation or dismissal. Do not state
that a person is carrying a weapon as a confirmed fact from an AI result alone.
If an alert is wrong, dismiss it with an audit note and preserve the original
model provenance. Evaluate false alerts per hour and class-specific metrics
before activation.

## Person/restricted-zone behavior is wrong

HOG is a lower-accuracy fallback and is sensitive to partial bodies, unusual
poses, occlusion, low light, and crowding. The Intel IR artifact was rejected
because publisher checksums did not match the served files; do not enable it by
ignoring the mismatch.

Calibrate `SURVEILLANCE_ZONE` to the real camera view and test entry, exit,
boundary waiting, multiple people, and empty scenes. Zone placement uses the box
center. If sensor fusion is enabled, verify fresh PIR motion and reed-switch
state; stale sensor state cannot satisfy the rule. Normal movement must not be
described as criminal or suspicious.

## Database or migration errors

Use the dedicated least-privilege MySQL runtime account, not root. Verify the
URL encoding, MySQL service, database name, and grants. Apply migrations in order
with the project's Alembic setup and inspect the exact failing revision. Back up
the database before schema changes. Do not delete migration files or stamp a
revision without verifying actual table state.

A `cryptography` error during MySQL caching-SHA2 authentication indicates a
missing dependency in the selected Python environment. Install the project's
pinned dependencies in `.venv` rather than changing authentication to an
insecure mode.

## Arduino, PIR, keypad, fingerprint, relay, or alarm issues

Check the selected COM port, USB connection, baud rate, heartbeat status, wiring,
and device logs. Use the administrator hardware page and serial reconnect control.
Do not send an unlock command directly to bypass authorization state. Fingerprint
templates remain on the R307; verify enrollment IDs and firmware responses.

Unit tests do not prove physical wiring or safety. Test the relay with the lock
load disconnected, use proper driver/flyback protection, respect module voltage
levels, and preserve mechanical emergency egress. A disconnected Arduino must not
be reported as a successful access grant.

## Administrator login or 401/403 responses

Use an active administrator account and renew the session by signing in. The
application uses a signed session cookie, not a biometric public endpoint. Check
that `SECRET_KEY` is configured consistently and was not rotated while sessions
were active. Do not disable administrator checks to make a test pass.

For trusted-LAN use, configure HTTPS and set `SESSION_HTTPS_ONLY=true`. Do not
expose the development server directly to the public internet.

## Tests fail

Run the exact suite with the project environment:

```powershell
cd S:\GUARDIANX
.\.venv\Scripts\python.exe -m pytest -q
```

The verified final run was 174 passed and 26 subtests passed, with six
warnings. Camera fixtures representing online captures must set a fresh frame
timestamp and an opened capture; an annotated image alone is not a live camera.
Do not weaken freshness checks to satisfy stale fixtures.

Review the complete traceback and exact failing test. Keep fixes scoped to the
verified defect and rerun the full suite. Smoke detections, a successful API
response, or a camera opening alone are not proof of model accuracy or complete
system behavior.

## Reporting a problem

Record date/time, Windows build, Python/OpenCV versions, camera index/backend and
actual resolution, sanitized `.env` settings, `/api/health`, `/api/status`,
server logs, failing command, and expected versus observed result. Do not include
session cookies, database passwords, biometric images, embeddings, or private
paths in public reports. Preserve original evidence when an event is under
review.
