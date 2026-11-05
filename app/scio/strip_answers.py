# -*- coding: utf-8 -*-
"""Strip the marked answers from a Scio OSP test PDF.

Two marking styles are used in this document:

  1. BOLD  - the option's answer text is set in Times-Bold while the other
     options are regular. (The "(A)".."(D)" labels are bold on every option, so
     the label itself is never evidence; only the text after it counts.)
     Some exercises ask two questions about one stem and carry two sets of
     options, each with its own answer - "(A)".."(D)" and "(E)".."(H)" in the
     2026 tests, "(A)".."(E)" and "(F)".."(J)" in the 2019 ones. One set can
     also carry more than one answer, where the committee accepted two options
     after the fact and marked them both.
  2. FRAME - a thin black rectangle drawn around one whole option. Used where
     the option is a formula or a chart, which cannot be bolded. It is painted
     as 8 filled `re`/`f` rects (corners + edges), Word table-border style.

Bold removal re-points the run at the regular face and repairs spacing; see the
model notes in unbold.py. Frame removal simply drops the `re`/`f` op pairs.

Usage:  python strip_answers.py            # dry run, reports what it would do
        python strip_answers.py --apply
"""
import pikepdf, fitz, io, sys, re, argparse

# Only rebind stdout when run as a script. Imported as a library (the API does
# that) it must leave the host process's streams alone.
if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


# ------------------------------------------------------------- font decoding
def parse_tounicode(data):
    txt = data.decode("latin-1", "replace")
    m = {}
    for blk in re.findall(r"beginbfchar(.*?)endbfchar", txt, re.S):
        for src, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
            m[int(src,16)] = bytes.fromhex(dst).decode("utf-16-be","replace")
    for blk in re.findall(r"beginbfrange(.*?)endbfrange", txt, re.S):
        for lo, hi, dst in re.findall(r"<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>\s*<([0-9A-Fa-f]+)>", blk):
            lo,hi,base = int(lo,16), int(hi,16), int(dst,16)
            for i in range(lo, hi+1):
                m[i] = chr(base + (i-lo))
    return m

def font_info(page):
    info = {}
    for name, f in page.Resources.Font.items():
        sub = str(f.get("/Subtype")); base = str(f.get("/BaseFont"))
        tu = parse_tounicode(f.ToUnicode.read_bytes()) if "/ToUnicode" in f else {}
        info[str(name)] = dict(base=base, sub=sub, tu=tu, two=(sub=="/Type0"), obj=f)
    return info

def decode(s, fi):
    b = bytes(s); out=[]
    if fi["two"]:
        for i in range(0, len(b)-1, 2):
            out.append(fi["tu"].get((b[i]<<8)|b[i+1], "\ufffd"))
    else:
        for ch in b:
            out.append(fi["tu"].get(ch, bytes([ch]).decode("cp1252","replace")))
    return "".join(out)

SRC = "OSP_NSZ_2025_2026_T5_A.pdf"   # override with --src
OUT = "OSP_NSZ_2025_2026_T5_A_bezOdpovedi.pdf"

# Scio labels the options (A) onwards and never past (J): the synonym /
# antonym pages run (A)-(E) for one question and (F)-(J) for the next.
LABEL = re.compile(r"\([A-J]\)")
EXNUM = re.compile(r"^\s*\d{1,2}\.\s*$")
# The number usually stands alone in its own bold run, which is what EXNUM
# matches, but a question the committee annotated carries the note in the same
# run: "22. Na základě doporučení NOK uznány dvě správné odpovědi". So a bold
# run that merely STARTS with the number heads an exercise too. Only the
# heading map uses this; EXNUM stays strict where it ends an option body, so a
# date or an ordinal inside an answer cannot cut the body short.
EXHEAD = re.compile(r"^\s*(\d{1,2})\.(\s|$)")
# Word-formation exercises have no options at all: the answer is a bold word
# standing where the gap belongs, cued by a capitalised prompt in brackets
# ("... she felt immense **relief** ... (RELIEVE)"). Unbolding would leave the
# answer readable, so the word is replaced by a blank instead.
GAP = "______"
CUE = re.compile(r"\([A-Z]{3,}\)")
BREAK_OPS = {"Tm", "BT", "ET", "T*"}
# How far a superscript or subscript sits off its line's baseline, at most. A
# line is ~12 pt below the last, so half of that still tells the two apart.
RISE = 6.0


# --------------------------------------------------------------------- fonts
# Bold face -> the face it should fall back to. Italic has its own pair: a word
# the question sets in italic stays italic when it is part of the answer and
# gets bolded on top, so it must land on Times-Italic, not Times-Regular.
# Older tests (2018 and before) do not embed Times and name it the Windows way,
# "Times New Roman,Bold", so those names need pairs of their own.
UNBOLD = {"TimesNewRomanPS-BoldMT": "TimesNewRomanPSMT",
          "TimesNewRomanPS-BoldItalicMT": "TimesNewRomanPS-ItalicMT",
          "Times New Roman,Bold": "Times New Roman",
          "Times New Roman,BoldItalic": "Times New Roman,Italic"}


def family(v):
    return v["base"].split("+")[-1].lstrip("/"), v["sub"]


def bold_map(fi):
    """Bold Times resource -> its unbolded counterpart, matched on subtype so
    that WinAnsi maps to WinAnsi and Identity-H to Identity-H.

    A page can hold the same face more than once: a test that went through a
    PDF editor carries the editor's own subsets (/FXF1, /FXF2) next to the
    producer's (/F5, /F9), each numbering its glyphs differently. Every bold
    resource is mapped, to the regular one whose codes spell the same letters
    where there is a choice; respell() re-encodes whatever still differs."""
    out = {}
    for n, v in fi.items():
        base, sub = family(v)
        regs = [r for r, w in fi.items() if family(w) == (UNBOLD.get(base), sub)]
        if regs:
            out[n] = max(regs, key=lambda r: sum(
                fi[r]["tu"].get(c) == ch for c, ch in v["tu"].items()))
    return out


# Advance widths (1/1000 em) of Times New Roman Regular for the WinAnsi letters
# Czech borrows; see respell().
TNR_WIDTHS = {"Á": 722, "É": 611, "Í": 333, "Ó": 722, "Ú": 722, "Ý": 722,
              "á": 444, "é": 444, "í": 278, "ó": 500, "ú": 500, "ý": 500,
              "Ä": 722, "Ö": 722, "Ü": 722, "ä": 444, "ö": 500, "ü": 500}


def spare_face(fi, reg):
    """A simple, NOT embedded face with the same name as `reg`, or None. The
    viewer draws such a face from the full system font, so it has every
    WinAnsi glyph no matter what the document happened to use."""
    for n, v in fi.items():
        if v["base"] != fi[reg]["base"] or v["two"]:
            continue
        fd = v["obj"].get("/FontDescriptor")
        if fd is None or not any(k in fd for k in
                                 ("/FontFile", "/FontFile2", "/FontFile3")):
            return n
    return None


def respell(o, f, reg, fi, W):
    """The run `o`, set in bold face `f`, respelled for regular face `reg` as
    a list of (face, instruction).

    Normally that is just `o` itself in `reg`, since the producer's bold and
    regular subsets share glyph codes. Two things break that:
      - A subset only carries the glyphs its text used, and in the older tests
        (2018) the regular subset can lack a letter the bold one has -
        "Účinnost" in an answer, while no plain text on the page starts with
        "Ú". Set in `reg` that letter simply vanishes.
      - A PDF editor's bold subset numbers its glyphs its own way, so its codes
        spell other letters, or nothing, in `reg`.
    Such a letter is looked up by its Unicode value in the regular faces of
    the same family, `reg` first, and failing that moves to the page's
    non-embedded regular face (`spare_face`), whose width table is extended
    to cover it. Returns None when a letter cannot be placed anywhere; the
    caller then leaves the run alone rather than print a hole."""
    if not fi[f]["two"] or not fi[reg]["two"]:
        return [(reg, o)]
    items = (list(o.operands[0]) if str(o.operator) == "TJ"
             else [o.operands[-1]])
    codes = {(b[k] << 8) | b[k + 1] for it in items
             if isinstance(it, pikepdf.String)
             for b in [bytes(it)] for k in range(0, len(b) - 1, 2)}
    tu = fi[f]["tu"]
    regs = [reg] + [n for n, v in fi.items()
                    if n != reg and family(v) == family(fi[reg])]
    spelled = {}            # character -> (face, code bytes) in a regular face
    for r in reversed(regs):
        for c, ch in fi[r]["tu"].items():
            if c in W[r]:
                spelled[ch] = (r, c.to_bytes(2, "big"))
    spell = {}              # bold code -> (face, code bytes)
    for c in codes:
        ch = tu.get(c)
        if c in W[reg] and fi[reg]["tu"].get(c, ch) == ch:
            spell[c] = (reg, c.to_bytes(2, "big"))
        elif ch in spelled:
            spell[c] = spelled[ch]
    if len(spell) == len(codes) and all(
            face == reg and int.from_bytes(b, "big") == c
            for c, (face, b) in spell.items()):
        return [(reg, o)]

    missing = codes - spell.keys()
    spare = spare_face(fi, reg) if missing else None
    for c in missing:
        if spare is None or tu.get(c) not in TNR_WIDTHS:
            return None
        spell[c] = (spare, tu[c].encode("cp1252"))
    if missing:
        obj = fi[spare]["obj"]
        fc = int(obj.get("/FirstChar", 0))
        ws = [float(x) for x in obj.get("/Widths", [])]
        for c in missing:
            b1 = spell[c][1][0]
            ws += [0.0] * (b1 - fc + 1 - len(ws))
            ws[b1 - fc] = TNR_WIDTHS[tu[c]]
            W[spare][b1] = ws[b1 - fc]
        obj.Widths = pikepdf.Array([num(x) for x in ws])
        obj.LastChar = fc + len(ws) - 1

    pieces, cur, buf, acc = [], reg, [], b""

    def flush_str():
        nonlocal acc
        if acc:
            buf.append(pikepdf.String(acc))
            acc = b""

    def flush(face):
        nonlocal buf
        flush_str()
        if buf:
            pieces.append((face, pikepdf.ContentStreamInstruction(
                [pikepdf.Array(buf)], pikepdf.Operator("TJ"))))
        buf = []

    for it in items:
        if not isinstance(it, pikepdf.String):
            flush_str()
            buf.append(it)
            continue
        b = bytes(it)
        for k in range(0, len(b) - 1, 2):
            face, code = spell[(b[k] << 8) | b[k + 1]]
            if face != cur:
                flush(cur)
                cur = face
            acc += code
    flush(cur)
    return pieces


def widths_of(f):
    w = {}
    if str(f.get("/Subtype")) == "/Type0":
        df = f.DescendantFonts[0]
        w["__default__"] = float(df.get("/DW", 1000))
        arr = df.get("/W")
        if arr is not None:
            i, arr = 0, list(arr)
            while i < len(arr):
                a = int(arr[i])
                if isinstance(arr[i + 1], pikepdf.Array):
                    for j, x in enumerate(arr[i + 1]):
                        w[a + j] = float(x)
                    i += 2
                else:
                    b, val = int(arr[i + 1]), float(arr[i + 2])
                    for c in range(a, b + 1):
                        w[c] = val
                    i += 3
    else:
        fc = int(f.get("/FirstChar", 0))
        for j, x in enumerate(f.get("/Widths", [])):
            w[fc + j] = float(x)
        w["__default__"] = 0.0
    return w


def gap_bytes(fi, name):
    """GAP encoded for font `name`, or None if that font has no underscore.
    Simple fonts carry no ToUnicode entry for it here, but the encoding is
    WinAnsi, so the code is the ASCII one."""
    v = fi[name]
    rev = {ch: c for c, ch in v["tu"].items()}
    code = rev.get("_", None if v["two"] else 0x5F)
    if code is None:
        return None
    return (b"".join(code.to_bytes(2, "big") for _ in GAP) if v["two"]
            else bytes([code]) * len(GAP))


def advance(operands, op, fname, W, fi, tc, tw, size):
    """Advance width of a show-text run in text-space units, i.e. what a
    Td or a Tm offset has to move by. Glyph widths and TJ kerns scale with the
    font size, Tc and Tw do not. Newer tests set every font at size 1 and put
    the scale in Tm, which hides the difference; the 2018 ones use `Tf 9.96`
    with a unit Tm, and leaving the size out under-corrects tenfold."""
    two = fi[fname]["two"]
    wt = W[fname]
    total = 0.0
    for it in (list(operands[0]) if op == "TJ" else [operands[-1]]):
        if isinstance(it, pikepdf.String):
            b = bytes(it)
            cs = ([(b[i] << 8) | b[i + 1] for i in range(0, len(b) - 1, 2)]
                  if two else list(b))
            for c in cs:
                total += wt.get(c, wt["__default__"]) / 1000.0 * size + tc
                if not two and c == 32:
                    total += tw
        else:
            total -= float(it) / 1000.0 * size
    return total


def num(x):
    # 6 decimals, not the producer's 4: the line-return giveback must land the
    # next line back on its original origin, and rounding each rewritten offset
    # to 4 places leaves a visible-to-a-pixel-diff ~0.01pt drift.
    return pikepdf.Object.parse(f"{x:.6f}".encode())


# ---------------------------------------------------------------- text model
def collect_runs(ops, fi):
    """Show-text runs as (op_index, font, text, tc, tw)."""
    runs, cur, tc, tw = [], None, 0.0, 0.0
    for i, o in enumerate(ops):
        nm = str(o.operator)
        if nm == "Tf":
            cur = str(o.operands[0])
        elif nm == "Tc":
            tc = float(o.operands[0])
        elif nm == "Tw":
            tw = float(o.operands[0])
        elif nm in ("Tj", "TJ") and cur in fi:
            if nm == "TJ":
                t = "".join(decode(x, fi[cur]) for x in o.operands[0]
                            if isinstance(x, pikepdf.String))
            else:
                t = decode(o.operands[-1], fi[cur])
            runs.append((i, cur, t, tc, tw))
    return runs


def size_at(ops, i):
    """Font size in effect at op i."""
    for x in range(i, -1, -1):
        if str(ops[x].operator) == "Tf":
            return ops[x].operands[1]
    return 1


def between(ops, a, b):
    """What separates two runs: 'hard' (new text object / Tm), 'line' (TD with
    a vertical move), or None."""
    hard = line = False
    for x in range(a + 1, b):
        nm = str(ops[x].operator)
        if nm in BREAK_OPS:
            hard = True
        elif nm in ("TD", "Td") and abs(float(ops[x].operands[1])) > 1e-9:
            line = True
    return "hard" if hard else ("line" if line else None)


def positions(ops):
    """Device-space origin of every show-text run, by tracking the text matrix.

    `T*` (and the `'` / `"` that imply it) move down by the leading instead of
    naming an offset, so the leading has to be tracked too: `TL` sets it, and so
    does every `TD`. Miss those and every baseline after the first `T*` reads one
    line too high until the next `Tm` or `BT` resets it - which silently turns a
    mid-line re-anchor into what looks like a new line, and the spacing repair
    in process_page() then declines to move it.
    """
    pos = {}
    tm = tlm = [1.0, 0, 0, 1.0, 0, 0]
    lead = 0.0

    def move(tx, ty):
        a, b, c, d, e, f = tlm
        return [a, b, c, d, tx * a + ty * c + e, tx * b + ty * d + f]

    for i, o in enumerate(ops):
        nm = str(o.operator)
        if nm == "BT":
            tm = tlm = [1.0, 0, 0, 1.0, 0, 0]
        elif nm == "Tm":
            tm = tlm = [float(x) for x in o.operands]
        elif nm == "TL":
            lead = float(o.operands[0])
        elif nm in ("Td", "TD"):
            tx, ty = float(o.operands[0]), float(o.operands[1])
            if nm == "TD":
                lead = -ty
            tm = tlm = move(tx, ty)
        elif nm in ("T*", "'", '"'):
            tm = tlm = move(0.0, -lead)
        if nm in ("Tj", "TJ", "'", '"'):
            pos[i] = (tm[4], tm[5])
    return pos


def label_at(runs, pos, k):
    """The option label that begins at run k, and the index of its last run.
    The producer sometimes breaks a label across runs - "(C" then ")" - so a
    label may have to be assembled from a few runs sharing one baseline."""
    t, y = "", pos[runs[k][0]][1]
    for j in range(k, min(k + 3, len(runs))):
        if abs(pos[runs[j][0]][1] - y) > 0.5:
            break
        t += runs[j][2].strip()
        if LABEL.fullmatch(t):
            return t, j
        if len(t) > 3:
            break
    return None, k


def heading_at(runs, pos, b2r, k):
    """The exercise number whose bold heading begins at run k and the index
    of the heading's last run, or (None, k).
    Like a label, a heading can arrive in pieces - "1", ".", " " as three runs
    in the 2019 tests - so it is assembled from the bold runs that follow on
    the same baseline before EXHEAD is asked. The caller must skip the runs
    the heading used, or the tail of "6", "4", "." reads as exercise 4."""
    t, y = "", pos[runs[k][0]][1]
    for j in range(k, min(k + 3, len(runs))):
        if runs[j][1] not in b2r or abs(pos[runs[j][0]][1] - y) > 0.5:
            break
        t += runs[j][2]
        m = EXHEAD.match(t.lstrip())
        if m:
            return m.group(1), j
        if not re.fullmatch(r"\s*\d{0,2}\.?", t):
            break
    return None, k


def options(ops, runs, pos):
    """Each option as (label, [segments]); a segment is a run list sharing one
    TD chain. The body is bounded geometrically: it never rises above the
    label's baseline (that means a new column) and never dedents back to the
    label margin (that means a new paragraph or exercise). Wrapped answer lines
    stay at the text column, so they are captured; the passage text that follows
    the last option returns to the margin, so it is not."""
    out = []
    for k in range(len(runs)):
        lbl, kend = label_at(runs, pos, k)
        if lbl is None:
            continue
        i = runs[k][0]
        lx, ly = pos[i]
        body = []
        for j in range(kend + 1, len(runs)):
            ri, rt = runs[j][0], runs[j][2].strip()
            # A label repeating this option's OWN letter is the option's text,
            # not the next option: the "where would this sentence fit?" type
            # reads "(A) (A)" / "(B) (B)". A different letter on the same line
            # is the next option of a horizontal layout, so it ends the body.
            nxt = label_at(runs, pos, j)[0]
            if (nxt is not None and nxt != lbl) or EXNUM.match(rt):
                break
            rx, ry = pos[ri]
            # Rising above the label means a new column - except for a
            # superscript ("5 cm²"), which sits a little higher in a smaller
            # size and is still part of this option.
            sup = (0.5 < ry - ly < RISE
                   and float(size_at(ops, ri)) < float(size_at(ops, i)))
            if (ry > ly + 0.5 and not sup) or ly - ry > 100:
                break
            # Answer text is indented past the label; anything starting back at
            # the label margin is a new paragraph. Compare against the label,
            # not against the first run - formula options place their glyphs out
            # of order, so the first run is not the leftmost.
            if rt and rx <= lx + 1.0:
                break
            if rt:
                body.append(runs[j])
        if body:
            out.append((lbl, body))
    return out


def option_sets(items, pos):
    """Which answer set each option of one exercise belongs to, in page order.

    An exercise that asks two questions about one stem carries two runs of
    options, each with its own answer. The letters do not restart between them
    and the boundary moves with the test: OSP 2026 runs (A)-(D) then (E)-(H),
    the 2019 synonym/antonym pages run (A)-(E) then (F)-(J). So the split is
    read off the layout instead, where it is unambiguous: the second run is
    introduced by its own heading ("antonymum"), which breaks the vertical
    rhythm of the options. Inside a set the step from one option to the next is
    one line - 12pt in every test seen, up to 1.5x that where the options are
    formulas - while a set boundary is about three lines, so twice the median
    step separates the two cleanly.

    A non-positive step means the next option sits higher on the page, i.e. a
    new column, which is layout, not a new question - never a boundary.
    """
    steps = [pos[a[1][-1][0]][1] - pos[b[1][0][0]][1]
             for a, b in zip(items, items[1:])]
    up = sorted(g for g in steps if g > 0)
    pitch = up[len(up) // 2] if up else 0.0
    ids, s = [0], 0
    for g in steps:
        if pitch and g > 2.0 * pitch:
            s += 1
        ids.append(s)
    return ids


# -------------------------------------------------------------------- frames
def frames(ops):
    """Consecutive re/f groups in one fill colour that form a hollow frame."""
    res, cur, col = [], [], None

    def flush():
        if len(cur) >= 4:
            x0 = min(r[1] for r in cur); y0 = min(r[2] for r in cur)
            x1 = max(r[1] + r[3] for r in cur); y1 = max(r[2] + r[4] for r in cur)
            if (all(min(r[3], r[4]) < 1.5 for r in cur)
                    and x1 - x0 > 20 and y1 - y0 > 5):
                res.append(dict(col=col, box=(x0, y0, x1, y1),
                                idx=[r[0] for r in cur]))
        cur.clear()

    for i, o in enumerate(ops):
        nm = str(o.operator)
        if nm == "g":
            v = float(o.operands[0])
            if v != col:
                flush()
                col = v
        elif nm in ("rg", "k", "sc", "scn", "cs"):
            flush(); col = None
        elif nm == "re":
            x, y, w, h = (float(v) for v in o.operands)
            cur.append((i, x, y, w, h))
        elif nm == "f":
            pass
        elif nm in ("q", "Q", "cm", "BT", "ET", "S", "W", "n", "m", "l", "c", "v", "y", "h"):
            flush()
    flush()
    return res


def answer_frames(ops, fpage, height):
    """Black frames that enclose exactly one option label -> answer markers.
    Excludes the page-header frame and the data-table borders, which enclose no
    option label."""
    hits = []
    for fr in frames(ops):
        if fr["col"] != 0:
            continue
        x0, y0, x1, y1 = fr["box"]
        clip = fitz.Rect(x0, height - y1, x1, height - y0)
        txt = fpage.get_text("text", clip=clip)
        labels = LABEL.findall(txt)
        if len(labels) == 1:
            hits.append((labels[0], fr))
    return hits


# --------------------------------------------------------------------- page
def process_page(page, fpage, log):
    if "/Font" not in page.Resources:
        return None, 0, 0
    fi = font_info(page)
    b2r = bold_map(fi)
    W = {n: widths_of(v["obj"]) for n, v in fi.items()}
    ops = list(pikepdf.parse_content_stream(page))
    runs = collect_runs(ops, fi)
    pos = positions(ops)

    opts_list = options(ops, runs, pos)

    # exercise number in effect at each op index, for reporting
    exnum, marks = {}, []
    in_body = {r[0] for _, body in opts_list for r in body}
    cur_ex, skip = None, -1
    for k, (i, f, t, _, _) in enumerate(runs):
        if k > skip and i not in in_body:
            m, end = heading_at(runs, pos, b2r, k)
            if m:
                cur_ex, skip = m, end
        exnum[i] = cur_ex

    wrap, retd, retm, drop, subst = {}, {}, {}, set(), {}

    # Group the options by exercise. An answer is an option whose body carries
    # bold text while at least one sibling does not - a comparative test, because
    # a formula option may have only a stray bold comma amid italic/Symbol math
    # (ex. 59), so "every run is bold" would miss it.
    # An exercise may carry two option sets - one per question - so the
    # comparative test runs per set, not per exercise, or the two bold answers
    # would look like a contradiction. Where the sets part is a layout question,
    # not a question about the letters; see option_sets().
    per_ex = {}
    for lbl, body in opts_list:
        per_ex.setdefault(exnum.get(body[0][0]), []).append((lbl, body))
    groups = {}
    for ex, items in per_ex.items():
        for sid, it in zip(option_sets(items, pos), items):
            groups.setdefault((ex, sid), []).append(it)

    for (ex, sid), items in groups.items():
        hot = [it for it in items if any(r[1] in b2r for r in it[1])]
        # Bold is comparative, so some sibling has to be plain: a set where
        # every option is bold says nothing about which one is the answer.
        # Several bold options among plain ones are no contradiction though -
        # the test committee sometimes accepts more than one answer and marks
        # them all ("22. Na základě doporučení NOK uznány dvě správné
        # odpovědi"), and every one of them has to go.
        if not hot or len(hot) == len(items) > 1:
            if hot:
                log.append(f"    ?? ex {ex}: all {len(hot)} options carry "
                           f"bold - skipped")
            continue
        if len(hot) > 1:
            log.append(f"    ** ex {ex}: {len(hot)} options marked "
                       f"({[h[0] for h in hot]}) - all of them are answers")

        for lbl, body in hot:
            text = "".join(r[2] for r in body).strip()
            marks.append(("bold", ex, lbl, text, sid))
            log.append(f"    bold  ex {str(ex):>3}  {lbl} {text[:60]!r}")

            # Walk the option's runs in order carrying two accumulators:
            #   pending - width changes not yet absorbed by a positioning operator.
            #             Some runs have no Td of their own and simply continue from
            #             the pen, so the next Td owes several runs' changes at once.
            #   off     - how far the LINE matrix has drifted from the original.
            # Positioning operators are then repaired by kind:
            #   Td tx 0    relative: absorb `pending`
            #   Tm .. x y  absolute: if it re-anchors the SAME baseline mid-line
            #              (this producer does that) slide it, or it snaps back to
            #              the bold position and opens a gap
            #   Td tx ty   line return: hand `off` back so the next line stays put
            # After the option's last run nothing is absorbed - only `off` is
            # returned - so text that is not part of the answer never moves.
            off = pending = 0.0
            for n, (i, f, t, tc, tw) in enumerate(body):
                last = n == len(body) - 1
                if f in b2r:
                    o = ops[i]
                    nm = str(o.operator)
                    pieces = respell(o, f, b2r[f], fi, W)
                    if pieces is None:
                        log.append(f"    !! ex {ex}: {t.strip()[:30]!r} has a "
                                   f"letter the regular face lacks - left bold")
                    else:
                        sz = float(size_at(ops, i))
                        pending += (sum(advance(q.operands, str(q.operator), pf,
                                                W, fi, tc, tw, sz)
                                        for pf, q in pieces)
                                    - advance(o.operands, nm, f, W, fi, tc, tw, sz))
                        wrap[i] = (pieces, size_at(ops, i), f)
                take = 0.0 if last else pending
                end = body[n + 1][0] if not last else len(ops)
                stop = end
                # Older producers and PDF editors wrap every fragment in its
                # own BT/ET, so the operator re-anchoring the next fragment
                # comes after an ET and a BT. BT only resets the matrices to
                # the identity, so the scan carries on through them, and a Td
                # straight after a BT is then as absolute as a Tm.
                # An absolute anchor moves only its own fragment, so every one
                # on this line up to the next body run has to slide - the
                # whitespace fragments options() drops sit in between.
                fresh = False
                for x in range(i + 1, end):
                    nm = str(ops[x].operator)
                    if nm == "ET":
                        continue
                    if nm == "BT":
                        fresh = True
                        continue
                    if nm in ("TD", "Td") and not fresh:
                        tx, ty = float(ops[x].operands[0]), float(ops[x].operands[1])
                        if abs(ty) > 1e-9:                  # line return
                            retd[x] = retd.get(x, tx) - off
                            off = 0.0
                        elif last:                          # same line, past the
                            retd[x] = retd.get(x, tx) - off  # answer: give it all
                            off = 0.0                        # back, absorb nothing
                        else:                               # same line, absorb
                            retd[x] = retd.get(x, tx) + take
                            off += take
                        pending = 0.0
                        stop = x
                        break
                    if nm in ("Tm", "TD", "Td"):
                        if nm == "Tm":
                            a, e, fy = (float(ops[x].operands[0]), float(ops[x].operands[4]),
                                        float(ops[x].operands[5]))
                        else:
                            a, e, fy = 1.0, float(ops[x].operands[0]), float(ops[x].operands[1])
                        shifted = retm if nm == "Tm" else retd
                        fresh = False
                        pending = 0.0
                        stop = x
                        # RISE, not an exact match: a superscript ("5 cm²") is
                        # re-anchored a few points up and still on this line.
                        if abs(fy - pos[i][1]) < RISE and not last:
                            off += take
                            take = 0.0
                            shifted[x] = shifted.get(x, e) + off * a
                            continue
                        off = 0.0
                        break

                # The scan above stops at the operator that absorbs `pending`. If
                # the line return is a LATER operator in the same window it still
                # has to hand `off` back, or the option's next line keeps the whole
                # narrowing of this one. It hides there whenever a run sits between
                # the two: `options()` drops whitespace-only runs, and the space
                # that ends a line is exactly that, so its line return is invisible
                # to the scan above. A same-line move in between is already
                # relative to a corrected line matrix and is left alone.
                for x in range(stop + 1, end) if off else ():
                    nm = str(ops[x].operator)
                    if nm in ("TD", "Td"):
                        tx, ty = float(ops[x].operands[0]), float(ops[x].operands[1])
                        if abs(ty) > 1e-9:
                            retd[x] = retd.get(x, tx) - off
                            off = 0.0
                            break
                    elif nm in ("Tm", "BT", "ET"):
                        break

    # Word-formation gap-fill: no options anywhere in the exercise, and a
    # capitalised prompt like "(RELIEVE)" in its text. The bold word is swapped
    # for GAP, padded with TJ kerns so the replacement occupies exactly the
    # width the word did - the paragraph is justified, so keeping the advance
    # identical leaves the rest of the line, and every line after it, untouched.
    with_opts = {exnum.get(body[0][0]) for _, body in opts_list}
    byex = {}
    for r in runs:
        byex.setdefault(exnum[r[0]], []).append(r)
    for ex, rs in byex.items():
        if ex is None or ex in with_opts:
            continue
        if not CUE.search("".join(r[2] for r in rs)):
            continue
        for i, f, t, tc, tw in rs:
            if f not in b2r or not t.strip() or EXNUM.match(t.strip()):
                continue
            reg = b2r[f]
            gb = gap_bytes(fi, reg)
            if gb is None:
                log.append(f"    ?? ex {ex}: no underscore glyph in {reg} - skipped")
                continue
            o = ops[i]
            code = (int.from_bytes(gb[:2], "big") if fi[reg]["two"] else gb[0])
            size = size_at(ops, i)
            sz = float(size)
            old_w = advance(o.operands, str(o.operator), f, W, fi, tc, tw, sz)
            new_w = len(GAP) * (W[reg].get(code, W[reg]["__default__"]) / 1000.0
                                * sz + tc)
            # Never tighten: if the blank is the wider of the two, pad nothing
            # and let the line grow rather than let glyphs collide. `pad` is in
            # text space; the TJ kern that applies it is in 1/1000 of the size.
            pad = max(0.0, (old_w - new_w) / 2.0)
            subst[i] = (reg, size, f, gb, pad / sz)
            # With pad > 0 the blank is exactly as wide as the word was and
            # nothing else on the page moves. A word shorter than the blank
            # cannot be padded, so push the rest of that line along and hand
            # the shift back at the line return, as the bold pass does.
            grow, absorbed = new_w + 2 * pad - old_w, 0.0
            for x in range(i + 1, len(ops)) if abs(grow) > 1e-9 else ():
                nm = str(ops[x].operator)
                if nm in ("TD", "Td"):
                    tx, ty = float(ops[x].operands[0]), float(ops[x].operands[1])
                    if abs(ty) < 1e-9:
                        if not absorbed:
                            retd[x] = retd.get(x, tx) + grow
                            absorbed = grow
                    else:
                        if absorbed:
                            retd[x] = retd.get(x, tx) - absorbed
                        break
                elif nm in ("Tm", "BT", "ET"):
                    break
            marks.append(("gap", ex, t.strip(), "", None))
            log.append(f"    gap   ex {str(ex):>3}  {t.strip()!r} -> {GAP!r}"
                       f"  (pad {pad:.4f} each side, grow {grow:+.4f})")

    for lbl, fr in answer_frames(ops, fpage, float(page.MediaBox[3])):
        x0, y0, x1, y1 = fr["box"]
        ex = exnum.get(max((i for i in exnum if i < min(fr["idx"])), default=None))
        marks.append(("frame", ex, lbl, "", None))
        log.append(f"    frame ex {str(ex):>3}  {lbl} box=({x0:.1f},{y0:.1f},{x1:.1f},{y1:.1f})")
        for i in fr["idx"]:
            drop.add(i)
            for x in range(i + 1, len(ops)):   # the `f` that paints it
                if str(ops[x].operator) == "f":
                    drop.add(x)
                    break
                if str(ops[x].operator) != "re":
                    break

    if not (wrap or retd or retm or drop or subst):
        return None, 0, 0

    out = []
    for i, o in enumerate(ops):
        if i in drop:
            continue
        if i in retd:
            out.append(pikepdf.ContentStreamInstruction(
                [num(retd[i]), o.operands[1]], pikepdf.Operator(str(o.operator))))
        elif i in retm:
            ops_ = list(o.operands)
            ops_[4] = num(retm[i])
            out.append(pikepdf.ContentStreamInstruction(ops_, pikepdf.Operator("Tm")))
        elif i in subst:
            reg, size, old_f, gb, pad = subst[i]
            out.append(pikepdf.ContentStreamInstruction(
                [pikepdf.Name(reg), size], pikepdf.Operator("Tf")))
            out.append(pikepdf.ContentStreamInstruction(
                [pikepdf.Array([num(-pad * 1000), pikepdf.String(gb),
                                num(-pad * 1000)])], pikepdf.Operator("TJ")))
            out.append(pikepdf.ContentStreamInstruction(
                [pikepdf.Name(old_f), size], pikepdf.Operator("Tf")))
        elif i in wrap:
            pieces, size, old_f = wrap[i]
            for face, q in pieces:
                out.append(pikepdf.ContentStreamInstruction(
                    [pikepdf.Name(face), size], pikepdf.Operator("Tf")))
                out.append(q)
            out.append(pikepdf.ContentStreamInstruction(
                [pikepdf.Name(old_f), size], pikepdf.Operator("Tf")))
        else:
            out.append(o)
    n = lambda k: sum(1 for m in marks if m[0] == k)
    return out, n("bold"), n("frame"), marks, n("gap")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true",
                    help="write the output file (default: report only)")
    ap.add_argument("--src", default=SRC)
    ap.add_argument("--out", default=OUT)
    ap.add_argument("--total", type=int,
                    help="number of questions in the test; given, every exercise "
                         "from 1 to TOTAL must have been found. Omit to skip "
                         "that check.")
    args = ap.parse_args()

    pdf = pikepdf.open(args.src)
    doc = fitz.open(args.src)
    tot_b = tot_f = tot_g = 0
    allmarks = []
    for p in range(len(pdf.pages)):
        log = []
        res = process_page(pdf.pages[p], doc[p], log)
        if res[0] is None:
            continue
        ops, nb, nf, marks, ng = res
        tot_b += nb; tot_f += nf; tot_g += ng
        allmarks += [(p + 1,) + m for m in marks]
        print(f"page {p+1:2d}: bold={nb} frame={nf} gap={ng}")
        for line in log:
            print(line)
        if args.apply:
            pdf.pages[p].Contents = pdf.make_stream(pikepdf.unparse_content_stream(ops))

    print(f"\nTOTAL: bold={tot_b} frame={tot_f} gap={tot_g} sum={tot_b+tot_f+tot_g}")
    seen = {}
    for pg, kind, ex, lbl, _txt, sid in allmarks:
        seen.setdefault(ex, []).append((f"p{pg}:{lbl}:{kind}", sid))
    line = f"exercises covered: {len(seen)}"
    if args.total:
        missing = [n for n in range(1, args.total + 1) if str(n) not in seen]
        line += f" of {args.total}   missing: {missing}"
    else:
        line += "   (pass --total to check none were missed)"
    print(line)
    for k, v in seen.items():
        if len(v) > 1:
            labels = {x.split(":")[1] for x, _ in v}
            kinds = {x.split(":")[2] for x, _ in v}
            sets = {sid for _, sid in v if sid is not None}
            if len(labels) == 1:
                kind = "double-marked, consistent"      # bold AND framed
            elif len(sets) == len(v):
                kind = "two option sets"                # one answer per question
            elif kinds == {"bold"} and len(sets) == 1:
                kind = f"{len(v)} accepted answers"     # committee marked both
            else:
                kind = "CONFLICT"
            print(f"  ex {k}: {[x for x, _ in v]}  -> {kind}")
    if args.apply:
        pdf.save(args.out)
        print(f"\nwrote {args.out}")
