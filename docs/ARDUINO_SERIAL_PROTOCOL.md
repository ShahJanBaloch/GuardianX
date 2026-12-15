# GUARDIAN-X Arduino Serial Protocol

## Transport and framing

- Controller: Arduino Mega 2560.
- Backend link: USB serial, `115200` baud, 8-N-1.
- R307 link: Mega `Serial1`, `57600` baud.
- Framing: one ASCII JSON object followed by `\n`.
- Complete frame limit: **512 bytes including newline**.
- JSON payload limit: **511 bytes**.
- Non-ASCII, malformed, empty, and overlong frames are dropped.
- Request/challenge IDs: 8–47 printable ASCII characters. The firmware has 48-byte buffers including the terminating NUL; backend-generated challenges are 43 characters.
- PIN shape accepted by the bridge: 4–8 ASCII digits.

The Python implementation is in `app/hardware/serial_protocol.py`. The firmware parser is in `arduino/guardian_x_mega/guardian_x_mega.ino`.

## Security properties

- The Mega owns no user/PIN database.
- The R307 owns fingerprint templates; MySQL stores only the numeric slot ID.
- `PIN_SUBMITTED` is an operational message. Never open a Serial Monitor while FastAPI is running, and never log or persist the plaintext PIN.
- Valid JSON alone is not trusted. FastAPI validates message type, fields, ranges, request/challenge binding, expiry, active user status, and central security state.
- A successful face match never authorizes access.
- A bare `UNLOCK_DOOR` never authorizes access.
- Threat state and authentication lockout always override an access grant.

## Mega to FastAPI

| Type | Required fields | Meaning |
|---|---|---|
| `SYSTEM_READY` | none | Firmware booted |
| `HARDWARE_STATUS` | exactly one of `fingerprint_ready`, `door_closed` as boolean | Individual hardware state update |
| `HEARTBEAT` | integer `uptime_ms` | Firmware lease heartbeat |
| `FINGERPRINT_MATCH` | integer `fingerprint_id` 1–127, valid `request_id` | R307 matched a slot |
| `FINGERPRINT_FAILED` | valid `request_id` | No authorized match |
| `PIN_SUBMITTED` | valid `request_id`, valid `challenge_id`, PIN string | PIN for the bound fingerprint transaction |
| `ENROLL_SUCCESS` | integer `fingerprint_id` 1–127 | Enrollment completed in the reserved slot |
| `ENROLL_FAILED` | none | Enrollment failed |
| `ENROLL_REJECTED` | none | Firmware rejected enrollment command |
| `ENROLL_CANCEL_ACK` | none | Enrollment cancellation acknowledged |
| `HARDWARE_FAULT` | none | Controller hardware fault |
| `MOTION_DETECTED` | none | PIR rising edge |
| `DOOR_OPENED` | boolean `authorized` | Reed reports open; flag identifies an active unlock lease |
| `DOOR_CLOSED` | none | Reed reports closed |
| `DOOR_OPENED_AFTER_UNLOCK` | none | Door remained/opened after unlock window |
| `UNAUTHORIZED_ENTRY` | none | Door opened without an authorized unlock |
| `AUTH_FAILED` | integer `attempt` 1–255, valid `request_id` | Firmware-level complete-attempt failure |
| `ALARM_ON` | none | Door-security alarm latched |
| `ALARM_RESET_ACK` | none | Latched alarm cleared while door was closed |

Examples:

```json
{"type":"SYSTEM_READY"}
{"type":"HARDWARE_STATUS","fingerprint_ready":true}
{"type":"HARDWARE_STATUS","door_closed":true}
{"type":"HEARTBEAT","uptime_ms":1234}
{"type":"FINGERPRINT_MATCH","fingerprint_id":2,"request_id":"MEGA-123456-1"}
{"type":"PIN_SUBMITTED","request_id":"MEGA-123456-1","challenge_id":"backend-generated-id","pin":"123456"}
{"type":"DOOR_OPENED","authorized":false}
{"type":"ALARM_RESET_ACK"}
```

The two `HARDWARE_STATUS` frames are intentionally separate. The backend accepts exactly one boolean status field per frame.

## FastAPI to Mega

| Type | Required fields | Meaning |
|---|---|---|
| `HEARTBEAT_ACK` | none | Renews backend lease |
| `SYSTEM_STATUS` | boolean `access_enabled` | Central access gate |
| `DISPLAY` | strings `line1`, `line2` | Non-sensitive LCD text |
| `ENROLL_START` | integer `fingerprint_id` 1–127 | Begin administrator-controlled enrollment |
| `ENROLL_CANCEL` | none | Cancel enrollment |
| `AUTH_CHALLENGE` | valid `request_id`, valid `challenge_id`, integer `expires_ms` 1000–120000 | Ask for the PIN |
| `AUTH_RESULT` success | boolean `success:true`, valid `request_id`, matching `challenge_id`, optional `name` | Grant bound two-factor access |
| `AUTH_RESULT` failure | boolean `success:false`, valid `request_id`, matching `challenge_id` when issued, optional `reason` | Deny bound transaction |
| `ACCESS_LOCKOUT` | integer `duration_ms` 1000–60000 | Temporary authentication-failure lockout |
| `THREAT_LOCKOUT` | UUID `threat_id`, integer `duration_ms` 1000–60000 | Threat transition lockout |
| `UNLOCK_DOOR` | none | Only effective after a current backend grant |
| `LOCK_DOOR` | none | Cancel authentication and lock relay |
| `ALARM_ON` | none | Firmware-local alarm path; not a backend event echo |
| `ALARM_RESET` | none | Clear latched door alarm only while reed is closed |
| `ALARM_OFF` | none | Ignored while an alarm is latched |

Examples:

```json
{"type":"HEARTBEAT_ACK"}
{"type":"SYSTEM_STATUS","access_enabled":true}
{"type":"AUTH_CHALLENGE","request_id":"MEGA-123456-1","challenge_id":"backend-generated-id","expires_ms":30000}
{"type":"AUTH_RESULT","success":true,"request_id":"MEGA-123456-1","challenge_id":"backend-generated-id","name":"A. User"}
{"type":"ACCESS_LOCKOUT","duration_ms":10000}
{"type":"THREAT_LOCKOUT","threat_id":"unique-threat-id","duration_ms":10000}
{"type":"LOCK_DOOR"}
{"type":"ALARM_RESET"}
```

## Authentication transaction

1. Firmware creates a unique request ID for the fingerprint attempt.
2. Backend verifies the R307 slot belongs to an active, enrolled user and reserves the request ID against replay.
3. Backend issues a random one-use challenge ID and sends `AUTH_CHALLENGE`.
4. Firmware accepts only a challenge matching its current request ID and a valid backend lease/access state.
5. Firmware displays PIN digits as `*`, then sends `PIN_SUBMITTED`.
6. Backend consumes the challenge once, validates request binding and expiry, verifies bcrypt, and writes the audit transaction.
7. Backend sends `AUTH_RESULT` with both IDs. Firmware grants only when state, challenge, request, lease, and central access gate all match.
8. Firmware unlocks for five seconds, then relocks. Database audit failure denies the grant.

Expired, replayed, duplicate, mismatched, unknown-fingerprint, inactive-user, malformed-PIN, database-error, threat, and lockout transactions fail closed.

## Lockout and alarm semantics

- Two consecutive failed complete authentication attempts start a ten-second temporary lockout and local buzzer alarm.
- Authentication lockout is not a latched door-security alarm.
- A threat transition sends one `THREAT_LOCKOUT`; repeated AI threat reports do not repeatedly restart the alarm.
- Unauthorized door opening latches the door-security alarm.
- Closing the door does not clear a latched alarm.
- `ALARM_RESET` is accepted only while the reed switch reports closed and is exposed only through the administrator-protected hardware route.
- Unknown face recognition alone must not activate the buzzer or threat lockout.

## Heartbeat and recovery

The Mega sends `HEARTBEAT` every two seconds. FastAPI responds with `HEARTBEAT_ACK`. If no acknowledgement arrives for six seconds, the Mega locks the relay and refuses authentication/unlock operations. Serial reconnection clears pending challenges and authentication state. The backend also closes the serial link on its configured heartbeat timeout.

## Verification status

Automated protocol tests cover framing limits, identifier capacity, required fields, hardware-status shape, authentication failures, challenge binding, replay/expiry, lockout state, threat gating, and alarm-reset acknowledgement. See [Integration test report](INTEGRATION_TEST_REPORT.md).

Physical Mega/R307/keypad/LCD/PIR/reed/relay/RGB/buzzer behavior is **NOT TESTED** unless explicitly recorded as completed in that report.
