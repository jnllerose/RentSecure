import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status

from .. import auth
from ..database import get_db
from ..schemas import ContactCreate, ContactOut, ContactUpdate

router = APIRouter(
    prefix="/api/contacts",
    tags=["contacts"],
    dependencies=[Depends(auth.get_current_user)],
)

MAX_CONTACTS = 5  # same limit enforced by the mobile app


@router.get("", response_model=list[ContactOut])
def list_contacts(
    q: str | None = Query(default=None, max_length=100),
    db: sqlite3.Connection = Depends(get_db),
):
    search = q.strip() if q else ""
    if search:
        term = f"%{search}%"
        rows = db.execute(
            """SELECT id, full_name AS name, contact_number AS phone
               FROM contacts
               WHERE full_name LIKE ? COLLATE NOCASE
                  OR contact_number LIKE ? COLLATE NOCASE
               ORDER BY id ASC""",
            (term, term),
        ).fetchall()
    else:
        rows = db.execute(
            """SELECT id, full_name AS name, contact_number AS phone
               FROM contacts ORDER BY id ASC"""
        ).fetchall()
    return [ContactOut(**dict(row)) for row in rows]


def _phone_key(phone: str) -> str:
    return "".join(character for character in phone if character.isdigit())


def _ensure_not_duplicate(
    db: sqlite3.Connection,
    name: str,
    phone: str,
    exclude_id: int | None = None,
) -> None:
    rows = db.execute(
        "SELECT id, full_name, contact_number FROM contacts"
    ).fetchall()
    normalized_name = name.casefold()
    normalized_phone = _phone_key(phone)
    if any(
        row["id"] != exclude_id
        and row["full_name"].strip().casefold() == normalized_name
        and _phone_key(row["contact_number"]) == normalized_phone
        for row in rows
    ):
        raise HTTPException(
            status_code=409,
            detail="A contact with this name and number already exists.",
        )


@router.post("", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
def create_contact(payload: ContactCreate, db: sqlite3.Connection = Depends(get_db)):
    db.execute("BEGIN IMMEDIATE")
    _ensure_not_duplicate(db, payload.name, payload.phone)
    count = db.execute(
        "SELECT COUNT(*) FROM contacts"
    ).fetchone()[0]
    if count >= MAX_CONTACTS:
        raise HTTPException(
            status_code=409,
            detail=f"You can save up to {MAX_CONTACTS} emergency contacts.",
        )
    cursor = db.execute(
        """INSERT INTO contacts (full_name, contact_number)
           VALUES (?, ?)""",
        (payload.name, payload.phone),
    )
    db.commit()
    return ContactOut(id=cursor.lastrowid, name=payload.name, phone=payload.phone)


@router.get("/{contact_id}", response_model=ContactOut)
def get_contact(contact_id: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(
        """SELECT id, full_name AS name, contact_number AS phone
           FROM contacts WHERE id = ?""",
        (contact_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    return ContactOut(**dict(row))


@router.put("/{contact_id}", response_model=ContactOut)
def update_contact(
    contact_id: int,
    payload: ContactUpdate,
    db: sqlite3.Connection = Depends(get_db),
):
    db.execute("BEGIN IMMEDIATE")
    existing = db.execute(
        "SELECT 1 FROM contacts WHERE id = ?", (contact_id,)
    ).fetchone()
    if existing is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    _ensure_not_duplicate(db, payload.name, payload.phone, exclude_id=contact_id)
    cursor = db.execute(
        """UPDATE contacts
           SET full_name = ?, contact_number = ?, updated_at = CURRENT_TIMESTAMP
           WHERE id = ?""",
        (payload.name, payload.phone, contact_id),
    )
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Contact not found")
    return ContactOut(id=contact_id, name=payload.name, phone=payload.phone)


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(contact_id: int, db: sqlite3.Connection = Depends(get_db)):
    cursor = db.execute(
        "DELETE FROM contacts WHERE id = ?",
        (contact_id,),
    )
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Contact not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
