# GUARDIAN-X integration test report

Status date: 2026-11-24. Project root: `S:\GUARDIANX`.
Scope: existing Windows application, MySQL, CPU camera inference, authenticated
APIs, dashboard structure, startup/shutdown scripts, and access-control logic.
This is a prototype verification record, not a life-safety, biometric-accuracy,
weapon-detection, or production-readiness certification.

## Result summary

| Area | Result | Evidence and limit |
|---|---|---|
| Automated regression | PASS | 174 passed, 6 warnings, 26 subtests passed in 21.36 s |
| Python/JavaScript syntax | PASS | `compileall` and `node --check app/static/js/dashboard.js` |
| MySQL connectivity | PASS | MySQL 8.0.46 reachable through the dedicated runtime account |
| Alembic state | PASS for current head | current and expected revision `0004_event_associations` |
| Legacy schema alignment | BLOCKED | runtime account lacks `ALTER`; administrative migration URL was not configured |
| Face/person model load | PASS | YuNet + SFace and OpenCV HOG loaded on CPU |
| Mask/weapon inference | NOT TESTED / unavailable | no approved ONNX manifest; no inference was claimed |
| Physical webcam capture | PASS | DirectShow camera 0 produced real 1280×720 frames |
| Server camera APIs | PASS | authenticated start, status, snapshot, MJPEG, and stop |
| Graceful shutdown | PASS after token fix | actual stop script returned success; application shutdown completed |
| Dashboard behavior | PARTIAL | login, structure, scripted DOM/API checks passed; visual pointer/screenshot check unavailable |
| Arduino firmware compile/upload | NOT TESTED | Arduino CLI was unavailable |
| Physical access hardware | NOT TESTED | no COM port / Mega / R307 / keypad / sensors / lock hardware available |
| Identity or detection accuracy | NOT MEASURED | no consented held-out identity or annotated detection dataset |

## Automated verification

Commands run from the project root with the project virtual environment:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m compileall -q app scripts tests migrations
node --check app/static/js/dashboard.js
```

Final observed result:

```text
174 passed, 6 warnings, 26 subtests passed in 21.36s
```

The six warnings are three FastAPI `on_event` deprecations, one Starlette
`anyio.abc.BlockingPortal` deprecation, and two SQLAlchemy mapper warnings. They
did not fail the suite.

Coverage includes model artifact validation, face fallback and profile/sample
management, event rules and association, alert review, camera lifecycle and
freshness, bounded asynchronous inference, tracked person-evidence sessions,
evidence retention/cooldowns, sensor freshness, serial framing, authentication
failures and lockouts, administrator API protection, enrollment confirmation,
and graceful shutdown state.

## Database and migration state

- Live MySQL 8.0.46 was reachable.
- Alembic current and expected revision were both `0004_event_associations`.
- A pre-change SQL backup exists at
  `S:\GUARDIANX\_backups\guardian_x_pre_schema_alignment_2026-11-24.sql`
  (251,491 bytes).
- A schema-alignment attempt was blocked by the runtime account:

  ```text
  (1142, "ALTER command denied to user 'guardianx_app'@'localhost' for table 'users'")
  [SQL: ALTER TABLE users MODIFY `role` VARCHAR(20) NOT NULL DEFAULT 'user']
  ```

- Neither `ALEMBIC_DATABASE_URL` nor `MYSQL_ADMIN_URL` was configured for that
  attempt. No unapplied migration was left in the repository. Startup continues
  to expect `0004_event_associations`.
- See [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) for the recorded drift and the
  exact administrative migration procedure.

## AI model and live-camera verification

### Approved runtime status

| Service | Observed status | Notes |
|---|---|---|
| Face | ready | OpenCV Zoo YuNet + SFace, CPU; empty gallery in this pass |
| Person | ready | OpenCV HOG fallback; Intel retail SSD remains unapproved |
| Mask | unavailable | no verified model manifest configured |
| Weapon | unavailable | no verified model manifest configured |

No model was trained at startup or during these tests. Mask/weapon zero timing in
scheduled-call counts means no inference occurred; it does not mean those models
are fast. Standard COCO weights were not treated as weapon detectors.

### Controlled physical-camera run

Artifacts:

- [live_camera_final_2026-11-24.json](live_camera_final_2026-11-24.json)
- [live_camera_final_2026-11-24.jpg](live_camera_final_2026-11-24.jpg)

Observed values:

| Measure | Observed value |
|---|---:|
| Camera / backend | Camera 0 / DirectShow |
| Actual resolution / reported FPS | 1280×720 / 20 |
| Captured frames / elapsed | 40 / 8.297 s |
| Measured capture FPS / read failures | 4.82 / 0 |
| Inference runs | 13 |
| Person / face executions | 13 / 6 |
| Mask / weapon scheduled calls | 3 each; no model loaded |
| Returned detections | 6 face detections; no person detections |
| Person mean / p95 | 204.97 / 262.50 ms |
| Face mean / p95 | 116.25 / 195.20 ms |
| Combined mean / p95 | 259.05 / 388.76 ms |
| Capture/model errors | 0 |
| Peak process memory, start to end | 66.22 → 396.79 MB |
| Overall result | `success: true` |

The gallery was empty. These are short-run host-specific measurements, not
sustained-throughput, identity-accuracy, precision, recall, or false-accept-rate
claims. See [AI_TEST_REPORT.md](AI_TEST_REPORT.md) and
[AI_MODEL_AUDIT.md](AI_MODEL_AUDIT.md).

## Server-managed API lifecycle

A temporary administrator was created for the verification session, authenticated,
and disabled afterward. Its PIN was generated in memory, was not printed, and is
not documented. The requested `admin` / `admin123` combination returned 401 in an
earlier check; the existing administrator credential was not reset.

Artifact:
[API_LIFECYCLE_VERIFICATION_2026-11-24.json](API_LIFECYCLE_VERIFICATION_2026-11-24.json).

Observed sequence on `127.0.0.1:8001`:

1. `GET /api/health` returned 200; database and migration checks passed.
2. `POST /api/auth/login` returned 200.
3. `POST /api/camera/start` returned 200 with camera 0 online, DirectShow,
   1280×720, and no error.
4. `GET /api/camera/snapshot` returned 200, `image/jpeg`, 50,670 bytes, JPEG magic
   bytes, and a decoded 1280×720 image.
5. `GET /api/camera/stream` returned 200,
   `multipart/x-mixed-replace; boundary=frame`; the first chunk contained the
   boundary and a JPEG frame.
6. Face and person reported ready. Mask and weapon reported unavailable because
   no verified manifest was configured. A live person timing sample was 1259.7 ms;
   it is not a controlled benchmark.
7. `POST /api/camera/stop` returned 200 with `online: false`, camera index `null`,
   and `connection: stopped`.
8. No security events were created by this bounded run.
9. The first shutdown request returned 401 because `DEVICE_API_TOKEN` was absent.
   `scripts/run_server.py` was updated to generate and persist a random local
   token when blank, without printing it.
10. After restart, `scripts/stop_guardian_x.py` called the shutdown endpoint
    successfully. Uvicorn logged normal application shutdown and exited 0.
11. Socket checks returned `WSAEWOULDBLOCK` (10035) for verification port 8001;
    it was no longer listening. A separate port-8000 Uvicorn process was later
    observed and left untouched because it was not started by this verification.

The `.bat` launchers were created and their underlying Python runner/stop script
were exercised. Double-click behavior in Windows Explorer was not separately
tested.

## Dashboard verification

The login page and authenticated dashboard loaded through the in-app browser.
Scripted DOM/API checks confirmed authentication and dashboard data requests.
The browser console contained Tailwind CDN production warnings but no JavaScript
errors.

Pointer clicks and screenshots were unavailable because the browser viewport was
reported as `0x0` and hidden. Therefore no visual screenshot sign-off is claimed.
The verification browser page was closed after testing.

## Access-control and security behavior verified in code/tests

- Fingerprint enrollment completion cannot activate a user from a client-supplied
  template ID. Activation occurs only after validated Mega `ENROLL_SUCCESS`.
- Fingerprint + PIN remains the access path; face recognition does not authorize
  the door.
- Two consecutive complete authentication failures produce the configured
  ten-second lockout, and lockout is persisted as `locked_out`, not `denied`.
- Threat state blocks or cancels access and cannot authorize it.
- An unknown face alone does not activate the buzzer or authentication lockout.
- No frontend endpoint directly unlocks the relay.
- PINs are bcrypt-hashed, are not logged, and are not displayed on the LCD.
- Public health now exposes only dependency booleans and app/device readiness;
  raw migration details and serial-error strings remain in administrator status.
- Evidence and biometric image routes require administrator authentication.

Residual production work: signed sessions are SameSite=Lax, but administrator
status is not revalidated against MySQL on every request and there is no explicit
CSRF token/Origin check. Add session revocation/revalidation and CSRF protection
before trusted-LAN or internet exposure. The USB serial link is trusted local
transport and is not encrypted.

## Physical hardware: NOT TESTED

No COM port was enumerated. The configured `COM5` was absent. Arduino CLI was not
installed, so firmware compilation/upload was not executed. The following require
the deployment hardware and must not be inferred from unit tests.

### Manual firmware and bench procedure

1. Open `arduino/guardian_x_mega/guardian_x_mega.ino` in Arduino IDE 2.x.
2. Install LiquidCrystal, Keypad, and Adafruit Fingerprint Sensor Library.
3. Select Arduino Mega 2560 and the verified COM port; run Verify, then Upload.
4. Disconnect the solenoid/load. Use a proper relay driver and flyback protection,
   the R307's rated supply/logic levels, and a mechanical emergency egress. Never
   connect a solenoid directly to an Arduino output.
5. Confirm `SYSTEM_READY`, heartbeat, `fingerprint_ready`, and `door_closed`
   messages. Do not change the documented pin map without checking real wiring.

### R307 enrollment

1. Create a pending user through the administrator API.
2. Start enrollment for that user and follow the firmware/LCD prompts to scan the
   same finger twice.
3. Confirm `ENROLL_SUCCESS`, the reserved numeric R307 slot, and user activation.
4. Confirm a client-side completion call without hardware success is rejected.

### Two-factor access and lockout

1. With the door load disconnected, present an enrolled fingerprint and enter the
   correct PIN. Confirm `AUTH_RESULT` success and the active-low relay changes for
   the configured unlock interval only after backend authorization.
2. Repeat with a wrong fingerprint and with a correct fingerprint plus wrong PIN.
   Confirm denial and audit records.
3. Cause two consecutive complete authentication failures. Confirm the ten-second
   lockout, `locked_out` audit result, LCD/RGB/buzzer state, and no relay grant.
4. Confirm a frontend request, face match, unknown face, or threat state cannot
   unlock the door. Confirm the LCD never displays PIN digits.

### Sensors, alarm, and recovery

1. Trigger PIR motion and confirm cooldown/state handling without repeated alarms.
2. Open the reed-monitored door without authorization and confirm the unauthorized
   door event and fail-locked behavior; close it and use the protected alarm reset.
3. Confirm a backend/camera/AI threat blocks or cancels pending access.
4. Unplug Arduino USB and confirm fail-locked operation; reconnect and confirm
   heartbeat/sensor recovery. Repeat for camera unplug/replug and database loss.
5. Confirm shutdown sends `LOCK_DOOR` and closes serial cleanly.

### Evidence and retention

1. Generate a genuine test event and verify photo, thumbnail, and MP4 through the
   protected evidence endpoints.
2. Confirm files are not publicly served and no biometric data appears in public
   API responses.
3. Run evidence retention against a test database and confirm row deletion occurs
   before owned files are removed, with no orphan media.

## Known anomalies and limits

- An earlier port-8001 verification process exited during repeated camera probing
  without a Python traceback or normal shutdown log. Its cause was not established.
  The subsequent controlled lifecycle and graceful shutdown completed normally.
- The final startup check found one pending face profile for user ID 10 with one
  photo row. It is excluded from the active gallery because the user is pending.
  It was not deleted, opened, or modified; administrator consent/retention review
  is required.
- One earlier physical-camera attempt opened DirectShow but decoded zero frames
  and correctly reported failure. Later bounded retries produced real frames.
- No held-out identity or annotated person/mask/weapon dataset was available.
- Biometric consent, signage, storage encryption, retention policy, physical egress,
  and deployment access controls remain operator responsibilities.
