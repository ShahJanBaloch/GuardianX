# AI INTEGRATION TEST REPORT

- Date: 2026-11-25
- System: existing GUARDIAN-X installation at `S:\GUARDIANX`
- Runtime: Windows 10, Python 3.11.9 project virtual environment, OpenCV CPU, FastAPI, MySQL
- Verification server: `http://127.0.0.1:8017`
- Camera autostart: disabled for the controlled test
- Overall result: face recognition, real webcam capture, MJPEG streaming, authenticated APIs, dashboard state, clean camera shutdown, and camera Start/probe serialization passed. Mask and weapon detection remain unavailable for documented artifact/runtime/provenance reasons. Physical hardware remains NOT TESTED.

## Test method

Verification combined:

1. The complete automated pytest suite.
2. Python and dashboard JavaScript syntax checks.
3. Read-only model artifact/runtime inspection.
4. Authenticated API inference using actual installed models and actual image files.
5. Real DirectShow webcam capture through the running application.
6. Real browser navigation, sign-in, camera controls, DOM inspection, network inspection, and console inspection.

Unit tests use mocks only where isolation is necessary. No mocked inference or mock camera result is used below to claim real model or webcam success.

## Results summary

| Area | Status | Evidence |
|---|---|---|
| Complete pytest suite | PASS | 191 passed, 6 warnings, 28 subtests passed |
| Focused camera suite | PASS | 24 passed, 4 warnings, 12 subtests passed |
| Python compilation | PASS | `compileall -q app tests scripts` |
| Dashboard JavaScript syntax | PASS | `node --check app/static/js/dashboard.js` |
| MySQL connection/migrations | PASS | Health: connected, migrations current |
| Administrator authentication | PASS | HTTP 200 and signed session cookie |
| Stored-photo identity match | PASS | SHAH JAN A. REHMAN, cosine 0.994800 |
| Genuine non-enrolled image | PASS | UNKNOWN USER, cosine 0.025059 |
| Real webcam capture | PASS | DirectShow camera 0, 1280×720, zero read failures |
| Live recognized state | PASS | SHAH JAN A. REHMAN observed in real camera analysis |
| MJPEG stream | PASS | HTTP 200, boundary and JPEG frame found |
| Browser camera Start | PASS after fix | HTTP 200, online camera 0 |
| Browser live no-face state | PASS | `No face detected`, not a stale identity |
| Browser model badges | PASS | Face/person ready; mask/weapon warning/unavailable |
| Camera Stop | PASS | HTTP 200, offline, running false, live_face offline |
| Graceful server shutdown | PASS | Shutdown requested, server exited 0 |
| Mask inference | UNAVAILABLE | Legacy H5, missing TensorFlow, blocked alternate native dependency |
| Weapon inference | UNAVAILABLE | TensorFlow 1.x SSD contract, missing runtime/labels/license |
| Physical hardware | NOT TESTED | Devices unavailable |

## Complete regression suite

Command:

```bash
./.venv/Scripts/python.exe -m pytest -q
```

Final result after the camera concurrency fix:

```text
191 passed, 6 warnings, 28 subtests passed in 17.28s
```

The six warnings are existing dependency/deprecation/ORM warnings: deprecated Starlette portal alias, deprecated FastAPI startup/shutdown hooks, and SQLAlchemy's cascade-delete row-count warning. None is a test failure.

Focused command:

```bash
./.venv/Scripts/python.exe -m pytest -q tests/test_camera_manager.py
```

Result:

```text
24 passed, 4 warnings, 12 subtests passed in 9.54s
```

New camera regression cases cover fallback to another probed camera, shared capture locking, refusal to overlap a live previous worker, and aborting Start if Stop occurs before capture opening.

Syntax commands:

```bash
./.venv/Scripts/python.exe -m compileall -q app tests scripts
node --check app/static/js/dashboard.js
```

Both completed successfully.

## Runtime and API verification

### Startup and health

The application was started with the existing runner:

```bash
HOST=127.0.0.1 PORT=8017 CAMERA_AUTOSTART=false ./.venv/Scripts/python.exe scripts/run_server.py
```

Health reported:

```json
{
  "ok": true,
  "app": "GUARDIAN-X",
  "database": {
    "connected": true,
    "migrations_current": true
  },
  "camera": {
    "online": false
  },
  "arduino": {
    "connected": false
  },
  "devices_ready": false
}
```

A temporary administrator was used for authenticated verification and deleted afterward. No real administrator PIN was changed.

### Face gallery and still images

The enrolled account had one stored 128-dimensional embedding. Raw vectors were not included in output or reports.

| Input | HTTP | Identity | Similarity | Threshold | Detection confidence |
|---|---:|---|---:|---:|---:|
| Enrolled stored photograph | 200 | SHAH JAN A. REHMAN | 0.994800 | 0.363 | 0.925 |
| Non-enrolled real dataset image | 200 | UNKNOWN USER | 0.025059 | 0.363 | 0.927 |

The non-match returned `identity: null` and `user_id: null`; it was not assigned a guessed name or registered automatically.

### Real webcam

The initial real-camera API run produced:

- Camera index: 0.
- Backend: DSHOW.
- Resolution: 1280×720.
- Device-reported capture FPS: 20.0.
- Frame count at final observation: 37.
- Read failures: 0.
- Live state: `recognized`.
- Identity: `SHAH JAN A. REHMAN`.
- Last measured inference: person 331.5 ms, face 152.6 ms.

Three JPEG snapshots were captured from `/api/camera/snapshot`, decoded successfully as 720×1280×3 images, inspected visually, and re-analyzed through the authenticated production API. Each identified the enrolled person with cosine similarity 0.532304. Evidence files:

- [docs/live_verification_2026-11-25_snapshot_1.jpg](live_verification_2026-11-25_snapshot_1.jpg)
- [docs/live_verification_2026-11-25_snapshot_2.jpg](live_verification_2026-11-25_snapshot_2.jpg)
- [docs/live_verification_2026-11-25_snapshot_3.jpg](live_verification_2026-11-25_snapshot_3.jpg)

### MJPEG stream

Measured response:

```json
{
  "http_status": 200,
  "content_type": "multipart/x-mixed-replace; boundary=frame",
  "boundary_found": true,
  "jpeg_frame_found": true,
  "bytes_read": 4096
}
```

### Camera lifecycle

The direct API Start returned HTTP 200. Stop returned HTTP 200, after which status showed:

```json
{
  "online": false,
  "connection": "stopped",
  "live_face": {
    "state": "offline"
  }
}
```

The earlier live report recorded two temporary stale-frame observations before later recovery. These were preserved in the JSON evidence rather than omitted. During the final browser run, no read failures or stale state occurred across six sampled observations.

## Browser verification

The existing frontend was used without replacement.

### Successful checks

- Login page loaded and accepted the temporary administrator credentials.
- Surveillance navigation worked.
- Clicking Start returned HTTP 200.
- Dashboard displayed `Online · Cam 0 · 1280×720`.
- Camera stream request returned HTTP 200.
- Status calls showed camera 0 online and fresh AI analysis.
- Frame count increased from 753 to 879 across six observations over approximately eight seconds.
- Read failures stayed at zero.
- With no face present during the final browser run, six observations reported `live_face.state: no_face`.
- Overview identity displayed `Face: No face detected` instead of an old recognized name.
- Face and person badges were green/ready only when fresh.
- Mask and weapon badges were warning/unavailable.
- Stop returned HTTP 200; status then showed offline, running false, and `live_face.state: offline`.
- Network requests for `/api/status`, `/api/cameras`, `/api/camera/start`, `/api/camera/stream`, and `/api/ai/models` succeeded after the fix.
- Console contained only the existing Tailwind CDN production-use warning, not a JavaScript exception.

### Start/probe race and correction

The first browser attempt exposed a genuine defect: `/api/cameras` reported available camera 0, but Start returned HTTP 503 with `Camera 1 did not open`. Periodic dashboard probing could open the webcam concurrently with Start selection.

The correction in [app/camera/manager.py](../app/camera/manager.py) serializes probing, selection, and cleanup with one shared reentrant capture lock. Start tries all successfully probed cameras and checks that it has not been stopped before opening capture. The repeated browser Start succeeded with camera 0 and did not reproduce the 503.

A browser screenshot was not captured because the in-app browser reported `NATIVE_BROWSER_VIEWPORT_UNAVAILABLE`. DOM snapshots, evaluated page content, network responses, and console messages were available and are the basis of the browser findings; visual screenshot verification is therefore not claimed.

## Mask and weapon integration

The blank-frame production diagnostic reported:

```json
{
  "services_run": ["face", "person"],
  "services_skipped": ["mask", "weapon"],
  "inference_ms": {
    "person": 0.0,
    "face": 12.0
  },
  "errors": []
}
```

Both unavailable services remained:

```text
unavailable: verified model manifest not configured
```

They were not timed as if inference ran, not shown green, and not assigned invented classes or scores.

The mask H5 model could not load because TensorFlow is absent; the Keras Torch-backend attempt was blocked by Windows Application Control. The weapon model is a TensorFlow 1.14 SSD MobileNet graph with an incompatible current loader/output contract, missing label map, no complete SavedModel variables, and no located license. See [MASK_WEAPON_MODEL_DEBUG_REPORT.md](MASK_WEAPON_MODEL_DEBUG_REPORT.md) and [mask_weapon_runtime_audit_2026-11-25.json](mask_weapon_runtime_audit_2026-11-25.json).

## Data, cleanup, and shutdown

- User 10 remains active with name `SHAH JAN A. REHMAN`, one face sample, and unchanged role/fingerprint/PIN fields.
- Fingerprint enrollment remains false; access remains fail-closed.
- Temporary administrator ID 12, username `verify_ai_5d90f4a2`, was disabled and then deleted.
- The disposable verification PIN is not included in reports.
- `_backups/verify_ai_live_temp.py` was removed after final verification.
- Real events and evidence generated by webcam tests were retained.
- The server was stopped through the token-protected local shutdown script, without printing the token.
- The background server exited with code 0.

The first JSON verification report ends with a temporary script `KeyError: 'live_face'` from its summary printer. The report had already been saved, and all server/API/webcam/stream/stop operations completed before that printer failure. The incorrect summary expression was not treated as a production defect or as test evidence.

## Safety checks

- Face recognition is not an access decision.
- Unknown identity does not automatically register a person.
- Unknown face alone does not authorize access or serve as a buzzer/lockout trigger.
- Threat state never authorizes access.
- Weapon predictions, if a compatible model is later approved, remain unverified administrator-review alerts.
- No raw biometric embedding was printed.
- No `.env` secret or PIN was recorded.
- No replacement model was downloaded.
- No existing model was deleted or modified.
- No hardware operation was simulated.

## NOT TESTED / external limitations

- Live `UNKNOWN USER` with a non-enrolled person physically in front of the webcam: NOT TESTED. The real non-enrolled still-image API test passed.
- Multiple enrolled people and multi-person live recognition: NOT TESTED.
- Statistical recognition accuracy across pose, lighting, camera, age, and demographic conditions: NOT TESTED; one enrollment sample is insufficient for calibration.
- Real mask inference and held-out mask accuracy: NOT TESTED; no compatible approved runtime/artifact.
- Real weapon inference and held-out weapon accuracy: NOT TESTED; no compatible approved runtime/artifact.
- Converted ONNX mask/weapon deployment: NOT TESTED; conversion and validation were not approved or performed.
- Browser screenshot verification: unavailable due to missing native viewport.
- Arduino Mega 2560 serial protocol with physical firmware: NOT TESTED.
- R307 enrollment/matching with a physical sensor: NOT TESTED.
- Keypad and LCD behavior, including hidden PIN entry: NOT TESTED.
- PIR and reed-switch triggering: NOT TESTED.
- Relay/solenoid operation and electrical wiring: NOT TESTED.
- RGB and buzzer operation: NOT TESTED.
- Two failed complete fingerprint-plus-PIN attempts producing a real ten-second hardware lockout: NOT TESTED physically; covered by automated software tests.
- Windows startup-at-login and shutdown launchers on a fresh reboot: NOT TESTED; graceful programmatic shutdown was tested.

## Checkpoints and supporting evidence

- Source checkpoint: [_backups/guardian_x_source_pre_ai_debug_2026-11-24.zip](../_backups/guardian_x_source_pre_ai_debug_2026-11-24.zip)
- Database checkpoint: [_backups/guardian_x_pre_ai_debug_2026-11-24.sql](../_backups/guardian_x_pre_ai_debug_2026-11-24.sql)
- Live API evidence: [ai_live_api_verification_2026-11-25.json](ai_live_api_verification_2026-11-25.json)
- Model/runtime audit: [mask_weapon_runtime_audit_2026-11-25.json](mask_weapon_runtime_audit_2026-11-25.json)
- Face findings: [FACE_RECOGNITION_DEBUG_REPORT.md](FACE_RECOGNITION_DEBUG_REPORT.md)
- Mask/weapon findings: [MASK_WEAPON_MODEL_DEBUG_REPORT.md](MASK_WEAPON_MODEL_DEBUG_REPORT.md)
