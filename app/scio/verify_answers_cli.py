# -*- coding: utf-8 -*-
"""Verify the stripped PDF: (1) every text span is unchanged except the answers,
(2) no bold text remains on any option line, (3) no answer frames remain."""
import fitz, pikepdf, io, os, sys, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strip_answers import frames, LABEL
# strip_answers already rebound sys.stdout to a utf-8 wrapper; replacing it
# again would finalise that wrapper and close the underlying buffer.

A = sys.argv[1] if len(sys.argv) > 1 else "OSP_NSZ_2025_2026_T5_A.pdf"
B = sys.argv[2] if len(sys.argv) > 2 else "OSP_NSZ_2025_2026_T5_A_bezOdpovedi.pdf"
print(f"{A}  ->  {B}")

a, b = fitz.open(A), fitz.open(B)


def spans(doc, p):
    out = []
    for blk in doc[p].get_text("dict")["blocks"]:
        if blk["type"] != 0:
            continue
        for l in blk["lines"]:
            for s in l["spans"]:
                if s["text"].strip():
                    out.append((round(s["bbox"][0], 2), round(s["bbox"][1], 2),
                                round(s["bbox"][2], 2), s["font"], s["text"]))
    return out


print("=== 1. text integrity (same characters at the same places) ===")
bad = 0
for p in range(a.page_count):
    ta = a[p].get_text("words")
    tb = b[p].get_text("words")
    wa = [(round(w[0], 1), round(w[1], 1), w[4]) for w in ta]
    wb = [(round(w[0], 1), round(w[1], 1), w[4]) for w in tb]
    if wa != wb:
        sa_, sb_ = set(wa), set(wb)
        only_a, only_b = sorted(sa_ - sb_), sorted(sb_ - sa_)
        # a word whose glyphs narrowed keeps its x0 but the words after it on
        # the same line shift left, so compare by (y, text) as well
        ka = sorted((y, t) for x, y, t in wa)
        kb = sorted((y, t) for x, y, t in wb)
        ea = [d for d in ka if d not in kb]
        eb = [d for d in kb if d not in ka]
        # A word-formation answer is replaced by a blank rather than unbolded,
        # so the text legitimately changes there: one "______" per removed word
        # on the same baseline, plus any punctuation the gap split off from it.
        blanks = sorted(y for y, t in eb if set(t) == {"_"})
        rest = [t for _, t in eb if set(t) != {"_"}]
        if (ka != kb and blanks and blanks == sorted(y for y, _ in ea)
                and all(not t.strip("(),.;:") for t in rest)):
            print(f"  page {p+1}: {len(blanks)} answer word(s) replaced by a blank")
        elif ka != kb:
            bad += 1
            print(f"  page {p+1}: TEXT DIFFERS")
            for w in ea[:5]:
                print(f"      only in original: {w}")
            for w in eb[:5]:
                print(f"      only in output:   {w}")
        else:
            moved = [t for t in only_a]
            print(f"  page {p+1}: same text, {len(moved)} word(s) shifted "
                  f"(expected where an answer narrowed)")
print(f"  pages with differing text: {bad}")

print("\n=== 2. bold text remaining on option lines ===")
left = 0
for p in range(b.page_count):
    sp = spans(b, p)
    labels = [s for s in sp if LABEL.fullmatch(s[4].strip())]
    for lab in labels:
        for s in sp:
            if s is lab or "Bold" not in s[3]:
                continue
            # other option labels share the line in horizontal layouts and are
            # bold on every option, so they are not leftover answer text
            # ...nor an exercise number in the adjacent column, which can share
            # a baseline with an option label in the two-column layout
            if LABEL.fullmatch(s[4].strip()) or re.fullmatch(r"\d{1,2}\.", s[4].strip()):
                continue
            if abs(s[1] - lab[1]) < 1.5 and s[0] > lab[2] - 0.5:
                left += 1
                print(f"  page {p+1}: bold after {lab[4].strip()} -> {s[3]} {s[4][:50]!r}")
print(f"  leftover bold on option lines: {left}")

print("\n=== 3. answer frames remaining ===")
pdf = pikepdf.open(B)
rem = 0
for p in range(len(pdf.pages)):
    ops = list(pikepdf.parse_content_stream(pdf.pages[p]))
    h = float(pdf.pages[p].MediaBox[3])
    for fr in frames(ops):
        if fr["col"] != 0:
            continue
        x0, y0, x1, y1 = fr["box"]
        txt = b[p].get_text("text", clip=fitz.Rect(x0, h - y1, x1, h - y0))
        if len(LABEL.findall(txt)) == 1:
            rem += 1
            print(f"  page {p+1}: frame still present at {fr['box']}")
print(f"  answer frames remaining: {rem}")

print("\n=== 4. rendered-pixel diff (where the pages actually differ) ===")
ZOOM = 2.0
# fresh handles: rendering pages that have already been walked for text in the
# sections above yields spurious differences over image-heavy pages
ra_, rb_ = fitz.open(A), fitz.open(B)
for p in range(ra_.page_count):
    pa = ra_[p].get_pixmap(matrix=fitz.Matrix(ZOOM, ZOOM), colorspace=fitz.csGRAY)
    pb = rb_[p].get_pixmap(matrix=fitz.Matrix(ZOOM, ZOOM), colorspace=fitz.csGRAY)
    # copy out of the pixmaps: `samples` can be a view onto buffers that are
    # recycled as the loop advances
    da, db = bytes(pa.samples), bytes(pb.samples)
    if da == db:
        continue
    w, h, st = pa.width, pa.height, pa.stride
    rows = {}
    for y in range(h):
        ra, rb = da[y * st:y * st + w], db[y * st:y * st + w]
        if ra == rb:
            continue
        xs = [x for x in range(w) if ra[x] != rb[x]]
        rows[y] = [min(xs), max(xs)]
    ys = sorted(rows)
    # cluster changed rows into bands
    bands, cur = [], [ys[0], ys[0]]
    for y in ys[1:]:
        if y - cur[1] <= 6:
            cur[1] = y
        else:
            bands.append(cur); cur = [y, y]
    bands.append(cur)
    print(f"  page {p+1}: {len(bands)} changed region(s)")
    for y0, y1 in bands:
        x0 = min(rows[y][0] for y in range(y0, y1 + 1) if y in rows)
        x1 = max(rows[y][1] for y in range(y0, y1 + 1) if y in rows)
        r = fitz.Rect(x0 / ZOOM, y0 / ZOOM, x1 / ZOOM + 1, y1 / ZOOM + 1)
        txt = b[p].get_text("text", clip=r).strip().replace("\n", " ")[:60]
        print(f"      y {y0/ZOOM:6.1f}-{y1/ZOOM:6.1f}  x {x0/ZOOM:6.1f}-{x1/ZOOM:6.1f}  {txt!r}")

print("\n=== 5. page/image integrity ===")
print(f"  pages: {a.page_count} -> {b.page_count}")
for p in range(a.page_count):
    ia, ib = len(a[p].get_images()), len(b[p].get_images())
    if ia != ib:
        print(f"  page {p+1}: image count {ia} -> {ib}")
print("  image counts match" if all(len(a[p].get_images()) == len(b[p].get_images())
                                    for p in range(a.page_count)) else "  MISMATCH")
