"""Small SQLite account and invite-only trip sharing store for the project demo."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
import hashlib
import hmac
import json
from pathlib import Path
import re
import secrets
import sqlite3
import uuid

from app.core.config import settings

SESSION_DAYS = 14
PASSWORD_ITERATIONS = 310_000
USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.-]{3,24}$")
EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _connect(db_path: str | Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or settings.database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=20)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 20000")
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS app_users (
            user_id TEXT PRIMARY KEY,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT UNIQUE COLLATE NOCASE,
            password_salt TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS app_sessions (
            token_hash TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
            expires_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_app_sessions_expiry ON app_sessions(expires_at);
        CREATE TABLE IF NOT EXISTS shared_trips (
            trip_id TEXT PRIMARY KEY,
            owner_user_id TEXT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            plan_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_shared_trips_owner ON shared_trips(owner_user_id, updated_at);
        CREATE TABLE IF NOT EXISTS shared_trip_members (
            trip_id TEXT NOT NULL REFERENCES shared_trips(trip_id) ON DELETE CASCADE,
            user_id TEXT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
            role TEXT NOT NULL CHECK(role IN ('viewer', 'editor')),
            status TEXT NOT NULL CHECK(status IN ('pending', 'accepted')),
            granted_by TEXT NOT NULL REFERENCES app_users(user_id) ON DELETE CASCADE,
            created_at TEXT NOT NULL,
            PRIMARY KEY (trip_id, user_id)
        );
        """
    )
    # Existing accounts keep working and can add email when they create a new account.
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(app_users)")}
    if "email" not in columns:
        connection.execute("ALTER TABLE app_users ADD COLUMN email TEXT COLLATE NOCASE")
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_app_users_email ON app_users(email COLLATE NOCASE) WHERE email IS NOT NULL")
    return connection


@contextmanager
def _connection(db_path: str | Path | None = None):
    connection = _connect(db_path)
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS, dklen=32)


def create_user(username: str, email: str, password: str) -> dict:
    clean_username = username.strip()
    clean_email = email.strip().lower()
    if not USERNAME_PATTERN.fullmatch(clean_username):
        raise ValueError("Username must be 3–24 characters: letters, numbers, dot, underscore, or dash.")
    if len(clean_email) > 254 or not EMAIL_PATTERN.fullmatch(clean_email):
        raise ValueError("Enter a valid email address.")
    if len(password) < 12:
        raise ValueError("Password must be at least 12 characters.")
    if len(password) > 128:
        raise ValueError("Password must be no more than 128 characters.")
    salt = secrets.token_bytes(16)
    user = {
        "user_id": str(uuid.uuid4()),
        "username": clean_username,
        "email": clean_email,
        "password_salt": salt.hex(),
        "password_hash": _password_hash(password, salt).hex(),
        "created_at": _now().isoformat(),
    }
    with _connection() as connection:
        try:
            connection.execute(
                "INSERT INTO app_users (user_id, username, email, password_salt, password_hash, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (user["user_id"], user["username"], user["email"], user["password_salt"], user["password_hash"], user["created_at"]),
            )
        except sqlite3.IntegrityError as exc:
            raise ValueError("That username or email is already in use.") from exc
    return {"id": user["user_id"], "username": user["username"], "email": user["email"]}


def authenticate_user(identifier: str, password: str) -> dict | None:
    clean_identifier = identifier.strip()
    with _connection() as connection:
        row = connection.execute(
            "SELECT user_id, username, email, password_salt, password_hash FROM app_users WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE",
            (clean_identifier, clean_identifier),
        ).fetchone()
    if row is None:
        # Keep the missing-user path at a similar CPU cost to password verification.
        _password_hash(password, bytes(16))
        return None
    candidate = _password_hash(password, bytes.fromhex(row["password_salt"]))
    if not hmac.compare_digest(candidate.hex(), row["password_hash"]):
        return None
    return {"id": row["user_id"], "username": row["username"], "email": row["email"]}


def create_session(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    now = _now()
    with _connection() as connection:
        connection.execute("DELETE FROM app_sessions WHERE expires_at <= ?", (now.isoformat(),))
        connection.execute(
            "INSERT INTO app_sessions (token_hash, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (hashlib.sha256(token.encode()).hexdigest(), user_id, (now + timedelta(days=SESSION_DAYS)).isoformat(), now.isoformat()),
        )
    return token


def user_for_session(token: str) -> dict | None:
    token_hash = hashlib.sha256(token.encode()).hexdigest()
    with _connection() as connection:
        row = connection.execute(
            "SELECT users.user_id, users.username, users.email FROM app_sessions sessions JOIN app_users users USING(user_id) WHERE sessions.token_hash = ? AND sessions.expires_at > ?",
            (token_hash, _now().isoformat()),
        ).fetchone()
    return {"id": row["user_id"], "username": row["username"], "email": row["email"]} if row else None


def revoke_session(token: str) -> None:
    with _connection() as connection:
        connection.execute("DELETE FROM app_sessions WHERE token_hash = ?", (hashlib.sha256(token.encode()).hexdigest(),))


def _trip_from_row(row: sqlite3.Row, role: str, status: str = "accepted") -> dict:
    return {
        "id": row["trip_id"],
        "title": row["title"],
        "plan": json.loads(row["plan_json"]) if status == "accepted" else None,
        "role": role,
        "status": status,
        "updatedAt": row["updated_at"],
        "ownerUsername": row["owner_username"],
    }


def create_shared_trip(owner: dict, plan: dict) -> dict:
    trip = plan.get("trip") or {}
    if not trip.get("destination") or not isinstance(plan.get("itinerary"), list):
        raise ValueError("A generated trip plan is required to save a shared trip.")
    trip_id = str(uuid.uuid4())
    now = _now().isoformat()
    title = f"{trip.get('origin', 'Trip')} → {trip['destination']}"
    with _connection() as connection:
        connection.execute(
            "INSERT INTO shared_trips (trip_id, owner_user_id, title, plan_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
            (trip_id, owner["id"], title, json.dumps(plan, ensure_ascii=False, separators=(",", ":")), now, now),
        )
        row = connection.execute(
            "SELECT shared_trips.*, app_users.username AS owner_username FROM shared_trips JOIN app_users ON app_users.user_id = shared_trips.owner_user_id WHERE trip_id = ?",
            (trip_id,),
        ).fetchone()
    return _trip_from_row(row, "owner")


def list_shared_trips(user: dict) -> list[dict]:
    with _connection() as connection:
        rows = connection.execute(
            """SELECT trips.*, owner.username AS owner_username,
                      CASE WHEN trips.owner_user_id = ? THEN 'owner' ELSE members.role END AS member_role,
                      CASE WHEN trips.owner_user_id = ? THEN 'accepted' ELSE members.status END AS member_status
               FROM shared_trips trips
               JOIN app_users owner ON owner.user_id = trips.owner_user_id
               LEFT JOIN shared_trip_members members ON members.trip_id = trips.trip_id AND members.user_id = ?
               WHERE trips.owner_user_id = ? OR members.user_id = ?
               ORDER BY trips.updated_at DESC""",
            (user["id"], user["id"], user["id"], user["id"], user["id"]),
        ).fetchall()
    return [_trip_from_row(row, row["member_role"], row["member_status"]) for row in rows]


def get_shared_trip(user: dict, trip_id: str, *, require_edit: bool = False) -> dict | None:
    with _connection() as connection:
        row = connection.execute(
            """SELECT trips.*, owner.username AS owner_username,
                      CASE WHEN trips.owner_user_id = ? THEN 'owner' ELSE members.role END AS member_role,
                      CASE WHEN trips.owner_user_id = ? THEN 'accepted' ELSE members.status END AS member_status
               FROM shared_trips trips JOIN app_users owner ON owner.user_id = trips.owner_user_id
               LEFT JOIN shared_trip_members members ON members.trip_id = trips.trip_id AND members.user_id = ?
               WHERE trips.trip_id = ? AND (trips.owner_user_id = ? OR members.user_id = ?)""",
            (user["id"], user["id"], user["id"], trip_id, user["id"], user["id"]),
        ).fetchone()
    if row is None or row["member_status"] != "accepted":
        return None
    role = row["member_role"]
    if require_edit and role not in {"owner", "editor"}:
        return None
    return _trip_from_row(row, role, row["member_status"])


def update_shared_trip(user: dict, trip_id: str, plan: dict, expected_updated_at: str) -> dict | None:
    existing = get_shared_trip(user, trip_id, require_edit=True)
    if existing is None:
        return None
    trip = plan.get("trip") or {}
    if not trip.get("destination") or not isinstance(plan.get("itinerary"), list):
        raise ValueError("A complete trip plan is required.")
    title = f"{trip.get('origin', 'Trip')} → {trip['destination']}"
    with _connection() as connection:
        cursor = connection.execute(
            "UPDATE shared_trips SET title = ?, plan_json = ?, updated_at = ? WHERE trip_id = ? AND updated_at = ?",
            (title, json.dumps(plan, ensure_ascii=False, separators=(",", ":")), _now().isoformat(), trip_id, expected_updated_at),
        )
        if cursor.rowcount == 0:
            return {"error": "conflict"}
    return get_shared_trip(user, trip_id)


def invite_trip_member(owner: dict, trip_id: str, username: str, role: str) -> dict:
    if role not in {"viewer", "editor"}:
        raise ValueError("Role must be viewer or editor.")
    with _connection() as connection:
        trip = connection.execute("SELECT owner_user_id FROM shared_trips WHERE trip_id = ?", (trip_id,)).fetchone()
        if trip is None or trip["owner_user_id"] != owner["id"]:
            return {"error": "not_found"}
        target = connection.execute("SELECT user_id, username FROM app_users WHERE username = ? COLLATE NOCASE", (username.strip(),)).fetchone()
        if target is None:
            return {"error": "user_not_found"}
        if target["user_id"] == owner["id"]:
            raise ValueError("You already own this trip.")
        connection.execute(
            """INSERT INTO shared_trip_members (trip_id, user_id, role, status, granted_by, created_at)
               VALUES (?, ?, ?, 'pending', ?, ?)
               ON CONFLICT(trip_id, user_id) DO UPDATE SET role = excluded.role, status = 'pending', granted_by = excluded.granted_by, created_at = excluded.created_at""",
            (trip_id, target["user_id"], role, owner["id"], _now().isoformat()),
        )
        return {"username": target["username"], "role": role, "status": "pending"}


def list_trip_members(owner: dict, trip_id: str) -> list[dict] | None:
    with _connection() as connection:
        trip = connection.execute(
            "SELECT owner_user_id FROM shared_trips WHERE trip_id = ?", (trip_id,)
        ).fetchone()
        if trip is None or trip["owner_user_id"] != owner["id"]:
            return None
        rows = connection.execute(
            """SELECT users.username, members.role, members.status, members.created_at
               FROM shared_trip_members members JOIN app_users users USING(user_id)
               WHERE members.trip_id = ? ORDER BY users.username COLLATE NOCASE""",
            (trip_id,),
        ).fetchall()
    return [
        {"username": row["username"], "role": row["role"], "status": row["status"], "createdAt": row["created_at"]}
        for row in rows
    ]


def accept_trip_invite(user: dict, trip_id: str) -> bool:
    with _connection() as connection:
        cursor = connection.execute(
            "UPDATE shared_trip_members SET status = 'accepted' WHERE trip_id = ? AND user_id = ? AND status = 'pending'",
            (trip_id, user["id"]),
        )
    return cursor.rowcount > 0


def revoke_trip_member(owner: dict, trip_id: str, username: str) -> bool:
    with _connection() as connection:
        cursor = connection.execute(
            """DELETE FROM shared_trip_members WHERE trip_id = ? AND user_id = (
                   SELECT user_id FROM app_users WHERE username = ? COLLATE NOCASE
               ) AND EXISTS (SELECT 1 FROM shared_trips WHERE trip_id = ? AND owner_user_id = ?)""",
            (trip_id, username.strip(), trip_id, owner["id"]),
        )
    return cursor.rowcount > 0
