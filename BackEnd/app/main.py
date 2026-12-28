import time
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI  # pyright: ignore[reportMissingImports]
from fastapi.middleware.cors import CORSMiddleware  # pyright: ignore[reportMissingImports]
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from sqlalchemy import text
from sqlalchemy.orm import Session

from . import auth as auth_mod
from . import config
from .database import get_db, init_db
from .limiter import limiter
from .models import BroadcastEvent, Device, User
from .routers import (
    auth,
    contacts,
    device,
    devices,
    events,
    face,
    notifications,
    settings,
    uploads,
)

START_TIME = time.time()


@asynccontextmanager
async def lifespan(_: FastAPI):
    config.validate_security()
    init_db()
    yield


app = FastAPI(
    title="RentSecure API",
    description="Backend for the RentSecure rental-room security app and its Raspberry Pi device.",
    version="1.0.0",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.cors_origins(),
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(devices.router)
app.include_router(events.router)
app.include_router(contacts.router)
app.include_router(settings.router)
app.include_router(uploads.router)
app.include_router(device.router)
app.include_router(face.router)
app.include_router(notifications.router)


@app.get("/health", tags=["meta"])
def health(db: Session = Depends(get_db)):
    database = "ok"
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        database = "unavailable"

    body = {
        "status": "ok" if database == "ok" else "degraded",
        "database": database,
        "version": app.version,
        "uptime_seconds": round(time.time() - START_TIME, 1),
    }
    if database != "ok":
        return JSONResponse(status_code=503, content=body)
    return body


@app.get("/metrics", tags=["meta"], dependencies=[Depends(auth_mod.get_current_user)])
def metrics(db: Session = Depends(get_db)):
    return {
        "users": db.query(User).count(),
        "devices": db.query(Device).count(),
        "events": db.query(BroadcastEvent).count(),
        "uptime_seconds": round(time.time() - START_TIME, 1),
    }
