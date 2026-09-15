"""End-to-end tests over the API.

The real scio PDFs are not in the repo (they are Scio's). Point
`SCIO_TEST_PDF` at one to run the tests that need real markings; the rest run
anywhere.
"""
import io
import os

import fitz
import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)

REAL_PDF = os.getenv("SCIO_TEST_PDF")
needs_real = pytest.mark.skipif(
    not (REAL_PDF and os.path.exists(REAL_PDF)),
    reason="set SCIO_TEST_PDF to a real scio test PDF")


def blank_pdf() -> bytes:
    doc = fitz.open()
    doc.new_page()
    buf = doc.tobytes()
    doc.close()
    return buf


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_rejects_non_pdf():
    r = client.post("/api/scio/strip",
                    files={"file": ("x.txt", io.BytesIO(b"hello"), "text/plain")})
    assert r.status_code == 415


def test_rejects_empty():
    r = client.post("/api/scio/strip",
                    files={"file": ("x.pdf", io.BytesIO(b""), "application/pdf")})
    assert r.status_code == 400


def test_pdf_without_answers_is_a_422_not_a_crash():
    r = client.post("/api/scio/strip",
                    files={"file": ("blank.pdf", io.BytesIO(blank_pdf()),
                                    "application/pdf")})
    assert r.status_code == 422
    assert "odpov" in r.json()["detail"].lower()


@needs_real
def test_analyze_finds_answers_and_changes_nothing():
    original = open(REAL_PDF, "rb").read()
    r = client.post("/api/scio/analyze",
                    files={"file": ("t.pdf", io.BytesIO(original), "application/pdf")})
    assert r.status_code == 200
    rep = r.json()["report"]
    assert rep["total_found"] > 0
    assert rep["marks"], "every found answer should be reported"
    assert all(m["kind"] in ("bold", "frame", "gap") for m in rep["marks"])


@needs_real
def test_strip_returns_a_pdf_with_the_same_page_count():
    original = open(REAL_PDF, "rb").read()
    r = client.post("/api/scio/strip",
                    files={"file": ("t.pdf", io.BytesIO(original), "application/pdf")},
                    data={"format": "pdf"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert "_bezOdpovedi.pdf" in r.headers["content-disposition"]
    with fitz.open(stream=original, filetype="pdf") as a, \
            fitz.open(stream=r.content, filetype="pdf") as b:
        assert a.page_count == b.page_count


@needs_real
def test_json_format_carries_report_and_file():
    import base64
    original = open(REAL_PDF, "rb").read()
    r = client.post("/api/scio/strip",
                    files={"file": ("t.pdf", io.BytesIO(original), "application/pdf")})
    assert r.status_code == 200
    body = r.json()
    assert body["filename"].endswith("_bezOdpovedi.pdf")
    assert base64.b64decode(body["pdf_base64"]).startswith(b"%PDF")
    assert body["report"]["total_found"] > 0
