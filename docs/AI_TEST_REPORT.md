# AI test report

Status date: 2026-11-24. Scope: GUARDIAN-X on Windows, using only CPU inference.
This report records observed tests and their limits; it is not an accuracy,
identity, weapon, safety, or production-readiness certification.

## Final 2026-11-24 verification

The final integration pass updated the existing application and repeated the
automated, physical-camera, API, dashboard, and shutdown checks:

- Final suite: 174 passed, 6 warnings, 26 subtests passed in 21.36 seconds.
- `node --check app/static/js/dashboard.js` and Python `compileall` passed.
- Live MySQL 8.0.46 was reachable; Alembic current and expected revision both
  reported `0004_event_associations`.
- Serial-port enumeration returned no ports. Physical Arduino/R307/keypad,
  relay, solenoid, LCD, PIR, reed, RGB and buzzer operation remains NOT TESTED.
- The final DirectShow camera 0 run captured 40 real 1280×720 frames in 8.297
  seconds (4.82 measured FPS), ran 13 inference cycles, and reported no capture
  or model errors. It returned six face detections and no person detections with
  an empty gallery. Person mean/p95 was 204.97/262.50 ms; face mean/p95 was
  116.25/195.20 ms; combined mean/p95 was 259.05/388.76 ms.
- The server-managed API lifecycle returned a decoded 50,670-byte JPEG snapshot
  and a valid MJPEG frame, then stopped cleanly. No security events were created
  by that bounded run.
- The first shutdown attempt correctly returned 401 because the local device
  token was absent. The runner now generates a random token when blank without
  printing it. The actual stop script then completed normal application shutdown.
- Dashboard login, structure, and scripted DOM/API checks passed without
  JavaScript errors. Pointer/screenshot verification was unavailable because the
  browser viewport was hidden, so no visual sign-off is claimed.

Final artifacts are [live_camera_final_2026-11-24.json](live_camera_final_2026-11-24.json),
[live_camera_final_2026-11-24.jpg](live_camera_final_2026-11-24.jpg), and
[API_LIFECYCLE_VERIFICATION_2026-11-24.json](API_LIFECYCLE_VERIFICATION_2026-11-24.json).
Earlier zero-frame and bounded-retry artifacts remain linked below as historical
evidence. None of these measurements establishes identity or detection accuracy.
See [INTEGRATION_TEST_REPORT.md](INTEGRATION_TEST_REPORT.md) for the complete
system status and physical-hardware checklist.

Earlier zero-frame and bounded-retry artifacts are
[live_camera_verification_2026-11-24.json](live_camera_verification_2026-11-24.json),
[live_camera_verification_retry_2026-11-24.json](live_camera_verification_retry_2026-11-24.json),
[live_camera_verification_retry_2026-11-24.jpg](live_camera_verification_retry_2026-11-24.jpg),
[face_verification_2026-11-24.json](face_verification_2026-11-24.json), and
[person_verification_2026-11-24.json](person_verification_2026-11-24.json).
The successful earlier retry captured 24 frames in 5.406 seconds at 640×360 and
returned four `UNKNOWN USER` detections with an empty gallery. It did not identify
a person or write security events.

## Test environment and artifacts

- Project root: `S:\GUARDIANX`.
- Model inventory and verification decisions: [AI_MODEL_AUDIT.md](AI_MODEL_AUDIT.md).
- Controlled webcam measurements: [live_camera_report.json](live_camera_report.json).
- Captured benchmark frame: [live_camera_snapshot.jpg](live_camera_snapshot.jpg).
- Backups preceded schema work: `S:\GUARDIANX_source_backup_2026-11-24_pre_face_enrollment.zip` and `S:\GUARDIANX\_backups\guardian_x_pre_face_profiles_2026-11-24.sql`.

The 7,774 supplied model files were inspected before integration. No supplied
model was replaced or modified. YuNet and SFace passed artifact/hash, CPU load,
and forward-inference checks. OpenCV HOG is the active person fallback. The Intel
IR candidate, Keras mask candidate, MTCNN, TensorFlow weapon artifacts, Haar
cascade, and community mask ONNX are not approved for runtime use; the audit
records each reason. Mask and weapon remain unavailable until a complete,
license-compatible, verified ONNX artifact and manifest are approved.

## Automated tests

Run from the project root with the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Final result on 2026-11-24:

```text
174 passed, 6 warnings, 26 subtests passed in 21.36s
```

Coverage includes model artifact validation, face recognition fallback, face
profile/sample management, event rules and association, alert review, camera
lifecycle and frame freshness, bounded asynchronous inference, tracked person
evidence, evidence and cooldowns, sensor freshness, hardware protocol,
authentication failures and lockouts, administrator API protection, fingerprint
enrollment confirmation, local shutdown-token bootstrap, and graceful shutdown.
It does not measure recognition accuracy or prove that detections are correct.

Six warnings remain: three FastAPI `on_event` startup/shutdown deprecations, one
Starlette `anyio.abc.BlockingPortal` deprecation, and two SQLAlchemy mapper
warnings. They did not fail the suite.

An earlier full run found one stale JPEG snapshot fixture. It had populated an
image buffer without representing a running, fresh capture. The fixture was
corrected; the runtime continues to reject stale/offline snapshots. The initial
attempt with the system Python also failed because that interpreter does not
have pytest; all subsequent runs used `.venv\Scripts\python.exe`.

## Controlled physical-webcam benchmark

Command shape:

```powershell
.\.venv\Scripts\python.exe scripts/test_live_camera.py --index 0 --width 640 --height 360 --fps 15 --duration 10 --sample-every 3 --no-window --output docs/live_camera_report.json --snapshot docs/live_camera_snapshot.jpg
```

Observed results from the JSON report:

| Measure | Observed value |
|---|---:|
| Camera/backend | Camera 0 / DSHOW |
| Actual resolution | 640×360 |
| Captured frames / elapsed | 121 / 10.328 seconds |
| Measured capture FPS / read failures | 11.72 / 0 |
| Inference cycles | 40 |
| Person service executions | 40 |
| Face service executions | 20 |
| Mask/weapon scheduled calls | 10 each; no model loaded |
| Person mean / p95 latency | 27.94 / 29.20 ms |
| Face mean / p95 latency | 14.44 / 16.70 ms |
| Combined mean / p95 latency | 35.44 / 44.31 ms |
| Capture/model errors | 0 |
| Peak process memory, start to end | 66.12 to 268.40 MB |

The gallery was empty and the test scene had no returned detections. The
mask/weapon zero timings mean that no inference occurred, not that those models
are fast. These figures are specific to this machine, code, image size, sampling,
and short run. They are not accuracy or throughput guarantees.

## Server-managed camera and frontend verification

The final authenticated API run on port 8001 observed:

1. `POST /api/camera/start` returned 200 with `online: true`, camera index 0,
   DirectShow, 1280×720, reported 20 FPS, and no error.
2. `GET /api/camera/snapshot` returned HTTP 200, `image/jpeg`, 50,670 bytes,
   JPEG magic bytes, and a decoded 1280×720 image.
3. `GET /api/camera/stream` returned HTTP 200,
   `multipart/x-mixed-replace; boundary=frame`; the first chunk contained the
   boundary and a JPEG frame.
4. Face and person were ready; mask and weapon reported unavailable because no
   verified manifest was configured. A live person timing sample was 1259.7 ms.
   This is one status sample, not a controlled benchmark.
5. `POST /api/camera/stop` returned 200 with `online: false`, index `null`, and
   `connection: stopped`.
6. No security events were created by this bounded run.
7. The dashboard login and structural/scripted checks completed without
   JavaScript errors. Only Tailwind CDN production warnings appeared in the
   console. Pointer and screenshot actions were unavailable because the browser
   viewport was hidden, so visual layout was not signed off.

Earlier server-managed checks demonstrated repeated camera lifecycle recovery,
freshness rejection, protected evidence decoding, and a worker-overlap guard.
Those historical results remain valid for their recorded runs but are not used as
identity-accuracy evidence.

The first final shutdown request returned 401 because `DEVICE_API_TOKEN` was not
configured. `scripts/run_server.py` now generates and stores a random local token
when blank without printing it. After restart, the actual stop script returned
success, Uvicorn logged normal application shutdown, and port 8001 stopped
listening.

## Event and evidence verification

The server pipeline generated temporary unknown-face events during physical
camera testing. The latest inspected event was event 10, an
`identity_verification` with identity `UNKNOWN USER`, confidence 0, camera 0,
DirectShow source, an unverified review status, and captured photo, thumbnail,
and MP4 paths. This demonstrates persistence and evidence wiring only. It does
not establish who was present, whether a face was correctly detected, or model
accuracy.

The authenticated evidence endpoints for event 9 returned:

| Evidence | HTTP / type | Bytes / signature |
|---|---|---|
| Photo | 200 / image/jpeg | 167,178 / JPEG |
| Thumbnail | 200 / image/jpeg | 17,564 / JPEG |
| Video | 200 / video/mp4 | 3,432,665 / MP4 `ftyp` |

A later verification pass added 96 camera-generated events (IDs 11–106), not
covered by the eight-event inventory above. Their files are included in the
267-file cleanup inventory below. The additional events demonstrate repeated
real pipeline output only; their detection correctness was not established.

All 24 evidence files in the temporary session inventory were nonempty and
decoded with OpenCV: eight 1280×720 photos, eight 320×180 thumbnails, and eight
1280×720 MP4 videos. Every video opened, reported a frame count, and returned a
decodable first frame. Temporary records and files were removed after this
report was recorded; see the cleanup verification below.

## Face enrollment, matching, and review

Automated tests cover administrator-only profile CRUD, sample add/replace/remove,
upload validation, exactly-one-clear-face enrollment quality gates, transactional
gallery refresh, MySQL embedding storage, duplicate detection, active-user-only
gallery loading, and manual association of genuine unknown events with an
existing user. Protected image responses and public API restrictions are tested.

The face threshold is 0.363 cosine similarity with YuNet detection score 0.8.
A match below threshold remains `UNKNOWN USER`; the system does not guess names
or automatically enroll unknown faces. Informational recognized-face events
never authorize door access. Manual event association records the reviewer,
previous and target user, and preserves original model provenance; it does not
modify the face gallery.

No held-out identity dataset was available. Therefore no precision, recall,
false-accept, false-reject, equal-error-rate, or identity-accuracy figure is
claimed. Event 10's unknown result is not an accuracy measurement. Live
recognition of an enrolled person remains to be evaluated with a consented,
held-out set on the deployment host.

## Hardware and accuracy limitations

- Mask detection is not active. No supplied mask artifact met the complete
  provenance, label, format, dependency, license, load, and inference policy.
  The legacy Keras H5 candidate failed under Keras 3 and was not bypassed.
- Weapon detection is not active. No approved gun/knife model was available.
  Standard COCO YOLO weights were not treated as weapon detectors. Any future
  result must remain an unverified alert pending administrator review.
- HOG person detection is a fallback, not a high-accuracy DNN detector. No
  held-out person annotations were available, so zone precision/recall is not
  measured.
- PIR/reed-switch fusion and Arduino/R307/keypad/relay behavior require physical
  end-to-end tests. Unit tests do not prove wiring, egress, lock, or alarm safety.
- No model was trained from scratch or at backend startup. Fine-tuning is
  optional and requires a separate documented, license-compatible dataset and
  held-out evaluation.
- Windows CPU operation is the supported scope. Raspberry Pi is not introduced.
- Biometric consent, signage, storage encryption, retention policy, and access
  controls remain deployment responsibilities.

## Cleanup verification

The eight originally inventoried test events (IDs 2, 3, 4, 5, 7, 8, 9, and 10)
were deleted through the administrator API, and their owned evidence files were
removed. During the continued camera checks, 96 additional same-day camera
events (IDs 11–106: 74 unknown-face and 22 restricted-zone events) had been
generated. They were not individually reviewed by the user, so they and their
evidence were preserved rather than deleted indiscriminately. These records may
contain images of people present during testing and require administrator review
and normal retention handling.

The preserved inventory contains 96 photos (15,761,665 bytes), 96 thumbnails
(1,634,762 bytes), and 75 MP4 videos (301,434,668 bytes). All 267 files are
nonempty and decoded successfully with OpenCV, and no orphan media files were
found. They remain linked to their events.

Temporary users `ui.face.member` (ID 8), `ui.face.admin` (ID 7), and the final API
verification administrator `ui.verify.8001` (ID 11) were disabled. Their bcrypt
PIN hashes remain for audit/history but cannot be used while the accounts are
disabled; no plaintext PIN is stored in project documentation. An earlier cleanup
snapshot found zero face profiles and zero face photo/sample rows. The final
startup check instead found one pending face profile for user ID 10 with one
photo row. Because that user's status is `pending`, the profile is excluded from
the active recognition gallery. It was not deleted, opened, or modified; the
administrator must review its consent and retention status. The test
administrator session was logged out and its browser page was closed. The camera
was stopped before cleanup. The final verification server exited through the
authenticated graceful shutdown endpoint, and a socket check returned
`WSAEWOULDBLOCK` (10035) for verification port 8001. A separate port-8000 Uvicorn
process was later observed and left untouched because it was not started by this
verification. A final decode check found no invalid evidence files.
