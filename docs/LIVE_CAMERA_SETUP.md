# Live camera setup and operation

Scope: Windows 10/11, CPU-only GUARDIAN-X, and a DirectShow-compatible webcam.
Raspberry Pi and cloud GPU services are not part of this setup.

## 1. Install and configure

Use the existing project virtual environment. From `S:\GUARDIANX`:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Set a long random `SECRET_KEY` and a dedicated least-privilege MySQL URL in
`.env`. Do not use the MySQL root account for the application and do not commit
secrets. The application refuses the placeholder session secret and a root
runtime account.

Apply the existing schema and migrations using the project's documented database
setup commands. This project has no Raspberry Pi deployment step and does not
train models at startup.

## 2. Verify model files

Keep pretrained weights outside application source under `models/`. Do not
execute unknown weights or scripts. Inspect [AI_MODEL_AUDIT.md](AI_MODEL_AUDIT.md)
before approving any additional model.

The verified local files are:

```text
models/face_detection_yunet_2023mar.onnx
models/face_recognition_sface_2021dec.onnx
```

OpenCV's built-in HOG detector supplies the active person fallback. No separate
person weight file is required. Mask and weapon remain unavailable unless a
verified manifest is approved; do not infer capability from a folder name.

If the verified face files are missing, the existing official downloader can be
used only after auditing its pinned source:

```powershell
.\.venv\Scripts\python.exe scripts/download_face_models.py
```

This is not permission to download unknown replacements. Recheck artifact size,
SHA-256, model card, license, labels, preprocessing, CPU load, and inference
before runtime approval.

## 3. Configure the camera

Relevant `.env` values are shown in [.env.example](../.env.example):

```dotenv
CAMERA_INDICES=0,1
CAMERA_WIDTH=1280
CAMERA_HEIGHT=720
CAMERA_FPS=20
CAMERA_FRAME_TIMEOUT_SECONDS=5
CAMERA_OPEN_ATTEMPTS=5
AI_EVERY_N_FRAMES=3
FACE_EVERY_N_FRAMES=6
PERSON_EVERY_N_FRAMES=3
MASK_EVERY_N_FRAMES=12
WEAPON_EVERY_N_FRAMES=12
UNKNOWN_FACE_COOLDOWN_SECONDS=10
EVENT_COOLDOWN_SECONDS=30
```

Camera indices are not guaranteed. The verified host used index 0 through
DirectShow. Windows privacy settings must allow desktop applications to use the
camera. Close other applications that may hold it exclusively.

`online: true` requires a running capture and a recently decoded frame. An open
device handle alone is insufficient. After `CAMERA_FRAME_TIMEOUT_SECONDS` without
a fresh frame, the camera becomes offline and snapshot/stream requests return
503. This prevents stale images from being presented as live video.

## 4. Start the application

From the project root:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run only one server process because camera and serial services are process-local.
Do not use `--workers 2`. Open `http://127.0.0.1:8000/`, sign in as an active
administrator, and use the existing surveillance/hardware controls.

The server probes configured indices but a candidate is not considered connected
until it produces a decodable frame. Starting, selecting, or switching a camera
returns a truthful 503 when no usable camera frame can be obtained.

## 5. Check health, status, snapshot, and stream

```powershell
curl http://127.0.0.1:8000/api/health
curl http://127.0.0.1:8000/api/status
```

Authenticated dashboard checks:

| Action | Expected result |
|---|---|
| Start camera | `online: true`, index, DirectShow backend, actual resolution, no error |
| Snapshot | HTTP 200 and `image/jpeg`; bytes begin `FF D8 FF` |
| MJPEG | HTTP 200 and `multipart/x-mixed-replace; boundary=frame` |
| Stop camera | `online: false`, index `null`, `connection: stopped` |
| Snapshot/stream while stopped | HTTP 503 |

In the browser, confirm the dashboard says online with the active camera and
actual resolution. Confirm the video changes and the displayed frame age stays
low. A still image alone does not prove a live feed.

Start is rejected while a previous worker thread is still stopping. Wait for the
status to become stopped before starting again. The implemented stop/start guard
prevents overlapping capture workers.

## 6. Run the independent physical-camera benchmark

The benchmark uses the real Windows webcam, runs the application's AI manager,
and writes no database events or evidence:

```powershell
.\.venv\Scripts\python.exe scripts/test_live_camera.py --index 0 --width 640 --height 360 --fps 15 --duration 10 --sample-every 3 --no-window --output docs/live_camera_report.json --snapshot docs/live_camera_snapshot.jpg
```

Omit `--no-window` to view annotated frames; press Q or Escape to stop. Use
`--help` for open-attempt, index, output, and sampling options. Success requires
at least one decoded capture frame, at least one inference cycle, ready face and
person services, and no model/capture errors.

The checked-in report observed 121 frames in 10.328 seconds (11.72 measured FPS),
40 inference cycles, no read/model failures, and 66.12 to 268.40 MB peak process
memory on the test host. See [AI_TEST_REPORT.md](AI_TEST_REPORT.md) for exact
latencies. The gallery was empty and the scene produced no detections; this is
not an accuracy result.

## 7. Face enrollment and event review

Use the existing administrator dashboard to create/select an active user and
open face profile management. Upload clear, consented images. Each image must
contain exactly one sufficiently clear face. The service extracts a pretrained
SFace embedding and stores samples in MySQL; no training occurs.

Runtime rules are:

- Best cosine similarity must meet `FACE_MATCH_THRESHOLD` (0.363 in the verified
  configuration); otherwise the label is `UNKNOWN USER`.
- No unknown person is automatically named or enrolled.
- Unknown-face alerts show timestamp, evidence, event ID, camera source, and
  unverified review status.
- Duplicate unknown-face suppression uses `UNKNOWN_FACE_COOLDOWN_SECONDS`.
- Manual association uses an existing user and is an audited correction, not a
  change to the recognition gallery.
- Recognized-face events are informational and never grant door access.

Evidence endpoints require an active administrator session and should remain on
a trusted local network. Do not publish biometric images, embeddings, paths, or
sessions. Configure and verify retention and storage permissions before
production use.

## 8. Restricted-zone and sensor context

Set `SURVEILLANCE_ZONE=x,y,width,height` with normalized coordinates from 0 to 1.
The default full-frame zone is not a calibrated physical boundary. Entry uses the
person box center. Tune it to the real restricted area and test entry, exit,
boundary waiting, multiple people, empty scenes, lighting, and camera angle.

PIR motion and reed-switch state can be required by event rules. Sensor state
must be recent; stale state cannot satisfy a fresh-motion requirement. Normal
movement is not labeled criminal or suspicious. Physical sensor and lock tests
must be performed with the actual Arduino, PIR, reed switch, relay, R307, keypad,
and alarm before deployment.

## 9. Windows privacy, performance, and security

- Grant camera access to desktop apps in Windows Settings and verify no other
  app is using the device.
- Keep the app bound to `127.0.0.1` unless trusted-LAN access is deliberately
  configured with authentication and TLS.
- Reduce capture resolution or increase frame intervals if CPU use or frame age
  is high. AI runs asynchronously with newest-frame-wins behavior and bounded
  queues; it must not be reported as running on every frame.
- Review evidence retention, free disk space, database backups, user consent,
  notice signage, and administrator account security.
- Stop the camera when it is not needed. Do not treat a disconnected device,
  stale frame, unavailable mask/weapon model, or unverified AI alert as success.

See [AI_TROUBLESHOOTING.md](AI_TROUBLESHOOTING.md) for observed failure modes and
safe corrective actions.
