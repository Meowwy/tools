"""In-memory driver for the scripts in `app/scio`.

`strip_answers.py` is a CLI that reads and writes files; the API needs the same
work done on bytes, with the per-page report returned as data instead of
printed. This module re-implements the script's `__main__` block against
`io.BytesIO` and collects the marks into JSON-serialisable dataclasses.
"""
from __future__ import annotations

import io
import os
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field, asdict
from pathlib import Path

import fitz
import pikepdf

from app.scio import strip_answers as sa

SCIO_DIR = Path(sa.__file__).parent
VERIFY_CLI = SCIO_DIR / "verify_answers_cli.py"


class ScioError(Exception):
    """A caller-visible failure (bad PDF, nothing found, ...)."""


@dataclass
class Mark:
    """One detected answer marking."""
    page: int
    kind: str          # "bold" | "frame" | "gap"
    exercise: str | None
    label: str         # option label "(C)" for bold/frame, the source text for gap
    text: str          # answer text for bold, "" otherwise
    option_set: int | None = None   # 0/1 for an exercise asking two questions


@dataclass
class Report:
    pages: int
    bold: int
    frame: int
    gap: int
    total_found: int
    exercises_covered: int
    expected_total: int | None = None
    missing: list[int] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    marks: list[Mark] = field(default_factory=list)
    log: list[str] = field(default_factory=list)

    def dict(self) -> dict:
        return asdict(self)


@dataclass
class StripResult:
    report: Report
    pdf: bytes | None


def _answer_key(marks: list[Mark]) -> tuple[int, list[str]]:
    """Coverage bookkeeping, same rules as the script's tail."""
    seen: dict[str | None, list[str]] = {}
    for m in marks:
        seen.setdefault(m.exercise, []).append(f"p{m.page}:{m.label}:{m.kind}")

    conflicts = []
    for ex, hits in seen.items():
        if len(hits) < 2:
            continue
        labels = {h.split(":")[1] for h in hits}
        kinds = {h.split(":")[2] for h in hits}
        sets = {m.option_set for m in marks
                if m.exercise == ex and m.option_set is not None}
        if len(labels) == 1:
            continue                      # double-marked (bold AND framed)
        if len(sets) == len(hits):
            continue                      # two option sets, one answer each
        if kinds == {"bold"} and len(sets) == 1:
            continue                      # one set, several accepted answers:
                                          # the committee marked them all, and
                                          # the stripper only reports that when
                                          # some sibling stayed plain
        conflicts.append(f"ex {ex}: {hits}")
    return len(seen), conflicts


def strip(pdf_bytes: bytes, total: int | None = None, apply: bool = True) -> StripResult:
    """Run the stripper over `pdf_bytes`.

    With `apply=False` nothing is written and `StripResult.pdf` is None — the
    dry run, which still reports every answer it found.
    """
    try:
        pdf = pikepdf.open(io.BytesIO(pdf_bytes))
        doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:                      # pikepdf/fitz raise many types
        raise ScioError(f"nepodařilo se otevřít PDF: {exc}") from exc

    marks: list[Mark] = []
    log: list[str] = []
    tot_b = tot_f = tot_g = 0

    try:
        for p in range(len(pdf.pages)):
            page_log: list[str] = []
            res = sa.process_page(pdf.pages[p], doc[p], page_log)
            if res[0] is None:
                continue
            ops, nb, nf, page_marks, ng = res
            tot_b += nb
            tot_f += nf
            tot_g += ng
            marks += [Mark(page=p + 1, kind=k, exercise=ex, label=str(lbl),
                           text=txt, option_set=sid)
                      for k, ex, lbl, txt, sid in page_marks]
            log.append(f"page {p + 1:2d}: bold={nb} frame={nf} gap={ng}")
            log += page_log
            if apply:
                pdf.pages[p].Contents = pdf.make_stream(
                    pikepdf.unparse_content_stream(ops))
    except ScioError:
        raise
    except Exception as exc:
        raise ScioError(f"zpracování PDF selhalo: {exc}") from exc

    covered, conflicts = _answer_key(marks)
    report = Report(
        pages=len(pdf.pages),
        bold=tot_b, frame=tot_f, gap=tot_g,
        total_found=tot_b + tot_f + tot_g,
        exercises_covered=covered,
        expected_total=total,
        missing=([n for n in range(1, total + 1)
                  if str(n) not in {m.exercise for m in marks}] if total else []),
        conflicts=conflicts,
        marks=marks,
        log=log,
    )

    if not apply:
        return StripResult(report=report, pdf=None)

    out = io.BytesIO()
    pdf.save(out)
    return StripResult(report=report, pdf=out.getvalue())


def verify(original: bytes, stripped: bytes, timeout: int = 120) -> list[str]:
    """Run the vendored `verify_answers_cli.py` and return its output lines.

    The checker is driven as a subprocess rather than folded into this
    module, so its five checks stay exactly the ones the CLI runs and the two
    cannot drift apart. It renders every page at 2x, so it is slow — the API
    only runs it on request.
    """
    with tempfile.TemporaryDirectory() as tmp:
        a = os.path.join(tmp, "a.pdf")
        b = os.path.join(tmp, "b.pdf")
        Path(a).write_bytes(original)
        Path(b).write_bytes(stripped)
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONPATH": str(SCIO_DIR)}
        try:
            proc = subprocess.run(
                [sys.executable, str(VERIFY_CLI), a, b],
                capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, env=env, cwd=tmp,
            )
        except subprocess.TimeoutExpired as exc:
            raise ScioError("ověření překročilo časový limit") from exc
    lines = (proc.stdout or "").splitlines()
    if proc.returncode != 0:
        lines += ["", "verify selhal:", *(proc.stderr or "").splitlines()[-20:]]
    return lines
