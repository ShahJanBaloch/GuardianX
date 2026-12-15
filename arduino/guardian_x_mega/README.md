# GUARDIAN-X Arduino Mega 2560 controller

`guardian_x_mega.ino` is the fail-locked peripheral controller for the GUARDIAN-X prototype. FastAPI/MySQL remains the source of truth for users, PIN hashes, authorization and audit history. The R307 stores fingerprint templates internally; the database receives only the numeric R307 template ID and enrollment metadata.

## Required libraries

- `LiquidCrystal` (bundled with the Arduino AVR core)
- `Keypad` (install from the Arduino Library Manager)
- `Adafruit Fingerprint Sensor Library` (install from the Arduino Library Manager)

No `EEPROM` or `ArduinoJson` dependency is required. The firmware contains no local user/PIN database and never stores a PIN in EEPROM.

## Exact wiring

| Device | Mega pin |
|---|---:|
| LCD RS / E / D4 / D5 / D6 / D7 | 37 / 38 / 39 / 40 / 41 / 42 |
| R307 TX / RX | RX1 19 / TX1 18 |
| R307 power and ground | Use the sensor board's rated supply and common GND |
| Keypad rows R1..R4 | 22 / 23 / 24 / 25 |
| Keypad columns C1..C4 | 26 / 27 / 28 / 29 |
| Relay control | 36 (active-low) |
| PIR output | 30 |
| Reed switch | 31 to GND; firmware uses `INPUT_PULLUP`, closed = LOW |
| Buzzer | 32 |
| RGB red / green / blue | 33 / 34 / 35 |
| Status LED | 13 |

Use a transistor/driver and flyback protection for a relay, buzzer or lock load. Do not power the lock from a Mega GPIO. Confirm the RGB module's common-anode/common-cathode type; the sketch defaults to common-cathode (`RGB_COMMON_ANODE = false`). Change that constant only if the physical module requires it.

## Build and upload

1. Install Arduino IDE 2.x, select **Arduino Mega or Mega 2560** and the correct processor/COM port.
2. Install the two external libraries above through **Library Manager**.
3. Open `arduino/guardian_x_mega/guardian_x_mega.ino`, compile, and upload.
4. Connect FastAPI to the same USB COM port at **115200 baud, 8-N-1**. The R307 is on `Serial1` at **57600 baud**; do not connect the R307 to the USB serial pins.
5. Do not run a Serial Monitor concurrently with FastAPI: `PIN_SUBMITTED` is sent over the same USB link and must be consumed by the backend, never logged.

The sketch sends a `SYSTEM_READY` frame at boot and then sends a `HEARTBEAT` every two seconds. The backend must answer with `{"type":"HEARTBEAT_ACK"}` at least once every six seconds. If that lease expires, the Mega locks the relay and refuses authentication/unlock operations.

## Newline-delimited JSON protocol

Each frame is one ASCII JSON object terminated by `\\n` (the controller deliberately rejects non-ASCII bytes). A complete frame is limited to 512 bytes including the newline, so the JSON payload is limited to 511 bytes. Malformed, overlong or control-character frames are dropped. Request and challenge IDs are limited to 47 printable ASCII characters to match the Mega's 48-byte buffers including the terminating NUL; backend-generated challenges are 43 characters. Strings sent by the sketch escape quotes, backslashes and control characters.

### Mega to FastAPI

```json
{"type":"SYSTEM_READY"}
{"type":"HARDWARE_STATUS","fingerprint_ready":true}
{"type":"HARDWARE_STATUS","door_closed":true}
{"type":"HEARTBEAT","uptime_ms":1234}
{"type":"FINGERPRINT_MATCH","fingerprint_id":2,"request_id":"MEGA-123456-1"}
{"type":"FINGERPRINT_FAILED","request_id":"MEGA-123457-2"}
{"type":"PIN_SUBMITTED","request_id":"MEGA-123456-1","challenge_id":"backend-generated-id","pin":"123456"}
{"type":"ENROLL_SUCCESS","fingerprint_id":2}
{"type":"ENROLL_FAILED"}
{"type":"ENROLL_REJECTED"}
{"type":"ENROLL_CANCEL_ACK"}
{"type":"HARDWARE_FAULT"}
{"type":"AUTH_FAILED","attempt":2,"request_id":"MEGA-123456-1"}
{"type":"MOTION_DETECTED"}
{"type":"DOOR_OPENED","authorized":false}
{"type":"DOOR_CLOSED"}
{"type":"DOOR_OPENED_AFTER_UNLOCK"}
{"type":"UNAUTHORIZED_ENTRY"}
{"type":"ALARM_ON"}
{"type":"ALARM_RESET_ACK"}
```

`PIN_SUBMITTED` is an operational request to FastAPI, not a diagnostic log. The backend verifies it against the stored bcrypt hash and must not persist or log the plaintext. The request ID and challenge ID bind the submission to one fingerprint transaction; replay, expiry and mismatched IDs are denied. Use TLS/physical USB isolation if the link leaves the trusted host.

### FastAPI to Mega

```json
{"type":"HEARTBEAT_ACK"}
{"type":"SYSTEM_STATUS","access_enabled":true}
{"type":"DISPLAY","line1":"GUARDIAN-X","line2":"Place finger"}
{"type":"ENROLL_START","fingerprint_id":2}
{"type":"ENROLL_CANCEL"}
{"type":"AUTH_CHALLENGE","request_id":"MEGA-123456-1","challenge_id":"backend-generated-id","expires_ms":30000}
{"type":"AUTH_RESULT","success":true,"request_id":"MEGA-123456-1","challenge_id":"backend-generated-id","name":"A. User"}
{"type":"AUTH_RESULT","success":false,"request_id":"MEGA-123456-1","challenge_id":"backend-generated-id","reason":"INVALID_PIN"}
{"type":"ACCESS_LOCKOUT","duration_ms":10000}
{"type":"THREAT_LOCKOUT","threat_id":"unique-threat-id","duration_ms":10000}
{"type":"UNLOCK_DOOR"}
{"type":"LOCK_DOOR"}
{"type":"ALARM_ON"}
{"type":"ALARM_RESET"}
```

`UNLOCK_DOOR` is intentionally insufficient by itself. The Mega accepts it only after a pending fingerprint/PIN transaction has received a request-bound, challenge-bound `AUTH_RESULT` with `success:true`, while the heartbeat lease and central access state permit access. `SYSTEM_STATUS access_enabled:false`, `LOCK_DOOR`, `ACCESS_LOCKOUT` and `THREAT_LOCKOUT` cancel pending authentication and keep the relay locked. `ALARM_OFF` is ignored while a door alarm is latched; an authenticated administrator workflow must send `ALARM_RESET`, and the reed must report a closed door.

## Operational safety/state behavior

- Startup and communication failure force the relay to the locked level (active-low pin 36 = HIGH).
- Standby is blue; authorized unlock is green; alarms and hardware faults are red.
- Fingerprint match starts a PIN transaction. PIN characters are displayed only as `*`.
- A backend rejection or timeout is a failed complete attempt. Two consecutive failures produce a ten-second local lockout, red indication and a temporary buzzer alarm; it does not latch the door-security alarm.
- Unlock lasts five seconds, then relocks. A door opening without an active authorized unlock immediately raises `UNAUTHORIZED_ENTRY`, sounds the buzzer and latches the alarm.
- Closing the reed never clears an alarm. Only authenticated backend `ALARM_RESET` while the door is closed can clear it.
- PIR motion produces `MOTION_DETECTED`; motion or a mask alone is not classified as a criminal event.

## Hardware diagnostic procedure

1. Power the Mega with the relay disconnected. Verify the relay output is locked before USB communication starts.
2. Check LCD boot text and that all 16 columns render. Verify blue `BACKEND OFFLINE` until heartbeat ACK arrives.
3. Connect the R307 to Serial1, confirm its rated voltage, and check that boot reports `fingerprint_ready:true`. A missing sensor must leave the door locked.
4. Send heartbeat ACK and verify blue `GUARDIAN-X READY`.
5. Start enrollment from FastAPI with an unused ID (1..127); scan the same finger twice. Confirm `ENROLL_SUCCESS` and that the R307 LED/slot shows the stored template.
6. Scan an unknown finger: expect `FINGERPRINT_FAILED`. Scan a known finger: expect the numeric `FINGERPRINT_MATCH`; enter a test PIN and verify that FastAPI returns `AUTH_RESULT`.
7. Send `AUTH_RESULT success:true`; verify green unlock, relay operation and automatic lock after five seconds. Send `UNLOCK_DOOR` without the preceding authorization and verify that it does nothing.
8. Return request-bound `AUTH_RESULT success:false` twice. Confirm the ten-second lockout, red RGB and temporary buzzer, followed by automatic alarm shutdown while access remains unavailable until the backend permits it. Separately open the door without authorization, confirm the latched alarm survives a door close, then test authenticated `ALARM_RESET` only after the door is closed.
9. In standby, open the reed without an unlock lease. Confirm `DOOR_OPENED`/`UNAUTHORIZED_ENTRY`, red RGB and buzzer. Close the door and verify the alarm remains latched.
10. Trigger PIR and verify one rising-edge `MOTION_DETECTED` frame. Disconnect USB/backend and verify the six-second lease expires and the relay remains locked.

For production, test the relay/lock's electrical fail-safe behavior separately with a multimeter and a supervised power supply. Never test an energized strike/lock with a person relying on the prototype as the sole safety mechanism.

