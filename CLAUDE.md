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
$env:SCIO_TEST_PDF = "C:\path\to\OSP_NSZ_2025_2026_T5_A.pdf"
.\.venv\Scripts\python.exe -m pytest tests -q
```

## Architecture

A FastAPI service that exposes personal tools as HTTP endpoints for an Astro
site hosted on Netlify. One tool so far: the Scio answer stripper.

The layering matters, because the interesting code is deliberately kept
ignorant of the API:

- **`app/scio/`** — the stripper itself (`strip_answers.py`,
  `verify_answers_cli.py`). These used to be vendored from a separate fix-scio
  project; that project is gone and this repo is now the only home, so fix bugs
  here. They must stay runnable standalone
  (`python -m app.scio.strip_answers --src T.pdf --total 66 --apply`) and must
  not learn anything about HTTP — adaptations go in the service layer. The one
  concession to being imported is guarding `strip_answers.py`'s `sys.stdout`
  rebinding behind `if __name__ == "__main__"`, which a server cannot tolerate.
- **`app/services/scio.py`** — re-implements `strip_answers.py`'s `__main__`
  block against `io.BytesIO` and turns the printed report into dataclasses.
  `verify()` shells out to `verify_answers_cli.py` as a subprocess rather than
  folding it in, so the API's checks are exactly the CLI's; it is slow (renders
  every page at 2x) and therefore opt-in.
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
- Regression benchmark (the PDFs are Scio's and are not in the repo):
  `OSP_NSZ_2025_2026_T5_A.pdf` → `bold=66 frame=4 gap=0`, 66/66 exercises;
  `OSP_NSZ_2025_2026_T5_B.pdf` → `bold=65 frame=4 gap=0`, 66/66;
  `AJ_březen2026.pdf` → `bold=52 frame=0 gap=8`, 60/60;
  `OSP březen I 2019 A.pdf` → `bold=67 frame=2 gap=0`, 66/66;
  `OSP březen 2018 A.pdf` → `bold=67 frame=2 gap=0`, 66/66 (Windows font names,
  size in `Tf` not `Tm`, one `BT/ET` per fragment, a regular subset missing
  `Ú`, superscripts). All five checks in `verify_answers_cli.py` pass cleanly
  on each.
- A fifth sample, `OSP 2021 duben - test B.pdf`, is *already stripped* output
  kept as a regression anchor for p7 ex 21/22 (an annotated exercise heading and
  two accepted answers in one set). Re-running the stripper on it must report
  exactly `bold=3`, and `verify_answers_cli.py` must find 0 leftover bold on
  option lines — a non-zero count anywhere else means a real answer was missed.
- `OSP květen I 2019 B xxx.pdf` is likewise partially stripped output. Its
  headings are split into bold runs `"1"`, `"."`, `" "`; re-running must report
  `bold=28` across pages 2-18 with every mark attributed to a numbered exercise
  (no `ex None`) and 0 leftover bold on option lines.
- Docs: `README.md` is the user-facing guide to the stripper, `DOCUMENTATION.md`
  describes the HTTP service and the deployment.

### Adding another tool

New router under `app/routers/`, new module under `app/services/`, include the
router in `app/main.py`. CORS, limits and the health check are already global.
