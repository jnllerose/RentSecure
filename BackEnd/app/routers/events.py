import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from .. import auth
from ..database import get_db, get_service_user_id
from ..schemas import EventCreate, EventOut, EventType

router = APIRouter(
    prefix="/api/events",
    tags=["events"],
    dependencies=[Depends(auth.get_current_user)],
)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def insert_event(db: sqlite3.Connection, payload: EventCreate) -> EventOut:
    cursor = db.execute(
        """INSERT INTO broadcasts_events
           (user_id, server_name, event_type, title, event_details, timestamp)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            get_service_user_id(db),
            "RentSecure API",
            payload.type,
            payload.title,
            payload.details,
            utc_now(),
        ),
    )
    db.commit()
    row = db.execute(
        """SELECT event_id AS id, event_type AS type,
                  COALESCE(NULLIF(title, ''), event_type) AS title,
                  COALESCE(event_details, '') AS details, timestamp AS created_at
           FROM broadcasts_events WHERE event_id = ?""",
        (cursor.lastrowid,),
    ).fetchone()
    return EventOut(**dict(row))


@router.get("", response_model=list[EventOut])
def list_events(
    type: EventType | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: sqlite3.Connection = Depends(get_db),
):
    user_id = get_service_user_id(db)
    if type:
        rows = db.execute(
            """SELECT event_id AS id, event_type AS type,
                      COALESCE(NULLIF(title, ''), event_type) AS title,
                      COALESCE(event_details, '') AS details,
                      timestamp AS created_at
               FROM broadcasts_events
               WHERE user_id = ? AND event_type = ?
               ORDER BY event_id DESC LIMIT ?""",
            (user_id, type, limit),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT event_id AS id, event_type AS type,
                      COALESCE(NULLIF(title, ''), event_type) AS title,
                      COALESCE(event_details, '') AS details,
                      timestamp AS created_at
               FROM broadcasts_events
               WHERE user_id = ?
               ORDER BY event_id DESC LIMIT ?""",
            (user_id, limit),
        ).fetchall()
    return [EventOut(**dict(row)) for row in rows]


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(payload: EventCreate, db: sqlite3.Connection = Depends(get_db)):
    return insert_event(db, payload)


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(
        """SELECT event_id AS id, event_type AS type,
                  COALESCE(NULLIF(title, ''), event_type) AS title,
                  COALESCE(event_details, '') AS details,
                  timestamp AS created_at
           FROM broadcasts_events
           WHERE event_id = ? AND user_id = ?""",
        (event_id, get_service_user_id(db)),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return EventOut(**dict(row))


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: int, db: sqlite3.Connection = Depends(get_db)):
    cursor = db.execute(
        "DELETE FROM broadcasts_events WHERE event_id = ? AND user_id = ?",
        (event_id, get_service_user_id(db)),
    )
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Event not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def clear_events(db: sqlite3.Connection = Depends(get_db)):
    db.execute(
        "DELETE FROM broadcasts_events WHERE user_id = ?",
        (get_service_user_id(db),),
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
