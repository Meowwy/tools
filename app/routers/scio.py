"""Endpoints wrapping the fix-scio stripper.

Two ways to get the result out, because the Astro frontend wants both the
report (which doubles as the answer key — it is not recoverable from the output
PDF) and the file itself:

    format=json  -> {"report": ..., "pdf_base64": ...}   one round trip
    format=pdf   -> the PDF as a download, report dropped
"""
from __future__ import annotations

import base64
import re
from typing import Literal

import fitz
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from app.config import settings
from app.services import scio

router = APIRouter(prefix="/api/scio", tags=["scio"])

SAFE_NAME = re.compile(r"[^\w.\- ]+", re.UNICODE)


def _out_name(upload_name: str | None) -> str:
    stem = (upload_name or "test.pdf").rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    stem = SAFE_NAME.sub("_", stem)
    if stem.lower().endswith(".pdf"):
        stem = stem[:-4]
    return f"{stem or 'test'}_bezOdpovedi.pdf"


async def _read_pdf(file: UploadFile) -> bytes:
    data = await file.read()
    if not data:
        raise HTTPException(400, "Prázdný soubor.")
    if len(data) > settings.max_upload_bytes:
        raise HTTPException(
            413, f"Soubor je větší než limit "
                 f"{settings.max_upload_bytes // (1024 * 1024)} MB.")
    if not data.startswith(b"%PDF"):
        raise HTTPException(415, "Nahraný soubor není PDF.")
    try:
        with fitz.open(stream=data, filetype="pdf") as doc:
            pages = doc.page_count
            encrypted = doc.is_encrypted
    except Exception as exc:
        raise HTTPException(400, f"PDF se nepodařilo přečíst: {exc}") from exc
    if encrypted:
        raise HTTPException(400, "PDF je zaheslované, odemkněte ho prosím nejdřív.")
    if pages > settings.max_pages:
        raise HTTPException(
            413, f"PDF má {pages} stran, limit je {settings.max_pages}.")
    return data


@router.post("/analyze", summary="Dry run — najde odpovědi, nic nemění")
async def analyze(
    file: UploadFile = File(..., description="PDF scio testu s vyznačenými odpověďmi"),
    total: int | None = Form(None, description="počet otázek v testu (kontrola pokrytí)"),
):
    """Equivalent of `python strip_answers.py --src TEST.pdf --total N`."""
    data = await _read_pdf(file)
    try:
        result = await run_in_threadpool(scio.strip, data, total, False)
    except scio.ScioError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"report": result.report.dict()}


@router.post("/strip", summary="Ostrý běh — vrátí PDF bez vyznačených odpovědí")
async def strip(
    file: UploadFile = File(..., description="PDF scio testu s vyznačenými odpověďmi"),
    total: int | None = Form(None, description="počet otázek v testu (kontrola pokrytí)"),
    format: Literal["json", "pdf"] = Form("json"),
    verify: bool = Form(False, description="spustit i kontrolní skript (pomalé)"),
):
    """Equivalent of `strip_answers.py --apply`, optionally plus `verify_answers.py`."""
    data = await _read_pdf(file)
    try:
        result = await run_in_threadpool(scio.strip, data, total, True)
    except scio.ScioError as exc:
        raise HTTPException(422, str(exc)) from exc

    if result.pdf is None or not result.report.total_found:
        raise HTTPException(
            422, "V PDF nebyla nalezena žádná vyznačená odpověď — buď už odpovědi "
                 "neobsahuje, nebo je vyznačuje způsobem, který skript nezná.")

    filename = _out_name(file.filename)

    if format == "pdf":
        return Response(
            content=result.pdf,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}"',
                # so a browser fetch() can read the name back
                "Access-Control-Expose-Headers": "Content-Disposition",
            },
        )

    body = {
        "report": result.report.dict(),
        "filename": filename,
        "pdf_base64": base64.b64encode(result.pdf).decode("ascii"),
    }
    if verify:
        try:
            body["verify"] = await run_in_threadpool(
                scio.verify, data, result.pdf, settings.verify_timeout_s)
        except scio.ScioError as exc:
            body["verify"] = [f"ověření selhalo: {exc}"]
    return body
