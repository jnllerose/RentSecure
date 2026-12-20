from contextlib import asynccontextmanager

from fastapi import FastAPI  # pyright: ignore[reportMissingImports]
from fastapi.middleware.cors import CORSMiddleware  # pyright: ignore[reportMissingImports]

from . import config
from .database import init_db
from .routers import auth, contacts, device, devices, events, settings


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="RentSecure API",
    description="Backend for the RentSecure rental-room security app and its Raspberry Pi device.",
    version="1.0.0",
    lifespan=lifespan,
)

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
app.include_router(device.router)


@app.get("/health", tags=["meta"])
def health():
    return {"status": "ok"}
