import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .canteen import router
from .database import initialize_database

initialize_database()
app = FastAPI(title="Midnight Canteen API", version="2.0.0")
frontend_origin = os.environ.get("CANTEEN_FRONTEND_ORIGIN")
if frontend_origin:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[frontend_origin.rstrip("/")],
        allow_methods=["GET", "POST", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
    )
app.include_router(router)
