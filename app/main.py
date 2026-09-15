"""personal-tools-api — small FastAPI service hosting personal tools.

Currently one tool: the scio answer stripper (`/api/scio/*`). Add further tools
as new routers under `app/routers/` and include them below.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.routers import scio

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(
    title="personal-tools-api",
    description="Osobní nástroje vystavené jako API pro web na Netlify.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_origin_regex=settings.cors_origin_regex,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
    max_age=3600,
)

app.include_router(scio.router)


@app.get("/health", tags=["meta"], summary="Liveness probe")
def health():
    return {"status": "ok"}


@app.get("/", tags=["meta"], summary="Co tu běží")
def root():
    return {
        "service": "personal-tools-api",
        "docs": "/docs",
        "tools": ["/api/scio/analyze", "/api/scio/strip"],
    }
