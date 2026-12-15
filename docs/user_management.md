# GUARDIAN-X user management

## Provision MySQL without using root at runtime

1. Set `MYSQL_ADMIN_URL` to a local MySQL administrative connection in `.env` or the process environment. Keep it out of frontend code.
2. Set `GUARDIANX_DB_USER` and `GUARDIANX_DB_PASSWORD` to the dedicated runtime account values.
3. Run:

```powershell
.\.venv\Scripts\python.exe scripts\create_mysql_app_user.py
```

The script creates `guardian_x` and grants the runtime account only `SELECT`, `INSERT`, `UPDATE`, and `DELETE`. It does not grant `DROP`, `ALTER`, or `CREATE` to the runtime account.

4. Set `DATABASE_URL` to the new account, for example:

```text
mysql+pymysql://guardian_x_app:URL_ENCODED_PASSWORD@127.0.0.1:3306/guardian_x?charset=utf8mb4
```

5. Set `ALEMBIC_DATABASE_URL` to the migration/admin URL and run:

```powershell
.\.venv\Scripts\python.exe scripts\init_database.py
```

The app refuses a root `DATABASE_URL`. Alembic uses the migration URL only for schema changes.

## Registration workflow

`POST /api/users` creates a user with `status=pending`, stores only a bcrypt PIN hash, and leaves fingerprint fields empty. It requires an administrator session.

Request:

```json
{
  "full_name": "Ayesha Khan",
  "employee_id": "EMP-1042",
  "username": "ayesha.khan",
  "department": "Operations",
  "role": "user",
  "pin": "638291"
}
```

Response (`201`):

```json
{
  "id": 12,
  "full_name": "Ayesha Khan",
  "employee_id": "EMP-1042",
  "username": "ayesha.khan",
  "department": "Operations",
  "role": "user",
  "fingerprint_template_id": null,
  "fingerprint_enrolled": false,
  "fingerprint_enrolled_at": null,
  "face_reference": null,
  "status": "pending",
  "created_at": "2026-11-23T21:45:00+05:00"
}
```

The PIN is never returned. Duplicate employee IDs or usernames return `409`.

Example Windows request after signing in as an administrator:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/users -Method Post -WebSession $session `
  -ContentType 'application/json' -Body '{"full_name":"Ayesha Khan","employee_id":"EMP-1042","department":"Operations","role":"user","pin":"638291"}'
```

The response is the same user shape above, with a server-assigned `id` and
`status: "pending"`.

## User CRUD

- `GET /api/users` — list users.
- `GET /api/users/{id}` — fetch one user.
- `PUT /api/users/{id}` — update identity, department, role, PIN, face reference, or disable/pending status. It rejects `status=active` until fingerprint enrollment is complete.
- `DELETE /api/users/{id}` — soft-delete by setting `status=disabled`, preserving audit history.

`GET` returns `200` with a user array or one user. `PUT` returns `200` with the
updated user. `DELETE` returns `200` with the disabled user. Missing users
return `404`; duplicate employee IDs/usernames return `409`; malformed PINs or
identifiers return `422`.

## Fingerprint enrollment handoff

1. `POST /api/users/{id}/enrollment/start` marks the account pending and tells the operator to start the R307 capture.
2. The R307 stores the template internally. MySQL receives only the assigned numeric ID.
3. `POST /api/users/{id}/enrollment/complete` with `{"template_id": 12}` links that ID, records the server timestamp, and changes the user to `active`.

Enrollment completion response (`200`):

```json
{
  "id": 12,
  "employee_id": "EMP-1042",
  "fingerprint_template_id": 12,
  "fingerprint_enrolled": true,
  "status": "active"
}
```

The endpoint rejects duplicate template IDs and never accepts template bytes or fingerprint images.

## Windows execution

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe scripts\create_mysql_app_user.py
.\.venv\Scripts\python.exe scripts\init_database.py
.\.venv\Scripts\python.exe scripts\create_admin.py --username admin
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Use one Uvicorn worker because the current camera and serial services are process-local.
