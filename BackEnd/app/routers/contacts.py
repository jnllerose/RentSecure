from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from .. import auth
from ..database import get_db
from ..models import Contact
from ..schemas import ContactCreate, ContactOut, ContactUpdate

router = APIRouter(
    prefix="/api/contacts",
    tags=["contacts"],
)

MAX_CONTACTS = 5  # same limit enforced by the mobile app


def _phone_key(phone: str) -> str:
    return "".join(c for c in phone if c.isdigit())


def _ensure_not_duplicate(
    db: Session,
    user_id: int,
    name: str,
    phone: str,
    exclude_id: int | None = None,
) -> None:
    normalized_name = name.strip().casefold()
    normalized_phone = _phone_key(phone)
    for row in db.query(Contact).filter(Contact.user_id == user_id).all():
        if (
            row.id != exclude_id
            and row.full_name.strip().casefold() == normalized_name
            and _phone_key(row.contact_number) == normalized_phone
        ):
            raise HTTPException(
                status_code=409,
                detail="A contact with this name and number already exists.",
            )


@router.get("", response_model=list[ContactOut])
def list_contacts(
    q: str | None = Query(default=None, max_length=100),
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    query = db.query(Contact).filter(Contact.user_id == user["user_id"])
    search = q.strip() if q else ""
    if search:
        term = f"%{search}%"
        query = query.filter(
            Contact.full_name.ilike(term) | Contact.contact_number.ilike(term)
        )
    rows = query.order_by(Contact.id.asc()).all()
    return [ContactOut(id=r.id, name=r.full_name, phone=r.contact_number) for r in rows]


@router.post("", response_model=ContactOut, status_code=status.HTTP_201_CREATED)
def create_contact(
    payload: ContactCreate,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    uid = user["user_id"]
    _ensure_not_duplicate(db, uid, payload.name, payload.phone)
    if db.query(Contact).filter(Contact.user_id == uid).count() >= MAX_CONTACTS:
        raise HTTPException(
            status_code=409,
            detail=f"You can save up to {MAX_CONTACTS} emergency contacts.",
        )
    contact = Contact(
        user_id=uid,
        full_name=payload.name,
        contact_number=payload.phone,
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return ContactOut(id=contact.id, name=contact.full_name, phone=contact.contact_number)


@router.get("/{contact_id}", response_model=ContactOut)
def get_contact(
    contact_id: int,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    contact = (
        db.query(Contact)
        .filter(Contact.id == contact_id, Contact.user_id == user["user_id"])
        .first()
    )
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    return ContactOut(id=contact.id, name=contact.full_name, phone=contact.contact_number)


@router.put("/{contact_id}", response_model=ContactOut)
def update_contact(
    contact_id: int,
    payload: ContactUpdate,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    uid = user["user_id"]
    contact = (
        db.query(Contact)
        .filter(Contact.id == contact_id, Contact.user_id == uid)
        .first()
    )
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    _ensure_not_duplicate(db, uid, payload.name, payload.phone, exclude_id=contact_id)
    contact.full_name = payload.name
    contact.contact_number = payload.phone
    contact.updated_at = datetime.now(timezone.utc).isoformat()
    db.commit()
    db.refresh(contact)
    return ContactOut(id=contact.id, name=contact.full_name, phone=contact.contact_number)


@router.delete("/{contact_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_contact(
    contact_id: int,
    user: dict = Depends(auth.get_current_user),
    db: Session = Depends(get_db),
):
    contact = (
        db.query(Contact)
        .filter(Contact.id == contact_id, Contact.user_id == user["user_id"])
        .first()
    )
    if contact is None:
        raise HTTPException(status_code=404, detail="Contact not found")
    db.delete(contact)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
