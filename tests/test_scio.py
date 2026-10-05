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


# ------------------------------------------------------- two option sets
# An exercise asking two questions about one stem carries two runs of options
# and two answers. Where the runs part cannot be read off the letters - the
# 2026 tests break (A)-(D) / (E)-(H), the 2019 ones (A)-(E) / (F)-(J) - so
# `option_sets` reads it off the vertical rhythm instead. Getting this wrong
# makes the second answer look like a contradiction and leaves it bold, so pin
# the rhythms taken from the real tests. No PDF needed: the input is geometry.

from app.scio.strip_answers import LABEL, option_sets


def fake(labels, ys):
    """Options at baselines `ys`, in the shape `option_sets` consumes."""
    items, pos = [], {}
    for n, (lbl, y) in enumerate(zip(labels, ys)):
        pos[n] = (49.0, y)
        items.append((lbl, [(n, "F1", "text", 0.0, 0.0)]))
    return items, pos


def test_single_option_set_is_never_split():
    items, pos = fake("ABCD", [627.0, 615.0, 603.0, 591.0])
    assert option_sets(items, pos) == [0, 0, 0, 0]


def test_two_sets_split_at_the_heading_gap_2026_layout():
    # OSP_NSZ_2025_2026_T5_A p3 ex 7: (A)-(D), "antonymum", (E)-(H)
    items, pos = fake("ABCDEFGH",
                      [627.0, 614.8, 603.0, 591.0, 556.8, 544.9, 532.9, 520.9])
    assert option_sets(items, pos) == [0, 0, 0, 0, 1, 1, 1, 1]


def test_two_sets_split_at_the_heading_gap_2019_layout():
    # "OSP brezen I 2019 A" p3 ex 7: (A)-(E), "antonymum", (F)-(J)
    items, pos = fake("ABCDEFGHIJ",
                      [627.0, 615.0, 603.0, 591.0, 578.8,
                       544.9, 532.8, 520.9, 508.9, 496.9])
    assert option_sets(items, pos) == [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]


def test_uneven_formula_options_stay_one_set():
    # p17 ex 57: formula options, rows 17-26pt apart. The widest step is still
    # under twice the median, so it is layout, not a second question.
    items, pos = fake("ABCD", [560.0, 542.4, 516.4, 499.4])
    assert option_sets(items, pos) == [0, 0, 0, 0]


def test_a_new_column_is_not_a_new_set():
    # (C) sits back at the top of the right-hand column: a negative step.
    items, pos = fake("ABCD", [600.0, 588.0, 700.0, 688.0])
    assert option_sets(items, pos) == [0, 0, 0, 0]


def test_labels_run_from_a_to_j():
    assert [LABEL.fullmatch(f"({c})") is not None
            for c in "ABCDEFGHIJ"] == [True] * 10
    assert LABEL.fullmatch("(K)") is None


# --------------------------------------------------- baselines and T*
# `positions` feeds every geometric decision in the stripper. It used to ignore
# `T*`, so from the first one on a page every baseline read one line too high -
# which made a mid-line re-anchor look like a new line, and the spacing repair
# then left it alone and opened a gap inside the answer ("legislativn ě").

from app.scio.strip_answers import positions


class Op:
    """Stand-in for a pikepdf content-stream instruction."""

    def __init__(self, operator, *operands):
        self.operator = operator
        self.operands = operands


def test_td_sets_the_leading_that_t_star_then_uses():
    ops = [Op("BT"),
           Op("Tm", 10.0, 0, 0, 10.0, 50.0, 700.0),
           Op("Tj", b"a"),
           Op("TD", 0.0, -1.2),          # moves a line down, leading := 1.2
           Op("Tj", b"b"),
           Op("T*"),                     # same move, named by the leading
           Op("Tj", b"c")]
    pos = positions(ops)
    assert pos[2] == pytest.approx((50.0, 700.0))
    assert pos[4] == pytest.approx((50.0, 688.0))
    assert pos[6] == pytest.approx((50.0, 676.0))


def test_tl_sets_the_leading_too():
    ops = [Op("Tm", 10.0, 0, 0, 10.0, 50.0, 700.0),
           Op("TL", 1.5),
           Op("Tj", b"a"),
           Op("T*"),
           Op("Tj", b"b")]
    pos = positions(ops)
    assert pos[4] == pytest.approx((50.0, 685.0))


def test_t_star_returns_to_the_line_start_not_the_pen():
    # T* is relative to the line matrix, so the horizontal move made inside the
    # line is not carried over.
    ops = [Op("Tm", 10.0, 0, 0, 10.0, 50.0, 700.0),
           Op("TD", 2.0, -1.2),
           Op("Tj", b"a"),
           Op("Td", 5.0, 0.0),           # advance within the line
           Op("Tj", b"b"),
           Op("T*"),
           Op("Tj", b"c")]
    pos = positions(ops)
    assert pos[2] == pytest.approx((70.0, 688.0))
    assert pos[4] == pytest.approx((120.0, 688.0))
    assert pos[6] == pytest.approx((120.0, 676.0))


def test_quote_shows_on_the_next_line():
    ops = [Op("Tm", 10.0, 0, 0, 10.0, 50.0, 700.0),
           Op("TL", 1.2),
           Op("Tj", b"a"),
           Op("'", b"b")]
    pos = positions(ops)
    assert pos[3] == pytest.approx((50.0, 688.0))


def test_tm_reanchors_and_clears_the_drift():
    ops = [Op("Tm", 10.0, 0, 0, 10.0, 50.0, 700.0),
           Op("TD", 0.0, -1.2),
           Op("Tj", b"a"),
           Op("Tm", 10.0, 0, 0, 10.0, 241.2, 688.0),   # mid-line re-anchor
           Op("Tj", b"b")]
    pos = positions(ops)
    assert pos[2][1] == pytest.approx(pos[4][1]), "same baseline, not a new line"


# ------------------------------------- annotated headings, several answers
# "OSP 2021 duben - test B" p7 ex 22 breaks two assumptions at once: the
# exercise number shares its run with a note the committee added, and the same
# note says two options are correct and both are marked. Miss the first and the
# options land under ex 21, which then looks like three contradictory answers;
# miss the second and both of ex 22's answers stay bold.

from app.scio.strip_answers import EXHEAD, EXNUM
from app.services.scio import Mark, _answer_key


def test_exhead_reads_the_number_off_an_annotated_heading():
    m = EXHEAD.match("22. Na základě doporučení NOK uznány dvě správné")
    assert m is not None and m.group(1) == "22"
    assert EXHEAD.match("7. ").group(1) == "7"
    assert EXHEAD.match("22.").group(1) == "22"


def test_exhead_still_needs_the_number_first():
    assert EXHEAD.match("koncem 18. století") is None
    assert EXHEAD.match("(A)") is None
    assert EXHEAD.match("123. ") is None


def test_exnum_stays_strict_so_it_cannot_cut_an_option_body_short():
    # EXNUM ends an option body; an ordinal inside an answer must not.
    assert EXNUM.match("22. Na základě doporučení NOK") is None
    assert EXNUM.match("22. ") is not None


def test_two_accepted_answers_in_one_set_are_not_a_conflict():
    marks = [Mark(page=7, kind="bold", exercise="22", label="(A)",
                  text="žádné", option_set=0),
             Mark(page=7, kind="bold", exercise="22", label="(C)",
                  text="jen II", option_set=0)]
    covered, conflicts = _answer_key(marks)
    assert (covered, conflicts) == (1, [])


def test_a_bold_and_a_framed_answer_on_different_options_still_conflict():
    marks = [Mark(page=7, kind="bold", exercise="22", label="(A)",
                  text="žádné", option_set=0),
             Mark(page=7, kind="frame", exercise="22", label="(C)",
                  text="", option_set=0)]
    assert _answer_key(marks)[1] == ["ex 22: ['p7:(A):bold', 'p7:(C):frame']"]


# ------------------------------------------------------- split exercise headings
# "OSP květen I 2019 B" sets every heading as three bold runs - "1", ".", " " -
# so no single run reads "1." and every option fell under exercise None, where
# the bold answers of several exercises looked like one contradictory set.

from app.scio.strip_answers import heading_at

B2R = {"/B": "/R"}


def _runs(*parts):
    """(text, font, y) -> runs and positions in the shape process_page uses."""
    runs = [(i, f, t, 0.0, 0.0) for i, (t, f, _) in enumerate(parts)]
    pos = {i: (30.0 + 5 * i, y) for i, (_, _, y) in enumerate(parts)}
    return runs, pos


def test_heading_assembled_from_split_runs():
    runs, pos = _runs(("1", "/B", 700), (".", "/B", 700), (" ", "/B", 700))
    assert heading_at(runs, pos, B2R, 0) == "1"


def test_heading_in_one_run_still_found():
    runs, pos = _runs(("22. Na základě doporučení NOK", "/B", 700))
    assert heading_at(runs, pos, B2R, 0) == "22"


def test_heading_needs_bold_and_one_baseline():
    runs, pos = _runs(("1", "/R", 700), (".", "/R", 700))
    assert heading_at(runs, pos, B2R, 0) is None
    runs, pos = _runs(("1", "/B", 700), (".", "/B", 688))
    assert heading_at(runs, pos, B2R, 0) is None


def test_bold_label_is_not_a_heading():
    runs, pos = _runs(("(A)", "/B", 700), ("1.", "/B", 700))
    assert heading_at(runs, pos, B2R, 0) is None
