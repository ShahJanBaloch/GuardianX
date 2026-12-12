# GUARDIAN-X — AI Smart Security & Access Control

 .\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000


A Windows-first FastAPI application integrating:

- Laptop webcam and/or USB camera
- OpenCV YuNet face detection + SFace face embeddings
- OpenCV HOG person detection; optional Intel retail SSD only after publisher verification
- Optional administrator-approved ONNX models for mask and weapon detection
- Local MySQL event and access database
- Arduino Mega 2560 over USB serial (R307 fingerprint, keypad, PIR, reed switch, relay, buzzer, RGB LED, LCD)
- WhatsApp Cloud API image notifications
- Tailwind-based dashboard with live stream, event list and Chart.js analytics

> Safety design: facial recognition, PIR motion and mask status are detection/alert signals only. Door access requires a backend-validated R307 fingerprint followed by PIN verification. The Mega remains fail-locked when the backend, camera or AI is unavailable.

## 1. Requirements

- Python 3.10–3.12 (64-bit recommended)
- MySQL 8.0.16 or newer, with permission to create the `guardian_x` database
- Arduino IDE 2.x
- Arduino Mega 2560 and installed libraries listed below
- Camera permission enabled in Windows
- Internet access for WhatsApp Cloud API
- Optional task-specific ONNX weights for mask and weapon classes; `.pt`/pickle weights are rejected

## 2. Install

Open PowerShell in this folder:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Use Python 3.10–3.12 for this project. Do not install the requirements with a
global Python 3.14 interpreter: the pinned NumPy version does not provide a
Python 3.14 Windows wheel, and building it from source requires a C compiler.

Edit `.env`. Generate a secret key, for example:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Put the generated value in `SECRET_KEY`.

## 3. Local MySQL database setup

Set `DATABASE_URL` in `.env` to your local MySQL connection. Use your own
installed MySQL username and password; this project does not provide database
credentials. URL-encode special characters in the password. Example format:

```text
mysql+pymysql://YOUR_USER:URL_ENCODED_PASSWORD@127.0.0.1:3306/guardian_x?charset=utf8mb4
```

Provision the least-privilege runtime account, then apply Alembic migrations. Do not put the administrative URL in frontend code and do not use root in `DATABASE_URL`:

```powershell
python scripts/create_mysql_app_user.py
python scripts/init_database.py
$env:GUARDIANX_SAMPLE_PIN = Read-Host "Temporary sample PIN"
python scripts/seed_sample_data.py
Remove-Item Env:GUARDIANX_SAMPLE_PIN
```

The schema is maintained by Alembic under `migrations/` and is also available
as a reference in `database/schema.sql`. Runtime credentials come from
`DATABASE_URL`; migration credentials come from `ALEMBIC_DATABASE_URL` or
`MYSQL_ADMIN_URL`. The runtime account receives DML permissions only.
Set the application timezone to `Asia/Karachi` (the `.env.example` default).
Database columns use server-generated UTC timestamps; API presentation converts
them to Pakistan Standard Time (`Asia/Karachi`).

Create an administrator PIN using the helper below. Do not use a real PIN in screenshots or source control:

```powershell
python scripts/create_admin.py --username admin
```

The script prompts for a 6+ digit PIN without echoing it and stores only a
bcrypt hash in MySQL. Do not pass a real PIN as a command-line argument because
shell history may retain it.

## 4. Download face models

```powershell
python scripts/download_face_models.py
```

This downloads the official OpenCV Zoo YuNet and SFace ONNX files into `models/`.
The application will still start if the face models are absent, but face AI will report unavailable.

## 5. Face enrollment

Put consented, clear photographs into one folder per enrolled person:

```text
data/registered_faces/Ayesha Khan/
data/registered_faces/Ayesha Khan/photo-01.jpg
data/registered_faces/Muhammad Ali/photo-01.jpg
```

Supported extensions: `.jpg`, `.jpeg`, `.png`, `.webp`.

Then run:

```powershell
python scripts/enroll_faces.py
```

It detects faces, generates SFace embeddings and writes `data/face_gallery.json`.
Use one face per photo, varied lighting/angles, no group photos, and enroll only
people with authorization/consent. The gallery is a reference set, not a newly
trained model. a face below `FACE_MATCH_THRESHOLD` returns `UNKNOWN USER`; the
system never guesses a stranger's name. Delete/rebuild the gallery if consent
is withdrawn.

## 6. Person, mask and weapon models

The active person backend is OpenCV's built-in HOG people detector. The Intel
`person-detection-retail-0013` entry is deliberately disabled: official 2022.3
and 2023.0 release checksums did not match the XML bytes served by Intel on
2026-11-24. `PERSON_BACKEND=auto` therefore uses HOG; do not replace a publisher
checksum with an observed hash to force the Intel model to load.

Mask and weapon services load only administrator-approved **ONNX** artifacts.
They do not load arbitrary `.pt`/pickle files. Registration copies the local
weight into `models/approved/`, records its exact byte size and SHA-256, and
writes a schema-v2 manifest. Registration is unapproved by default:

```powershell
python scripts/register_model.py --kind mask --weight C:\path\mask_detector.onnx --source-url https://publisher.example/model-card --dataset-url https://publisher.example/dataset --license "Model and dataset license notes" --labels mask no_mask --backend face-classifier --input-color RGB --input-size 224 --normalization "x / 127.5 - 1" --output-indices mask=0 no_mask=1
```

After reviewing the model card, dataset, labels and license, rerun the same
command with `--replace --approve`. For a detector, omit the classifier-only
options. Weapon labels must cover `WEAPON_CLASS_NAMES` and include a documented
firearm class; reduce that configured list if the approved model's documented
classes differ. Standard COCO YOLO weights must never be configured as a weapon
detector. Missing, unapproved, mismatched or unverified artifacts leave the
service `unavailable`; no detections are fabricated.

See [AI model report](docs/ai_model_report.md) for sources, classes, licenses,
CPU measurements, evaluation commands and limitations.

## 6.5 Laptop-camera surveillance

GUARDIAN-X uses an OpenCV worker independent of the access-control worker. On
Windows it prefers the DirectShow backend for the laptop webcam/USB camera. The live dashboard
uses administrator-protected MJPEG because it is the most reliable local
browser path for a single OpenCV capture source.

For a laptop camera, begin with these `.env` values:

```text
CAMERA_INDICES=0,1
CAMERA_WIDTH=1280
CAMERA_HEIGHT=720
CAMERA_FPS=20
AI_EVERY_N_FRAMES=3
EVENT_COOLDOWN_SECONDS=30
EVENT_VIDEO_SECONDS=10
EVENT_PREBUFFER_SECONDS=3
SURVEILLANCE_ZONE=0,0,1,1
```

`CAMERA_INDICES=0` is normally the built-in laptop camera. If the dashboard
reports `no_camera`, close Teams/Zoom/Camera, allow desktop-app camera access
in Windows Privacy settings, then try index `1` from the dashboard selector.
The **Start** and **Stop** controls call the protected camera APIs; the worker
releases the device after repeated read failures and periodically reconnects.

The OpenCV HOG person detector raises `person_zone_entry` only when a person
transitions into the configured normalized zone (`x,y,width,height` in
the 0–1 range). This writes one UUID-named photo, thumbnail and short MP4 clip
per cooldown window—not every frame. Evidence is stored privately under:

```text
storage/captures/YYYY-MM-DD/
storage/videos/YYYY-MM-DD/
storage/thumbnails/YYYY-MM-DD/
```

Evidence folders are not static/public routes. Administrators access a file
only through the protected event-evidence endpoints. Use
`POST /api/evidence/retention?days=30` to apply retention, or delete an
individual event through the protected event API. Place camera notice signage
at the restricted entrance and keep the surveillance zone limited to that area.

## 7. Arduino wiring and firmware

Open [arduino/guardian_x_mega/guardian_x_mega.ino](arduino/guardian_x_mega/guardian_x_mega.ino) in Arduino IDE. Install only:

- LiquidCrystal (Arduino AVR built-in)
- Keypad
- Adafruit Fingerprint Sensor Library

Select **Arduino Mega 2560** and the correct COM port, then upload. The detailed wiring, protocol and diagnostic checklist are in [arduino/guardian_x_mega/README.md](arduino/guardian_x_mega/README.md).

### Exact Mega pin map

| Device | Mega pin |
|---|---:|
| LCD RS / E / D4 / D5 / D6 / D7 | 37 / 38 / 39 / 40 / 41 / 42 |
| R307 TX / RX | RX1 19 / TX1 18 |
| Keypad rows / columns | 22, 23, 24, 25 / 26, 27, 28, 29 |
| Relay control (active-low) | 36 |
| PIR / reed switch | 30 / 31 |
| Buzzer | 32 |
| RGB red / green / blue | 33 / 34 / 35 |
| Status LED | 13 |

The USB protocol is newline-delimited JSON at 115200 baud; R307 uses `Serial1` at 57600 baud. The Python worker in `app/hardware/arduino_serial.py` verifies fingerprint IDs and bcrypt PINs, sends `AUTH_RESULT`, and never sends a standalone unlock grant. The firmware ignores `UNLOCK_DOOR` unless that authorization state was established.

Enrollment is administrator-controlled through `POST /api/users/{id}/enrollment/start`. FastAPI allocates an unused R307 slot, sends `ENROLL_START`, and links the returned numeric template ID after `ENROLL_SUCCESS`. Fingerprint templates remain inside the R307.

**Electrical cautions:** use a driver and flyback protection for the relay/lock, use the R307 module's rated supply and logic levels, and provide a mechanical emergency egress. Test with the lock load disconnected first.


// this is future plan, excluded now
## 8. WhatsApp Cloud API

Set:
- `WHATSAPP_ENABLED=true`
- `WHATSAPP_ACCESS_TOKEN`
- `WHATSAPP_PHONE_NUMBER_ID`
- `WHATSAPP_RECIPIENT` in international digits format, e.g. `923XXXXXXXXX`
- `WHATSAPP_GRAPH_API_VERSION`

The Meta app must have WhatsApp Business Platform configured, recipient opted in, required permissions and a valid sender. The implementation uploads the captured image to the WhatsApp media endpoint and then sends an image message. Business-initiated messages outside the customer-service window may require an approved template; this sample sends a normal image message and reports provider errors in logs. Configure an approved template for production alerts outside the 24-hour window. Never commit tokens to Git.

## 9. Run

Before starting, verify that `.env` contains a real `SECRET_KEY` and a
least-privilege `DATABASE_URL` for the `guardian_x` MySQL database. The checked-in
`.env.example` is intentionally incomplete; the application refuses the default
placeholder secret and refuses a root MySQL runtime account.

The Windows launchers are the preferred start/stop path:

```powershell
.\START_GUARDIAN_X.bat
.\STOP_GUARDIAN_X.bat
```

`START_GUARDIAN_X.bat` starts one Uvicorn process through `scripts/run_server.py`.
The runner generates a random local `DEVICE_API_TOKEN` when `.env` has a blank
value, without printing it. `STOP_GUARDIAN_X.bat` uses that same token to request
normal application shutdown. The backend window prints the configured dashboard
address, normally `http://127.0.0.1:8000`.

For diagnostics, run the same graceful runner directly:

```powershell
.\.venv\Scripts\python.exe scripts\run_server.py
```

The Uvicorn CLI remains available for diagnostics, but its process does not expose
the project runner's `app.state.server`, so the graceful shutdown endpoint returns
503 in that mode:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Run commands from the project root (`S:\GUARDIANX`). Do not run
`app\camera\manager.py` directly; it is an application component, not a server
entry point. Use one server process and one camera capture worker. Do not use
`--workers 2`.

For access from another device on the same trusted LAN, bind to `0.0.0.0`, enable Windows Firewall only for the private network, and add authentication/TLS/reverse-proxy protections before exposing it. Do not expose this development server directly to the public internet.

On startup the camera manager probes the configured camera indices and the
Arduino worker reconnects to `ARDUINO_PORT`. Missing cameras, AI weights or
Arduino hardware are reported as unavailable; they do not grant access. Use
`GET /api/health` for a dependency-free health check and `GET /api/status`
(after admin login) for camera, AI, serial and sensor status.

The serial manager supports `ARDUINO_PORT=auto` (Arduino/CH340/USB-serial
descriptions are preferred) or an explicit `COM<n>`/`/dev/tty*` value. Admins
can inspect and change the selection with `GET /api/hardware/ports`,
`POST /api/hardware/port` and reconnect with `POST /api/hardware/connect`.
Only one process-wide manager opens the configured port; disconnects are closed
and retried in the background.

## 10. Dashboard / API

- `GET /api/health`
- `GET /api/status`
- `GET /api/ai/models`
- `GET /api/ai/rules`
- `PUT /api/ai/rules`
- `POST /api/ai/analyze` (admin-only diagnostic inference; never persists evidence)
- `GET /api/alerts?status=open`
- `POST /api/alerts/{id}/acknowledge`
- `POST /api/alerts/{id}/close`
- `PUT /api/events/{id}/verification`
- `POST /api/ai/events/{id}/verify`
- `POST /api/ai/events/{id}/dismiss`
- `GET /api/events?limit=100`
- `GET /api/analytics`
- `GET /api/cameras`
- `POST /api/camera/select/{index}`
- `GET /api/camera/stream`
- `POST /api/access/unlock` (deprecated safe no-op; does not bypass two-factor authorization)
- `POST /api/hardware/alarm-reset` (admin session required; only clears a
  latched Arduino alarm when the door is closed)
- `GET /api/hardware/status` (admin session required)
- `GET /api/hardware/ports` (admin session required)
- `POST /api/hardware/port` with `{"port":"auto"}` or `{"port":"COM5"}`
- `POST /api/hardware/connect` (admin session required)
- `POST /api/auth/login`
- `POST /api/auth/logout`
- `GET /api/media/{filename}` (local event image)

User-management endpoints are also available under `/api/users`: create,
list, inspect, update, disable, start fingerprint enrollment and complete an
enrollment. PINs are bcrypt-hashed before persistence. Authentication logs,
access logs, security events, alerts and system logs use server-generated
MySQL timestamps.

Default UI requires login. Use the admin credentials created by `scripts/create_admin.py`.

Run the development-only serial simulator only against a loopback/test port;
it is not imported by production:

```powershell
.\.venv\Scripts\python.exe scripts/arduino_simulator.py --port COM99 --scenario heartbeat --i-understand-test-device
```

The simulator requires an explicit confirmation flag and must never target the
live door controller. Automated protocol, AI, evidence and API tests run with:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

Independent model smoke and annotation-based evaluation commands are documented
in [the AI model report](docs/ai_model_report.md). Full-system audit status,
startup/shutdown, protocol, wiring, and hardware limitations are indexed in
[docs/STARTUP_GUIDE.md](docs/STARTUP_GUIDE.md) and
[docs/INTEGRATION_TEST_REPORT.md](docs/INTEGRATION_TEST_REPORT.md).

## 11. Operational notes

- Completed prototype functionality: FastAPI startup/shutdown lifecycle,
  administrator session protection, MySQL schema/migrations and user CRUD,
  bcrypt PIN handling, R307 enrollment coordination, backend-gated Arduino
  unlock protocol, automatic/manual serial-port selection with reconnects,
  validated background serial framing, fail-locked hardware state machine,
  camera probing/live stream, event persistence and optional AI/WhatsApp
  integrations.
- This remains a prototype, not a certified life-safety product. The Arduino
  USB JSON link is trusted local transport and is not encrypted; isolate the
  USB host and protect the Windows account.
- Run on one process/worker because camera and serial services are process-local. Do not use `--workers 2`.
- Windows may require changing `CAMERA_INDICES`; laptop webcam is often 0, USB camera often 1, but this is not guaranteed.
- MySQL and the camera should be available at startup; missing camera/model hardware is reported in `/api/status`.
- Hardware, live MySQL operations and model-specific detections require the
  corresponding devices/weights and must be tested on the deployment machine.
  MySQL 8.0.46 and Alembic head `0004_event_associations` were verified on
  2026-11-24, but physical Arduino/R307/keypad/relay/sensor operation was not.
- Video is written only for configured security events under `storage/videos`; event records point to the relevant clip. Configure storage retention and disk monitoring before unattended use.
- Face embeddings and images are biometric data. Obtain informed consent, restrict admin access, set retention limits, encrypt backups, and honor deletion requests.

## 12. Unfinished / not verified in this workspace

- The realtime broadcast service exists but is not yet mounted as a public
  WebSocket route; the dashboard currently refreshes through HTTP polling.
- No COM port was enumerated in the 2026-11-24 re-verification; R307, relay,
  reed, PIR, keypad, LCD, RGB and alarm transitions therefore remain NOT TESTED
  and require the physical checklist in
  [the integration test report](docs/INTEGRATION_TEST_REPORT.md).
- The webcam was physically tested. The final bounded DirectShow run captured 40
  real 1280×720 frames in 8.297 seconds, ran 13 CPU inference cycles, and reported
  no capture/model errors. It returned six face detections and no person
  detections with an empty gallery. It did not establish identity accuracy or
  sustained person tracking.
- Mask/weapon ONNX weights are absent, so those detectors correctly report
  `unavailable` and never fabricate detections. The Intel person artifact also
  remains unavailable because publisher checksums disagree with served bytes.

## 13. Integration documentation

- [System architecture](docs/SYSTEM_ARCHITECTURE.md)
- [Database schema and migration blocker](docs/DATABASE_SCHEMA.md)
- [Arduino serial protocol](docs/ARDUINO_SERIAL_PROTOCOL.md)
- [Hardware wiring](docs/HARDWARE_WIRING.md)
- [Startup and graceful shutdown](docs/STARTUP_GUIDE.md)
- [Troubleshooting](docs/TROUBLESHOOTING.md)
- [Integration test report and physical checklist](docs/INTEGRATION_TEST_REPORT.md)
- [AI test report](docs/AI_TEST_REPORT.md)
- [AI model audit](docs/AI_MODEL_AUDIT.md)
