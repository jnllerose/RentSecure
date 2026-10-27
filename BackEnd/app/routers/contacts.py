import sqlite3

from fastapi import APIRouter, Depends, HTTPException, Response, status

from ..database import get_db
from ..schemas import ContactCreate, ContactOut, ContactUpdate

router = APIRouter(prefix="/api/contacts", tags=["contacts"])

MAX_CONTACTS = 5  # same limit enforced by the mobile app


@router.get("", response_model=list[ContactOut])
def list_contacts(db: sqlite3.Connection = Depends(get_db)):
    rows = db.execute(
        "SELECT id, name, phone FROM emergency_contacts ORDER BY id ASC"
    ).fetchall()
    return [ContactOut(**dict(row)) for row in rows]


@router.post("", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
def create_contact(payload: ContactCreate, db: sqlite3.Connection = Depends(get_db)):
    count = db.execute("SELECT COUNT(*) FROM emergency_contacts").fetchone()[0]
    if count >= MAX_CONTACTS:
        raise HTTPException(
            status_code=409,
            detail=f"You can save up to {MAX_CONTACTS} emergency contacts.",
        )
    cursor = db.execute(
        "INSERT INTO emergency_contacts (name, phone) VALUES (?, ?)",
        (payload.name, payload.phone),
    )
    db.commit()
    return ContactOut(id=cursor.lastrowid, name=payload.name, phone=payload.phone)


@router.get("/{contact_id}", response_model=ContactOut)
def get_contact(contact_id: int, db: sqlite3.Connection = Depends(get_db)):
    row = db.execute(
        "SELECT id, name, phone FROM emergency_contacts WHERE id = ?", (contact_id,)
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
    cursor = db.execute(
        "UPDATE emergency_contacts SET name = ?, phone = ? WHERE id = ?",
        (payload.name, payload.phone, contact_id),
    )
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Contact not found")
    return ContactOut(id=contact_id, name=payload.name, phone=payload.phone)


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(contact_id: int, db: sqlite3.Connection = Depends(get_db)):
    cursor = db.execute("DELETE FROM emergency_contacts WHERE id = ?", (contact_id,))
    db.commit()
    if cursor.rowcount == 0:
        raise HTTPException(status_code=404, detail="Contact not found")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
