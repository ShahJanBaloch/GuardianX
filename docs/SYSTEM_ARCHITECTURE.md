# GUARDIAN-X System Architecture

## Purpose and trust boundaries

GUARDIAN-X is a Windows-first FastAPI application with three local trust domains:

1. **Application and database:** administrator sessions, user records, bcrypt PIN verification, event review, evidence metadata, and the central security state.
2. **Physical access controller:** an Arduino Mega 2560, R307 fingerprint sensor, keypad, LCD, PIR, reed switch, relay driver, RGB LEDs, and buzzer. The Mega is a fail-locked peripheral, not an authorization database.
3. **Surveillance and AI:** one OpenCV capture worker, sampled CPU inference, person tracking, event evidence, and optional approved ONNX detectors.

Face recognition, PIR motion, mask output, and weapon-model output are alert signals. None authorizes door access. Access requires an active R307 match followed by backend verification of the matching user's PIN in one bound transaction.

## Component map

```text
Browser / administrator
  |
  | signed session cookie; protected HTTP and MJPEG
  v
FastAPI app.main
  |-- authentication and administrator dependencies
  |-- user, face-profile, event, evidence, camera, AI, hardware routers
  |-- SQLAlchemy sessions --------------------------> MySQL 8 / guardian_x
  |
  |-- CameraManager (one capture loop)
  |     |-- DirectShow/OpenCV frame source
  |     |-- AIManager (one bounded worker, newest frame wins)
  |     |     |-- YuNet + SFace
  |     |     |-- person detector/tracker
  |     |     |-- optional approved mask ONNX
  |     |     `-- optional approved weapon ONNX
  |     |-- event rules and person evidence sessions
  |     `-- retention and evidence cleanup
  |
  `-- ArduinoService (one serial worker)
        |-- newline-delimited JSON, 115200 baud USB serial
        |-- ChallengeStore and SecurityState
        `-- Arduino Mega 2560
              |-- R307 on Serial1, 57600 baud
              |-- keypad, LCD, PIR, reed switch
              `-- relay driver, RGB LEDs, buzzer
```

## Application lifecycle

`app/main.py` performs the following startup sequence:

1. Connect to MySQL and compare the live Alembic revision with the script heads.
2. Refuse startup if the database is unreachable or migrations are not current.
3. Load persisted AI rules and the MySQL-backed face gallery.
4. Apply evidence retention.
5. Start the camera only when `CAMERA_AUTOSTART=true`; the default is manual start.
6. Start the single Arduino serial worker.

Shutdown stops the camera and Arduino workers. The Arduino worker sends `LOCK_DOOR` before closing serial. The Mega also locks when its six-second backend heartbeat lease expires.

## Camera and AI pipeline

The camera worker is the only application capture loop. It maintains the latest decoded frame and a freshness timestamp used by camera status and snapshots. MJPEG and snapshot routes read that shared frame rather than opening another camera.

`AIManager` submits sampled frames to one daemon worker. If inference is still running, the newest submitted frame replaces the pending frame. At most two result batches are retained. This bounds memory and prevents a queue of stale frames from growing without limit.

Inference services are sampled independently by frame number:

- person detection and lightweight tracking;
- YuNet face detection plus SFace embeddings;
- optional mask classification/detection inside detected face regions;
- optional weapon detection using an administrator-approved, provenance-checked ONNX artifact.

Unavailable models remain explicitly unavailable. The coordinator records per-service timing and errors instead of fabricating detections.

## Person evidence sessions

Person detections are associated with short-lived tracking sessions. Evidence is written at configured intervals, with an absence timeout and per-session photo cap. Each session uses a UUID and stores capture, thumbnail, and short video metadata in `security_events.metadata_json`.

Evidence files remain under configured storage roots. They are not mounted as public static files. Protected event routes resolve and validate each path before returning it. Retention deletes database rows before removing their files and enforces both age and total-byte limits.

## Physical access flow

1. The Mega scans a fingerprint locally. Templates remain in the R307; MySQL stores only the numeric template ID.
2. The Mega sends `FINGERPRINT_MATCH` with a unique request ID.
3. FastAPI resolves the ID to an active user, reserves the request ID, and returns a one-use `AUTH_CHALLENGE`.
4. The Mega masks PIN entry with stars and sends `PIN_SUBMITTED` with the request ID, challenge ID, and PIN over the trusted USB link.
5. FastAPI consumes the challenge once, checks request binding and expiry, verifies the PIN against bcrypt, checks the central security state, and writes the audit transaction.
6. Only a successful, request-bound, challenge-bound `AUTH_RESULT` allows the Mega to energize the active-low unlock output for five seconds.

Replayed, expired, mismatched, unknown-fingerprint, database-error, threat, and lockout cases are denied. A bare `UNLOCK_DOOR` command is insufficient. Face recognition never replaces either authentication factor.

## Central security state

`SecurityState` serializes decisions with a re-entrant lock and combines:

- consecutive complete-authentication failures and their temporary lockout;
- active AI threat state and its quiet-period clearance.

Two consecutive failed complete attempts start the configured ten-second lockout. A threat transition creates a UUID, cancels pending authentication, sends `SYSTEM_STATUS access_enabled:false`, `LOCK_DOOR`, and one `THREAT_LOCKOUT`. Repeated threat reports refresh the last-seen time but do not repeatedly restart the firmware alarm. An unknown face by itself is not a threat transition.

## Failure behavior

| Failure | Required behavior |
|---|---|
| Database unavailable or migrations stale | Application startup fails; authentication cannot be granted |
| Arduino USB link lost | Serial worker reconnects; Mega heartbeat lease expires and relay locks |
| R307 unavailable | Firmware reports not ready and keeps access disabled |
| Camera unavailable | Surveillance status is offline; access control remains independent |
| AI model unavailable | That service reports unavailable; no synthetic detections are produced |
| Inference exception | Service error is recorded; other sampled services may continue |
| Threat active | Access is blocked and pending authentication is cancelled |
| Evidence path invalid | Protected evidence route refuses the path |

## Security and privacy controls

- Administrator routes use server-side signed sessions and role checks.
- PINs and passwords are stored as bcrypt hashes; plaintext PINs are not logged or persisted.
- Fingerprint images/templates are not stored in MySQL; only R307 slot metadata is stored.
- Face embeddings and sample photographs are administrator-managed and are not returned by public APIs.
- `.env`, tokens, database URLs, and biometric files must not be committed or exposed by the frontend.
- The default bind address is loopback. LAN exposure requires additional authentication, TLS, firewall, and deployment review.

## Related documents

- [Database schema](DATABASE_SCHEMA.md)
- [Arduino serial protocol](ARDUINO_SERIAL_PROTOCOL.md)
- [Hardware wiring](HARDWARE_WIRING.md)
- [Startup guide](STARTUP_GUIDE.md)
- [Integration test report](INTEGRATION_TEST_REPORT.md)
- [Troubleshooting](TROUBLESHOOTING.md)
