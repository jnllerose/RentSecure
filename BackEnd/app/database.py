import sqlite3
import hashlib
import secrets
from collections.abc import Iterator
from pathlib import Path

from . import config

DATABASE_SCHEMA = (
    Path(__file__).resolve().parents[2] / "database" / "schema.sql"
)
SERVICE_PHONE = "__rentsecure_api__"


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(config.database_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db() -> None:
    Path(config.database_path()).parent.mkdir(parents=True, exist_ok=True)
    conn = connect()
    try:
        conn.executescript(DATABASE_SCHEMA.read_text(encoding="utf-8"))
        service_user_id = _ensure_service_user(conn)
        conn.commit()
        _import_legacy_contacts(conn, service_user_id)
        columns = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(broadcasts_events)")
        }
        if "title" not in columns:
            conn.execute(
                "ALTER TABLE broadcasts_events "
                "ADD COLUMN title TEXT NOT NULL DEFAULT ''"
            )
        conn.commit()
    finally:
        conn.close()


def _import_legacy_contacts(
    db: sqlite3.Connection, service_user_id: int
) -> None:
    columns = {
        row["name"] for row in db.execute("PRAGMA table_info(emergency_contacts)")
    }
    if not columns:
        return

    migration = "emergency_contacts_to_contacts"
    applied = db.execute(
        "SELECT 1 FROM database_migrations WHERE migration_name = ?",
        (migration,),
    ).fetchone()
    if applied is not None:
        return

    name_column = next(
        (column for column in ("contact_name", "full_name", "name") if column in columns),
        None,
    )
    phone_column = next(
        (
            column
            for column in ("phone_number", "contact_number", "phone")
            if column in columns
        ),
        None,
    )
    if name_column is None or phone_column is None:
        raise RuntimeError(
            "Cannot import emergency_contacts: expected name and phone columns"
        )

    id_column = next(
        (column for column in ("contact_id", "id") if column in columns), None
    )
    id_expression = id_column if id_column is not None else "NULL"
    created_expression = (
        "created_at" if "created_at" in columns else "CURRENT_TIMESTAMP"
    )
    updated_expression = "updated_at" if "updated_at" in columns else "NULL"
    conditions = [
        f"{name_column} IS NOT NULL",
        f"trim({name_column}) != ''",
        f"{phone_column} IS NOT NULL",
        f"trim({phone_column}) != ''",
    ]
    parameters: tuple[int, ...] = ()
    if "user_id" in columns:
        conditions.append("user_id = ?")
        parameters = (service_user_id,)

    db.execute(
        f"""INSERT OR IGNORE INTO contacts
                (id, full_name, contact_number, created_at, updated_at)
            SELECT {id_expression}, {name_column}, {phone_column},
                   {created_expression}, {updated_expression}
            FROM emergency_contacts
            WHERE {" AND ".join(conditions)}""",
        parameters,
    )
    db.execute(
        "INSERT INTO database_migrations (migration_name) VALUES (?)",
        (migration,),
    )


def _ensure_service_user(db: sqlite3.Connection) -> int:
    service_user = db.execute(
        "SELECT user_id FROM users WHERE phone_no = ?", (SERVICE_PHONE,)
    ).fetchone()
    if service_user is not None:
        return service_user["user_id"]

    raw_password = secrets.token_urlsafe(32)
    salt = secrets.token_hex(8)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", raw_password.encode(), salt.encode(), 100_000
    ).hex()
    cursor = db.execute(
        "INSERT INTO users (full_name, phone_no, password) VALUES (?, ?, ?)",
        ("RentSecure API", SERVICE_PHONE, f"{salt}${password_hash}"),
    )
    return cursor.lastrowid


def get_service_user_id(db: sqlite3.Connection) -> int:
    row = db.execute(
        "SELECT user_id FROM users WHERE phone_no = ?", (SERVICE_PHONE,)
    ).fetchone()
    if row is None:
        raise RuntimeError("RentSecure API database user has not been initialized")
    return row["user_id"]


def get_db() -> Iterator[sqlite3.Connection]:
    """FastAPI dependency: one connection per request."""
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()
