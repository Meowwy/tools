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


# --------------------------------------------------------------------- CORS
# The origin list is the one piece of config that breaks the frontend while the
# API itself looks healthy, so pin the real origins against a fresh app built
# with production-shaped settings.

@pytest.fixture(scope="module")
def cors_client(monkeypatch_module=None):
    import importlib
    os.environ["CORS_ORIGINS"] = ("https://pavel-koleckar.cz,"
                                  "https://www.pavel-koleckar.cz,"
                                  "http://localhost:4321")
    os.environ["CORS_ORIGIN_REGEX"] = \
        r"^https://([\w-]+--)?pavel-koleckar-portfolio\.netlify\.app$"
    import app.config
    import app.main
    importlib.reload(app.config)
    main = importlib.reload(app.main)
    yield TestClient(main.app)
    for k in ("CORS_ORIGINS", "CORS_ORIGIN_REGEX"):
        os.environ.pop(k, None)
    importlib.reload(app.config)
    importlib.reload(app.main)


def allowed(client, origin: str) -> bool:
    r = client.options("/api/scio/strip",
                       headers={"Origin": origin,
                                "Access-Control-Request-Method": "POST"})
    return r.headers.get("access-control-allow-origin") == origin


@pytest.mark.parametrize("origin", [
    "https://pavel-koleckar.cz",
    "https://www.pavel-koleckar.cz",
    "https://pavel-koleckar-portfolio.netlify.app",
    "https://deploy-preview-12--pavel-koleckar-portfolio.netlify.app",
    "https://feat-scio-tool--pavel-koleckar-portfolio.netlify.app",
    "http://localhost:4321",
])
def test_portfolio_origins_pass_preflight(cors_client, origin):
    assert allowed(cors_client, origin)


@pytest.mark.parametrize("origin", [
    "http://pavel-koleckar.cz",              # http is a different origin
    "https://pavel-koleckar.cz/",            # a trailing slash is not an origin
    "https://evil.netlify.app",              # someone else's Netlify site
    "https://pavel-koleckar.cz.evil.com",    # suffix, not the domain
])
def test_other_origins_are_refused(cors_client, origin):
    assert not allowed(cors_client, origin)
