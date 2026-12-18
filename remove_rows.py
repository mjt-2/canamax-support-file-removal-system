"""
remove_rows.py - remove table rows from a PDF by editing the ORIGINAL page in place.

Nothing is re-drawn, re-fonted or re-built. The page's own drawing instructions are kept
byte-for-byte, except:
  1. the instruction blocks that draw the removed rows' text are deleted
  2. the y-position NUMBERS of things below the removed rows are reduced so they slide up
     (box borders that span the gap get only their bottom edge moved, so the box shrinks)
Fonts, text, sizes, bold, colours, page size, footer, metadata, other pages: untouched.

Before saving it proves this: every remaining word must have the same text, font, size,
bold/italic flags and colour as the original, at exactly the original x and the expected y.
If anything at all differs, nothing is saved.

Usage:
  python remove_rows.py list   input.pdf NS173105
  python remove_rows.py remove input.pdf output.pdf 1-11 1-12 1-13
"""
import re
import sys
import pymupdf


class RowRemovalError(Exception):
    """Something about the file isn't what we expect. Message is written for the end user."""


def check_source(doc):
    """Only files printed from Crystal Reports with 'Microsoft Print to PDF' are supported.
    Other PDF makers lay out text differently, so refuse early with a clear message."""
    producer = (doc.metadata or {}).get("producer", "")
    if "Microsoft: Print To PDF" not in producer:
        raise RowRemovalError(
            "This PDF was not made with \"Microsoft Print to PDF\".\n\n"
            "Please go back to Crystal Reports, choose Print, pick the printer "
            "\"Microsoft Print to PDF\", save the file, and try again with that new file.")

ROW_TOL = 2.0  # words whose tops are within 2pt are on the same row
NUM = r"-?\d+(?:\.\d+)?"


# ---------------- finding rows ----------------

def page_rows(page):
    rows = []
    for x0, y0, x1, y1, text, *_ in sorted(page.get_text("words"), key=lambda w: (w[1], w[0])):
        if rows and abs(rows[-1]["y0"] - y0) <= ROW_TOL:
            rows[-1]["words"].append(text)
            rows[-1]["xw"].append((x0, text))
            rows[-1]["y1"] = max(rows[-1]["y1"], y1)
        else:
            rows.append({"y0": y0, "y1": y1, "words": [text], "xw": [(x0, text)]})
    for i, r in enumerate(rows):
        r["text"], r["idx"] = " ".join(r["words"]), i
        # left-to-right reading order, for showing the row to a person
        r["display"] = " ".join(t for _, t in sorted(r["xw"]))
    return rows


def band_for(rows, i):
    """The strip a row owns: halfway into the gap above to halfway into the gap below."""
    r = rows[i]
    above = rows[i - 1]["y1"] if i > 0 else r["y0"] - 2
    below = rows[i + 1]["y0"] if i + 1 < len(rows) else r["y1"] + 2
    return ((above + r["y0"]) / 2, (r["y1"] + below) / 2)


def merge(bands):
    out = []
    for a, b in sorted(bands):
        if out and a <= out[-1][1] + 0.01:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def footer_top(rows, height):
    """Anything from the 'Page X of Y' line down stays pinned where it is."""
    tops = [r["y0"] - 4 for r in rows if re.search(r"Page \d+ of \d+", r["text"])]
    return min(tops) if tops else height


def pin_line(page, rows):
    """Where the 'stays put' zone at the bottom of the page starts.
    Normally that's just the footer. But when a box runs down into the footer (it continues on
    the next page), its bottom edge must stay exactly where it was too - so the pin line moves
    up to just under the last row of content. The rows inside still slide up; the box keeps its
    original outline and simply has blank space at the bottom, like any box at a page break.
    Returns (pin_y, box_continues)."""
    ft = footer_top(rows, page.rect.height)
    continues = any(d["rect"].y0 < ft - 4 and d["rect"].y1 >= ft - 0.5 for d in page.get_drawings())
    if not continues:
        return ft, False
    above = [r for r in rows if r["y1"] < ft]
    if not above:
        return ft, False
    return min(ft, above[-1]["y1"] + 1.0), True


# ---------------- the y-mapping ----------------

def make_ymap(bands, pinned_from, per_point=False):
    """Page-space y -> new y. Above a band: unchanged. Inside: collapsed to band top.
    Below: moved up by the total height removed above it. Footer: unchanged.
    ymap.free(y) is the same rule without the footer pin, for shapes that only reach
    into the footer (like a box border that continues onto the next page)."""
    def ymap(y):
        if y >= pinned_from:
            return y
        return free(y)

    def free(y):
        shift = 0.0
        for a, b in bands:
            if y >= b:
                shift += b - a
            elif y > a:
                return a - shift
        return y - shift
    ymap.free = free
    ymap.pinned_from = pinned_from
    # per_point: a box continues past the footer - each corner is judged on its own, so the
    # box's bottom edge stays put and its sides stretch to meet it (the original outline).
    ymap.per_point = per_point
    return ymap


# ---------------- editing the content stream ----------------

def fmt(v):
    return f"{v:.6f}"


def edit_stream(stream, ymap, bands, H):
    """Walk the page's drawing instructions line by line and edit only what's needed."""
    lines = stream.split("\n")

    # The page starts with one scaling instruction, e.g. "0.75 0 0 -0.75 0 792 cm".
    # It maps the stream's internal numbers to PDF points (y measured UP from the bottom).
    # We work in top-down page coords (y measured DOWN from the top), so: Y = H - (d*y + f)
    a, b, c, d, e, f = map(float, lines[0].split()[:6])
    if not (lines[0].rstrip().endswith("cm") and b == 0 and c == 0):
        raise RowRemovalError("This report has a layout the tool doesn't support yet. Nothing was changed. Please send the file to Manjot.")
    to_page = lambda y: H - (d * y + f)
    to_int = lambda Y: (H - Y - f) / d
    mapy = lambda y: to_int(ymap(to_page(y)))
    in_band = lambda Y: any(a_ <= Y < b_ for a_, b_ in bands)

    mapy_free = lambda y: to_int(ymap.free(to_page(y)))

    def is_path_line(line):
        toks = line.split()
        if toks and toks[-1] == "re":
            raise RowRemovalError("This report has a layout the tool doesn't support yet. Nothing was changed. Please send the file to Manjot.")
        return bool(toks) and toks[-1] in ("m", "l", "c") and all(re.fullmatch(NUM, t) for t in toks[:-1])

    def map_paths(seq):
        """Lines, boxes AND clipping frames are built from point lines ("x y m", "x y l",
        "x1 y1 x2 y2 x3 y3 c"). Each run of them is one shape, and a shape moves as ONE piece:
        it stays pinned only if it sits entirely in the footer. Otherwise a border that just
        touches the footer would get its top moved and its bottom pinned - and stretch."""
        out, run = [], []

        def flush():
            if not run:
                return
            ys = [to_page(float(v)) for l in run for v in l.split()[1:-1:2]]
            if ymap.per_point:
                fn = mapy
            else:
                fn = mapy if min(ys) >= ymap.pinned_from else mapy_free
            for l in run:
                toks = l.split()
                vals = list(map(float, toks[:-1]))
                new_vals = [fn(v) if k % 2 else v for k, v in enumerate(vals)]
                if any(abs(a - b) > 1e-9 for a, b in zip(vals, new_vals)):
                    l = " ".join(fmt(v) for v in new_vals) + " " + toks[-1]
                out.append(l)
            run.clear()

        for l in seq:
            if is_path_line(l):
                run.append(l)
            else:
                flush()
                out.append(l)
        flush()
        return out

    out, removed_blocks = [lines[0]], 0
    pending = []
    i = 1
    while i < len(lines):
        line = lines[i]
        if line.strip() == "q" and pending:
            out.extend(map_paths(pending)); pending.clear()

        # A text block looks like: q / rg / BT / Tr / Tf / Tm / TJ / ET / Q
        if line.strip() == "q":
            j = i + 1
            while j < len(lines) and lines[j].strip() != "Q":
                j += 1
            block = lines[i:j + 1]
            tm = [k for k, l in enumerate(block) if l.rstrip().endswith(" Tm")]
            is_text = any(l.strip() == "BT" for l in block)
            if is_text and len(tm) == 1:
                parts = block[tm[0]].split()
                baseline = to_page(float(parts[5]))
                if in_band(baseline):
                    removed_blocks += 1          # drop this whole text block
                    i = j + 1
                    continue
                parts[5] = fmt(mapy(float(parts[5])))
                if parts[5] != block[tm[0]].split()[5] or ymap(baseline) != baseline:
                    block[tm[0]] = " ".join(parts)
                # Some text sits inside its own clipping frame (q / frame / W* n / BT..ET / Q).
                # The frame has to move with the text, or the text slides out of it and vanishes.
                tm_line = block[tm[0]]
                block = map_paths(block)
                block[tm[0]] = tm_line
                out.extend(block)
                i = j + 1
                continue

        pending.append(line)
        i += 1
        # a non-path line (or the start of a q block) ends the current shape
        if not is_path_line(line):
            out.extend(map_paths(pending)); pending.clear()

    out.extend(map_paths(pending))
    return "\n".join(out), removed_blocks


# ---------------- verification ----------------

def spans(page):
    """Every text span with its exact styling and position."""
    res = []
    for blk in page.get_text("dict")["blocks"]:
        for ln in blk.get("lines", []):
            for s in ln["spans"]:
                if s["text"].strip():
                    res.append((s["text"], s["font"], round(s["size"], 3), s["flags"],
                                s["color"], round(s["origin"][0], 2), round(s["origin"][1], 2)))
    return sorted(res, key=lambda t: (t[6], t[5]))


def verify(src_page, new_page, bands, ymap):
    errs = []
    in_band = lambda Y: any(a <= Y < b for a, b in bands)
    expected = sorted(
        [(t, fnt, sz, fl, col, x, round(ymap(y), 2))
         for (t, fnt, sz, fl, col, x, y) in spans(src_page) if not in_band(y)],
        key=lambda t: (t[6], t[5]))
    got = spans(new_page)
    if len(expected) != len(got):
        errs.append(f"span count: expected {len(expected)}, got {len(got)}")
    for e, g in zip(expected, got):
        if e[:6] != g[:6] or abs(e[6] - g[6]) > 0.02:
            errs.append(f"mismatch:\n   expected {e}\n   got      {g}")
            break
    if src_page.rect != new_page.rect:
        errs.append("page size changed")

    # Lines, boxes and frames: every corner point must sit exactly where the shift rule puts it.
    def shapes(page, fmap=None):
        out = []
        for d in page.get_drawings():
            if fmap is None:
                f = lambda y: y
            elif fmap.per_point:
                f = fmap
            else:   # same one-piece rule as the edit: pinned only if entirely in the footer
                f = fmap if d["rect"].y0 >= fmap.pinned_from - 0.01 else fmap.free
            pts = []
            for it in d["items"]:
                for v in it[1:]:
                    if isinstance(v, pymupdf.Rect):
                        pts += [(v.x0, f(v.y0)), (v.x1, f(v.y1))]
                    elif isinstance(v, pymupdf.Point):
                        pts.append((v.x, f(v.y)))
            out.append(tuple(sorted((round(x, 1), round(y, 1)) for x, y in pts)))
        return sorted(out)
    exp_shapes, got_shapes = shapes(src_page, ymap), shapes(new_page)
    if exp_shapes != got_shapes:
        errs.append(f"lines/boxes differ (expected {len(exp_shapes)} shapes, got {len(got_shapes)})")

    errs += visual_check(src_page, new_page, bands, ymap)
    return errs


def visual_check(src_page, new_page, bands, ymap, zoom=3, tol=64):
    """Independent of the rules above: draw both pages as images and compare them.
      - every strip between cuts must look the same as the original, just moved up
      - the gap that opens above the footer must be blank paper
      - the footer must look exactly the same
    Differences smaller than `tol` (out of 255) are ignored: that's anti-aliasing noise
    on edges, not anything a person could see. Plain Python, no numpy, so the .exe stays simple:
    identical pixel rows are compared as whole byte strings (fast), and only rows that differ
    get looked at pixel by pixel."""
    import math

    def rows_of(page):
        pm = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), colorspace=pymupdf.csGRAY, alpha=False)
        w, data = pm.stride, pm.samples
        return [data[k * w:(k + 1) * w] for k in range(pm.height)]

    def rows_match(ra, rb):
        return ra == rb or all(abs(a - b) <= tol for a, b in zip(ra, rb))

    A, B = rows_of(src_page), rows_of(new_page)
    pin = ymap.pinned_from
    edges = [0.0] + [v for b in bands for v in b] + [pin]
    errs = []
    total_shift = 0.0
    for top, bottom in zip(edges[0::2], edges[1::2]):
        shift = top - ymap.free(top) if top > 0 else 0.0
        total_shift = shift
        px = shift * zoom
        if abs(px - round(px)) > 0.01:
            continue   # can't line pixels up exactly for this strip; the other checks still apply
        px = int(round(px))
        y0, y1 = math.ceil(top * zoom) + 2, int(bottom * zoom) - 2
        for y in range(y0, y1):
            if not rows_match(A[y], B[y - px]):
                errs.append(f"picture differs between y={top:.0f} and y={bottom:.0f}")
                break
    # the opened gap above the footer: blank paper - or, when a box continues onto the next
    # page, exactly the box's own blank bottom (just its two side borders), like the original
    g0, g1 = int((pin - total_shift) * zoom) + 2, int(pin * zoom) - 2
    if ymap.per_point:
        ref = A[int(pin * zoom) - 2]
        if any(not rows_match(B[y], ref) for y in range(max(g0, 0), g1)):
            errs.append("the box bottom doesn't match the original")
    elif any(min(B[y]) < 255 - tol for y in range(max(g0, 0), g1)):
        errs.append("something is drawn in the gap above the footer")
    f0 = int(pin * zoom) + 2
    if any(not rows_match(A[y], B[y]) for y in range(f0, min(len(A), len(B)))):
        errs.append("footer looks different")
    return errs

# ---------------- main ----------------

def list_rows(src_path, needle):
    """Rows containing `needle` as [(id, page_number, text)]."""
    doc = pymupdf.open(src_path)
    check_source(doc)
    out = []
    for pno, page in enumerate(doc):
        for r in page_rows(page):
            if needle.lower() in r["text"].lower():
                out.append((f"{pno+1}-{r['idx']}", pno + 1, r["display"]))
    return out


def remove_rows(src_path, out_path, ids):
    doc = pymupdf.open(src_path)
    check_source(doc)
    orig = pymupdf.open(src_path)   # untouched copy to compare against
    wanted = {}
    for rid in ids:
        p, r = (int(x) for x in rid.split("-"))
        wanted.setdefault(p - 1, []).append(r)

    errs, removed_text = [], []
    for pno, idxs in wanted.items():
        page = doc[pno]
        rows = page_rows(page)
        removed_text += [rows[i]["text"] for i in idxs]
        bands = merge(band_for(rows, i) for i in idxs)
        pin, continues = pin_line(page, rows)
        ymap = make_ymap(bands, pin, per_point=continues)

        xrefs = page.get_contents()
        if len(xrefs) != 1:
            raise RowRemovalError("This report has a layout the tool doesn't support yet. Nothing was changed. Please send the file to Manjot.")
        stream = doc.xref_stream(xrefs[0]).decode("latin1")
        new_stream, n = edit_stream(stream, ymap, bands, page.rect.height)
        doc.update_stream(xrefs[0], new_stream.encode("latin1"), compress=True)

        errs += [f"page {pno+1}: {e}" for e in verify(orig[pno], doc[pno], bands, ymap)]
        print(f"page {pno+1}: removed {n} text blocks for {len(idxs)} rows")

    # Removed rows must not be findable anywhere
    remaining = {r["text"] for p in doc for r in page_rows(p)}
    errs += [f"still present: {t}" for t in removed_text if t in remaining]
    # Untouched pages must be byte-identical
    for pno in range(len(doc)):
        if pno not in wanted:
            for x in doc[pno].get_contents():
                if doc.xref_stream(x) != orig.xref_stream(x):
                    errs.append(f"page {pno+1} changed but shouldn't have")
    if errs:
        raise RowRemovalError("The safety check found a problem, so NOTHING was saved. "
                              "Please send the original file to Manjot.\n\nDetails:\n" + "\n".join(errs))

    # Full (non-incremental) save: the old content stream is NOT kept anywhere in the file.
    doc.save(out_path, garbage=1)
    print(f"Verified and saved {out_path}")
    return out_path


if __name__ == "__main__":
    if sys.argv[1] == "list":
        for rid, _, text in list_rows(sys.argv[2], sys.argv[3]):
            print(f"[{rid}]  {text}")
    elif sys.argv[1] == "remove":
        remove_rows(sys.argv[2], sys.argv[3], sys.argv[4:])
