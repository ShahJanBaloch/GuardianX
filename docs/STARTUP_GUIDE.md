# GUARDIAN-X Startup Guide

## Supported environment

- Windows 10/11, 64-bit.
- Python 3.10–3.12, 64-bit.
- MySQL 8.0.16 or newer.
- Arduino IDE 2.x and a Mega 2560 for physical access hardware.
- A Windows-permitted webcam for surveillance.
- Existing model files under `models/`; do not replace them solely because a service reports unavailable.

Do not use a global Python 3.14 interpreter for the pinned requirements. The pinned NumPy package does not provide a Python 3.14 Windows wheel.

## One-time installation

From `S:\GUARDIANX` in PowerShell:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
```

If `.env` already exists, preserve it. Edit only the values required for the local installation. Never print or share the file.

## Required configuration

Set at least:

- `SECRET_KEY`: a long random value generated locally.
- `DATABASE_URL`: least-privilege MySQL runtime account for `guardian_x`.
- `ALEMBIC_DATABASE_URL` or `MYSQL_ADMIN_URL`: administrative account used only for migrations.
- `HOST=127.0.0.1` and `PORT=8000` for local use.
- `DEVICE_API_TOKEN`: a separate long random token for the Windows STOP launcher. The project server runner generates and stores one locally when this value is blank; it never prints the token.
- `ARDUINO_PORT`: `auto` or the verified COM port.
- Camera and evidence settings appropriate for the machine.

Generate secrets without saving them to shell history:

```powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

URL-encode special characters in database passwords. Do not use root in `DATABASE_URL`.

## Database initialization

Provision the runtime account, create/upgrade the database, and create an administrator:

```powershell
.\.venv\Scripts\python.exe scripts\create_mysql_app_user.py
.\.venv\Scripts\python.exe scripts\init_database.py
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe scripts\create_admin.py --username admin
```

`create_admin.py` prompts without echoing the PIN and stores only a bcrypt hash. Do not hardcode `admin123` or pass a real PIN as a command-line argument.

The live database verified on 2026-11-24 was at `0004_event_associations`, matching the current head. See [Database schema](DATABASE_SCHEMA.md) for the recorded legacy drift and DDL-permission blocker.

## Models and face gallery

Face models are the existing OpenCV Zoo YuNet and SFace ONNX files. `scripts/download_face_models.py` is available only if those approved files are missing. Model files stay separate from application source.

The application loads the existing face gallery at startup. It does not train during ordinary startup. To update consented face samples, use the administrator face-profile workflow or the existing `scripts/enroll_faces.py` helper. Below-threshold matches remain `UNKNOWN USER`; no stranger name is guessed.

Person detection uses OpenCV HOG when no verified Intel artifact is enabled. Mask and weapon services remain unavailable unless a local ONNX artifact is registered, documented, and approved through `scripts/register_model.py`.

## Start with the Windows launcher

Double-click `START_GUARDIAN_X.bat` or run it from the project root. The launcher:

1. verifies the project directory and virtual environment;
2. ensures a local `DEVICE_API_TOKEN` exists without printing it;
3. starts Uvicorn through the project's graceful server runner in a dedicated window;
4. leaves startup errors visible in that window. The backend window prints the configured dashboard address.

Open `http://127.0.0.1:8000` and sign in with the administrator account created earlier. The login field is a PIN; it is not the door-user PIN and must not be reused as a hardware test credential.

## Direct startup

For diagnostics, run from the project root:

```powershell
.\.venv\Scripts\python.exe scripts\run_server.py
```

The existing Uvicorn CLI remains available:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Use one server process and one camera capture worker. Do not start the same application twice.

## First-run checks

1. Request `http://127.0.0.1:8000/api/health`.
   - `ok=true` means the application/database/migration check passed.
   - `devices_ready=false` does not mean the application failed; camera and Arduino may be intentionally offline.
2. Sign in and open `/api/status` through the dashboard.
3. If a webcam is connected, use the dashboard camera selector and Start control, or call the administrator-protected camera API.
4. Confirm a fresh snapshot before claiming camera operation.
5. Select the Arduino COM port if auto-detection chose incorrectly.
6. Confirm `SYSTEM_READY`, heartbeat age, R307 readiness, and reed state before hardware tests.
7. Review model status. `unavailable` is truthful and must not be replaced with mock detections.

`CAMERA_AUTOSTART=false` is the safe default. Set it to `true` only after the physical camera has been tested and automatic capture is intended.

## Run bounded camera verification

With the server stopped so the camera is not occupied twice:

```powershell
.\.venv\Scripts\python.exe scripts\webcam_test.py --index 0 --width 640 --height 480 --fps 15
.\.venv\Scripts\python.exe scripts\test_live_camera.py --index 0 --duration 8 --no-window --output docs\live_camera_report.json
```

A test passes only if the camera opens and produces decoded frames. The AI script reports real model status, inference timing, errors, detections, and memory; it does not write security events.

## Stop with the Windows launcher

Double-click `STOP_GUARDIAN_X.bat`. It reads the same `DEVICE_API_TOKEN` from `.env` without printing it and calls the loopback shutdown endpoint. Uvicorn then runs normal application shutdown: camera stop, Arduino `LOCK_DOOR`, and serial close.

If the token is missing or the request fails, the launcher reports the problem. It does not kill unrelated Python processes. Start the application once through `START_GUARDIAN_X.bat` or `scripts/run_server.py` so the token is initialized, then stop that same server. Stop the server window manually only as a last resort.

## Startup failure handling

The application intentionally refuses startup when:

- `SECRET_KEY` is empty or still the example placeholder;
- the database cannot be reached;
- Alembic heads do not match;
- static assets required by the app are missing.

Fix the underlying configuration or migration state. Do not bypass the readiness check.

## Related documents

- [System architecture](SYSTEM_ARCHITECTURE.md)
- [Database schema](DATABASE_SCHEMA.md)
- [Arduino protocol](ARDUINO_SERIAL_PROTOCOL.md)
- [Hardware wiring](HARDWARE_WIRING.md)
- [Troubleshooting](TROUBLESHOOTING.md)
