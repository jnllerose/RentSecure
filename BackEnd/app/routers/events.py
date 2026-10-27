import sqlite3
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from ..database import get_db
from ..schemas import EventCreate, EventOut, EventType

router = APIRouter(prefix="/api/events", tags=["events"])


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def insert_event(db: sqlite3.Connection, payload: EventCreate) -> EventOut:
    cursor = db.execute(
        "INSERT INTO security_events (type, title, details, created_at) VALUES (?, ?, ?, ?)",
        (payload.type, payload.title, payload.details, utc_now()),
    )
    db.commit()
    row = db.execute(
        "SELECT * FROM security_events WHERE id = ?", (cursor.lastrowid,)
    ).fetchone()
    return EventOut(**dict(row))


@router.get("", response_model=list[EventOut])
def list_events(
    type: EventType | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
    db: sqlite3.Connection = Depends(get_db),
):
    if type:
        rows = db.execute(
            "SELECT * FROM security_events WHERE type = ? ORDER BY id DESC LIMIT ?",
            (type, limit),
        ).fetchall()
    else:
        rows = db.execute(
            "SELECT * FROM security_events ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [EventOut(**dict(row)) for row in rows]


@router.post("", response_model=EventOut, status_code=status.HTTP_201_CREATED)
def create_event(payload: EventCreate, db: sqlite3.Connection = Depends(get_db)):
    return insert_event(db, payload)


@router.get("/{event_id}", response_model=EventOut)
def get_event(event_id: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(
        "SELECT * FROM security_events WHERE id = ?", (event_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Event not found")
    return EventOut(**dict(row))


@router.delete("/{event_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_event(event_id: int, db: sqlite3.Connection = Depends(get_db)):
    cursor = db.execute("DELETE FROM security_events WHERE id = ?", (event_id,))
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Event not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def clear_events(db: sqlite3.Connection = Depends(get_db)):
    db.execute("DELETE FROM security_events")
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
