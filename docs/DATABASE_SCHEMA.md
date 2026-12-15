# GUARDIAN-X Database Schema

## Engine and migration policy

- Engine: MySQL 8.0 or newer.
- Database: `guardian_x`.
- Character set/collation: `utf8mb4` / `utf8mb4_0900_ai_ci` for newly provisioned databases.
- ORM: SQLAlchemy 2.
- Migration tool: Alembic.
- Current migration head: `0004_event_associations`.
- Runtime account: dedicated least-privilege account from `DATABASE_URL`; do not use root.
- Migration account: `ALEMBIC_DATABASE_URL` or `MYSQL_ADMIN_URL`; this account needs DDL permissions.

`database/schema.sql` is a reference schema. Alembic migrations under `migrations/versions/` are authoritative for upgrades. Application startup checks both database connectivity and exact migration-head equality.

## Revision history

| Revision | Purpose |
|---|---|
| `0001_guardian_x_user_management` | Users, authentication logs, security events, alerts, access logs, system logs, system settings |
| `0002_alert_reviews` | Administrator event-review audit records |
| `0003_face_profiles` | Face profiles, sample metadata, and SFace embeddings |
| `0004_event_associations` | Previous/associated user fields and indexes for manual unknown-event association |

## Tables

### `users`

Stores application users and administrator accounts.

Important columns:

- `id`: unsigned bigint primary key.
- `full_name`, `username`, `employee_id`, `department`, `role`, `status`.
- `pin_hash`: bcrypt hash, never plaintext.
- `fingerprint_template_id`: nullable R307 slot number, unique when present.
- `fingerprint_enrolled`, `fingerprint_enrolled_at`.
- `face_reference`: legacy/reference metadata; it is not a fingerprint template or public biometric response.
- `created_at`: microsecond UTC timestamp.

Constraints require at least a username or employee ID, role in `admin/operator/user`, status in `pending/active/disabled`, fingerprint ID in `1..127`, and a consistent fingerprint enrollment state.

### `authentication_logs`

Records complete authentication attempts:

- `user_id` is nullable and uses `ON DELETE SET NULL`.
- `authentication_method` is constrained to `fingerprint`, `pin`, `fingerprint+pin`, or `admin`.
- `result` is constrained to `success`, `failure`, or `locked_out`.
- `failure_reason` must not contain a PIN or fingerprint image/template.

### `security_events`

Stores surveillance, hardware, and access events.

Important columns:

- `event_type`, `severity`, `description`.
- `user_id` for an authorized association, if any.
- `photo_path`, `video_path`, `camera_id`.
- `detection_class`, bounded `confidence`, and `metadata_json`.
- `verification_status`: `unverified`, `reviewed`, `confirmed`, or `dismissed`.
- `notified` and server-generated `timestamp`.

`confidence` is constrained to `0..1` or `NULL`. Weapon-model output remains an AI alert until an administrator reviews it. Unknown-person provenance is retained in event metadata and review records rather than being replaced by a guessed identity.

### `alerts`

Created for warning/critical security events. Tracks `status` as `open`, `acknowledged`, or `closed`, with indexes on event, status/time, and type/time.

### `alert_reviews`

Append-oriented administrator review audit:

- `event_id`, `reviewer_id`.
- `previous_user_id`, `associated_user_id`.
- `previous_status`, `new_status`, `note`, `created_at`.

The associated-user fields support manual review of unknown-person events without mutating the original detection provenance.

### `face_profiles`

One profile per user. Tracks the administrator creator and creation/update timestamps. The profile has a cascading relationship to face samples.

### `face_photos`

Stores administrator-enrolled face samples:

- image path, original filename, SHA-256, dimensions, face box;
- detection confidence and sharpness;
- a 512-byte BLOB containing 128 float32 SFace values.

Embeddings and photographs are sensitive biometric data. They are not returned by public user or event APIs. Database uniqueness on image SHA-256 prevents duplicate sample registration.

### `access_logs`

Stores door-access audit outcomes:

- `access_result`: `granted`, `denied`, `locked_out`, or `error`.
- separate `fingerprint_verified` and `pin_verified` flags.
- `door_status`: `open`, `closed`, or `unknown`.

### `system_logs`

Stores component/status/message/timestamp records. Messages must not contain plaintext PINs, session secrets, database URLs, or biometric payloads.

### `system_settings`

Stores key/value application settings, including persisted AI rules. The key is unique.

### Observed legacy table

The live database inspected on 2026-11-24 also contained `legacy_security_alerts`. It is not mapped by the current SQLAlchemy models or Alembic revisions. It was not deleted or modified during verification.

## Relationships and deletion behavior

- Deleting a user sets most audit foreign keys to `NULL` while preserving history.
- Deleting a security event cascades to its alerts and review records.
- Deleting a face profile cascades to its face-photo rows.
- Event evidence files are handled by application cleanup after the database transaction, not by a database cascade.

## Live verification on 2026-11-24

Verified without printing credentials:

- MySQL server version: `8.0.46`.
- Database: `guardian_x`.
- Alembic revision: `0004_event_associations`, matching the current script head.
- Tables listed above plus `alembic_version` and the observed legacy table.
- Fresh pre-schema backup: `_backups/guardian_x_pre_schema_alignment_2026-11-24.sql` (251,491 bytes).

## Known schema drift and migration blocker

The live schema contains legacy column types/defaults/check/index definitions that do not exactly match the ORM/reference schema. A schema-alignment migration was drafted but **not applied**. The first attempted change failed because Alembic had no administrative URL and fell back to the DML-only runtime account:

```text
(1142, "ALTER command denied to user 'guardianx_app'@'localhost' for table 'users'")
[SQL: ALTER TABLE users MODIFY `role` VARCHAR(20) NOT NULL DEFAULT 'user']
```

Neither `ALEMBIC_DATABASE_URL` nor `MYSQL_ADMIN_URL` was configured. The unapplied migration file was removed so startup would not expect an absent `0005` head. The backup and drift remain documented.

Before any future schema alignment:

1. Configure an administrative migration URL outside source control.
2. Take another fresh backup.
3. Review the generated SQL against the live data and constraints.
4. Apply and test the migration on a copy first.
5. Run the full regression suite and startup readiness check.

## Operational commands

Run from the project root with the virtual environment active:

```powershell
.\.venv\Scripts\python.exe scripts\init_database.py
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic heads
```

For a backup, use the installed MySQL `mysqldump` tool and supply credentials through a protected environment mechanism. Never put credentials in documentation, screenshots, frontend JavaScript, or command-line arguments retained by shell history.
