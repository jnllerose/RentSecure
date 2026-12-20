from contextlib import asynccontextmanager

from fastapi import FastAPI  # pyright: ignore[reportMissingImports]
from fastapi.middleware.cors import CORSMiddleware  # pyright: ignore[reportMissingImports]
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

from . import config
from .database import init_db
from .limiter import limiter
from .routers import auth, contacts, device, devices, events, face, settings, uploads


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


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
