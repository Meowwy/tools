# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

All local commands assume the checked-in virtualenv at `.venv`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

# dev server with reload, http://127.0.0.1:8000/docs
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload

# tests
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m pytest tests/test_scio.py::test_health -q   # single test

# deploy (Fly builds the image remotely; there is no local Docker daemon here)
fly deploy
```

Tests that exercise real answer detection are skipped unless `SCIO_TEST_PDF`
points at a real Scio test PDF (they are copyrighted and not in the repo):

```powershell
$env:SCIO_TEST_PDF = "D:\1 Projects\fix-scio\OSP_NSZ_2025_2026_T5_A.pdf"
.\.venv\Scripts\python.exe -m pytest tests -q
```

## Architecture

A FastAPI service that exposes personal tools as HTTP endpoints for an Astro
site hosted on Netlify. One tool so far: the Scio answer stripper.

The layering matters, because the interesting code is not ours:

- **`app/scio/`** — a vendored copy of the scripts from `D:\1 Projects\fix-scio`
  (`strip_answers.py`, `verify_answers_cli.py`). Treat these as upstream. The
  **only** local edit is guarding `strip_answers.py`'s `sys.stdout` rebinding
  behind `if __name__ == "__main__"`, which a server process cannot tolerate.
  Keep it that way so upstream fixes can be pulled across with a plain diff —
  put adaptations in the service layer instead.
- **`app/services/scio.py`** — re-implements `strip_answers.py`'s `__main__`
  block against `io.BytesIO` and turns the printed report into dataclasses.
  `verify()` shells out to `verify_answers_cli.py` as a subprocess rather than
  refactoring it, again to avoid drift; it is slow (renders every page at 2x)
  and therefore opt-in.
- **`app/routers/scio.py`** — validation (magic bytes, size, page count,
  encryption) and the two response shapes. Raises `HTTPException`; the service
  layer raises `ScioError`, which the router maps to 422.
- **`app/config.py`** — every knob is an env var, set in `fly.toml` `[env]`.

### Things that are easy to get wrong

- **The report is the answer key.** `strip_answers.py` does not persist which
  option was correct; once the PDF is written the information is gone. That is
  why `/api/scio/strip` defaults to `format=json`, returning the report
  *alongside* a base64 PDF in one round trip. `format=pdf` streams the file and
  discards the key.
- **The stripping is CPU-bound and synchronous.** Endpoints are `async def` for
  the upload read, but every call into `app.services.scio` goes through
  `run_in_threadpool`. Do not call it directly from the event loop.
- **`--total` is the only real safety net.** Without it the script cannot tell a
  missed answer from a test that has none, so `total` is plumbed through both
  endpoints and surfaces as `report.missing`.
- Regression benchmark from the upstream README, reproduced by the smoke test:
  `OSP_NSZ_2025_2026_T5_A.pdf` → `bold=66 frame=4 gap=0`, 66/66 exercises;
  `AJ_březen2026.pdf` → `bold=52 frame=0 gap=8`, 60/60.

### Adding another tool

New router under `app/routers/`, new module under `app/services/`, include the
router in `app/main.py`. CORS, limits and the health check are already global.
