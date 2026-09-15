FROM python:3.11-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# pikepdf and PyMuPDF ship manylinux wheels for cp311, so no build toolchain is
# needed. Copy requirements first so the layer caches across code changes.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app

# Non-root: the stripper only ever touches a private temp dir.
RUN useradd --create-home --uid 10001 appuser
USER appuser

EXPOSE 8080

# One worker: the PDF work is CPU-bound and already runs in a threadpool, and a
# shared-cpu-1x Fly machine has nothing to gain from more processes.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
