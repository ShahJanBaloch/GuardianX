# GUARDIAN-X Troubleshooting

Use observed status and logs. Do not hide failures with fabricated data, broad success responses, or replacement model downloads.

## Application will not start

### `SECRET_KEY must be configured`

Copy `.env.example` to `.env` if needed, generate a long random secret locally, and set `SECRET_KEY`. Do not use the placeholder or commit the real value.

### `Database is not ready`

1. Confirm MySQL is running and `guardian_x` exists.
2. Verify `DATABASE_URL` uses the dedicated runtime account, correct host/port/database, and a URL-encoded password.
3. Check the account can connect from the application host.
4. Request `/api/health` only if the process starts; startup intentionally fails before serving when the database is not ready.

### `migrations are not current`

Run:

```powershell
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic heads
```

If they differ, configure `ALEMBIC_DATABASE_URL` or `MYSQL_ADMIN_URL`, take a fresh backup, and run `scripts/init_database.py`. Do not use the DML-only runtime account for DDL and do not stamp an unapplied revision.

On 2026-11-24 the live revision `0004_event_associations` matched the code head. A schema-alignment attempt had failed with MySQL error 1142 because no migration credential was configured. The unapplied migration was removed; see [Database schema](DATABASE_SCHEMA.md).

### Port already in use

Check whether GUARDIAN-X is already running. Use `STOP_GUARDIAN_X.bat` or stop only the confirmed server process. Do not start a second camera or serial worker.

## Camera problems

### Camera reports `no_camera` or fails to open

1. Close Teams, Zoom, Camera, browser tabs, and other capture software.
2. Enable camera access for desktop apps in Windows Privacy settings.
3. Run `scripts/webcam_test.py` with `--index 0`, then `--index 1`.
4. Confirm the selected index is the physical camera, not a virtual device.
5. Check USB power and cable; try a different USB port for an external camera.
6. Confirm no second GUARDIAN-X process is capturing.

A reported camera resolution is not proof of capture. Require decoded frames and a fresh snapshot.

### High CPU use or stale video

- Keep one capture loop.
- Increase `AI_EVERY_N_FRAMES`, `FACE_EVERY_N_FRAMES`, `MASK_EVERY_N_FRAMES`, or `WEAPON_EVERY_N_FRAMES` only after measuring latency.
- Lower requested camera resolution/FPS if the physical camera supports it.
- Use the bounded `scripts/test_live_camera.py` report to measure real inference timing and memory.
- Do not run a second server or direct camera loop alongside the application.

### Camera disconnects/reconnects

Check `CAMERA_FRAME_TIMEOUT_SECONDS` and observed read errors. The worker releases the device after repeated failures and periodically reconnects. Do not claim online status until a fresh decoded frame exists.

## AI/model problems

### Face service unavailable

- Confirm the configured YuNet and SFace files exist under `models/` and are readable.
- Compare status with `docs/AI_MODEL_AUDIT.md` before replacing anything.
- Do not train a replacement at application startup.
- If files are genuinely missing, use the existing approved download/setup script and verify checksums/provenance.

### Everyone is `UNKNOWN USER`

- Confirm consented samples are enrolled, clear, correctly cropped, and include varied lighting/angles.
- Confirm the intended gallery is loaded.
- Review `FACE_MATCH_THRESHOLD` using verified evaluation data, not guesses.
- Keep the `UNKNOWN USER` fallback. Never assign a stranger a likely name.

### Person detector unavailable or inaccurate

- Confirm `PERSON_BACKEND=auto` and inspect status.
- OpenCV HOG is the verified fallback. The Intel artifact remains disabled because publisher checksums did not match the served XML during the 2026-11-24 audit.
- Do not force an unverified artifact by replacing its checksum with an observed hash.
- Do not treat ordinary movement as criminal or suspicious behavior.

### Mask/weapon service unavailable

This is expected until an administrator-approved ONNX artifact exists.

1. Inspect the model card, dataset, license, exact labels, preprocessing, and output layout.
2. Register the local file with `scripts/register_model.py`.
3. Approve only after review.
4. Confirm status and run the independent model evaluation.

Do not assume a folder name defines a detector. Do not use standard COCO YOLO weights as a gun/knife detector. Do not load untrusted `.pt` or pickle files. Weapon output is an AI alert requiring administrator review, not proof of a weapon.

### Inference errors appear

Inspect the named service error and model status. `AIManager` records per-service errors and timings. Fix the specific model/input problem; do not replace errors with empty success responses or mock detections.

## Arduino and access problems

### No serial port detected

1. Confirm the Mega is connected and appears in Device Manager.
2. Close Arduino IDE Serial Monitor and any other serial client.
3. Use the protected hardware ports endpoint/dashboard to select the exact COM port.
4. Confirm `ARDUINO_PORT` is `auto` or the verified `COM<n>`.
5. Confirm the USB cable supports data, not only power.

### Arduino connects but R307 is unavailable

- Verify R307 power, common ground, and TX/RX crossover: R307 TX to Mega RX1/19, R307 RX to Mega TX1/18.
- Confirm `Serial1` uses 57600 baud and is not connected to the USB serial pins.
- Check `fingerprint_ready` status.
- Keep the door locked while the sensor is unavailable.

### Fingerprint matches but PIN never arrives

- Do not open a Serial Monitor.
- Confirm FastAPI issued `AUTH_CHALLENGE` and the request ID matches.
- Check challenge expiry and whether another authentication transaction replaced it.
- Confirm the keypad mapping and that the LCD displays only stars.
- Never log the PIN frame.

### Valid fingerprint + PIN does not unlock

Check in order:

1. Central threat/lockout state is clear.
2. Fingerprint belongs to an active, enrolled user.
3. Request/challenge IDs match and have not expired or been replayed.
4. PIN verifies against the stored bcrypt hash.
5. Audit database transaction succeeds.
6. `AUTH_RESULT success:true` was sent with both IDs.
7. Firmware backend lease and `access_enabled` are valid.
8. Relay driver/load is connected correctly and the actual relay polarity matches active-low.

Face recognition success is irrelevant to door authorization.

### Door stays locked during lockout/threat

This is intended. Two consecutive failed complete attempts start the configured ten-second lockout. A threat remains active until its quiet period expires. Check `/api/status` rather than repeatedly attempting access. Do not bypass the central gate.

### Alarm will not reset

- Close the door.
- Confirm the reed reports closed.
- Use the administrator-protected `POST /api/hardware/alarm-reset` workflow.
- Confirm `ALARM_RESET_ACK` updates backend sensor state.
- Authentication lockout alarms are temporary and do not require latched-alarm reset.

### Door opens without authorization

Treat this as a real security event. Confirm reed wiring and mechanical alignment, inspect the unauthorized-entry event, keep the area safe, and use the authenticated reset only after the door is closed. Do not silence or relabel the event to make the dashboard look normal.

## Dashboard/API problems

### Login fails

- Confirm the administrator is active and has role `admin`.
- Use the administrator PIN created by `scripts/create_admin.py`, not a door-user PIN.
- Clear stale cookies and retry.
- Do not expose or reset credentials through an unauthenticated endpoint.

### Status appears stale

- Refresh `/api/status` and `/api/health`.
- Compare camera freshness, Arduino heartbeat age, and actual devices.
- Restart only the relevant protected device action after checking physical connectivity.
- Do not treat `devices_ready=false` as application/database failure when `ok=true`.

### Evidence image/video unavailable

- Confirm the database row references a file under configured capture/video/thumbnail roots.
- Check retention settings and whether the file was removed.
- Do not serve `storage/` as a public static directory.
- Use the protected event-evidence route; invalid paths are rejected.

## Windows launchers

### START reports failure

- Run `scripts/run_server.py` directly to see the server output.
- Confirm `.venv` exists and dependencies are installed.
- Confirm `.env` is present and valid.
- Check port, database, migrations, and static directories.
- Do not edit the launcher to bypass failed readiness checks.

### STOP cannot authenticate or connect

- `scripts/run_server.py` generates a random `DEVICE_API_TOKEN` when `.env` has a
  blank value, without printing it. Confirm the running process was started after
  that initialization and that STOP reads the same `.env`; changing the token
  requires restarting the server.
- Confirm the server is listening on the configured loopback host/port.
- Confirm the process was started with `scripts/run_server.py` or has the graceful server state available.
- Stop the identified server window manually if necessary; do not kill unrelated Python processes.

## Collecting useful diagnostics

Record:

- timestamp and action being attempted;
- `/api/health` response with secrets/biometrics excluded;
- camera status and decoded-frame result;
- Arduino port, connection status, heartbeat age, and sanitized last error;
- AI model status and per-service error;
- Alembic current/head;
- relevant non-sensitive log lines.

Never include `.env` contents, PINs, tokens, face embeddings, fingerprint images/templates, or unredacted database URLs.
