#!/usr/bin/env python3
r"""Consistency checker for the Optimization Constants repository (README.md and constants/*.md).

It catches the defects that CONTRIBUTING.md describes and that have needed manual fixes after merges:

  E1  README row links a constants/ page that does not exist
  E2  duplicated README rows (same constant id or same page)
  E3  constant page without a "## References" heading
  E4  an unresolved merge-conflict marker left in a tracked Markdown file
  W1  README bound value with no matching number on the constant's page (stale README cell or a typo).
      The sign is part of the value. Rounding in the last digit is allowed, and numbers given only
      as fractions or closed forms are skipped.
  W6  a constant page records a strictly better bound than the README shows, so a new row
      landed on the page without its index cell. Conditional and withdrawn rows are
      skipped: the README deliberately carries the unconditional value (see 81a)
  W7  the unasterisked half of a README bound cell is worse than the best unasterisked row on
      the page, so a branch older than an asterisk change has reverted it. W6 does not see
      this: the best bound is still shown, in the asterisked half
  W8  the unasterisked (certified) half of a README bound cell is stronger than every
      unasterisked row on the page (or the table has no unasterisked row), so an asterisked
      or withdrawn row is being presented as certified (MAINTENANCE defect #9)
  W13 a lower bound decreases or an upper bound increases within one table.
      Triage reports new reversals. Use --check-order to include historical ones.
  W15 a progress.md entry dated later than the entry above it (the list is newest first).
      The date read is the first "D Mon YYYY" in the entry outside link targets, which is
      the event date by convention but can be a cited preprint's. Triage reports entries a
      branch adds out of order; --check-order lists the historical ones too.
  W10 a README label that has lost step with its variant family (bare when siblings
      exist, or lettered when it is the sole variant)
  W11 a reference entry placed outside "## References" (e.g. under "## Contribution notes")
  W12 a bound row or a progress entry cites a reference key missing from the constant page
  W14 a bound cell or a progress entry whose math will render as literal text: an unclosed
      inline "$", or a LaTeX macro sitting outside math altogether. Checked before the value
      is used, because W6 and W7 will otherwise read a number out of a broken row
  W5  a README bound recorded as certified whose row on the page still carries the asterisk,
      or an asterisked README bound whose page row does not. The marker means the same thing
      in both places, so they have to agree (CONTRIBUTING, the asterisk rule)
  W2  "_" or "*" inside inline $...$ that kramdown will pair into emphasis, breaking the math
      (CONTRIBUTING, "Rendering")
  W3  a block whose every line has a bare "|", where a "|" sits inside inline math. kramdown renders the
      block as a table (CONTRIBUTING: use \lvert, \rvert)
  E5  a control character inside a line of a constant page (a mangled escape: "\r" in "\rvert" or "\a" in
      "\approx" written out as a carriage return or a bell)
  E6  a reference key defined twice under "## References" (a stale branch merged after the page moved on)
  E7  a table row repeated with the same reference and the same description (same cause)
  E8  a "Recent progress" entry repeated verbatim (same cause; one sat in the list
      twice from September until it was spotted by sorting the section). The list lived in
      README.md until 14 Dec 2026 and now lives in progress.md; both files are read, so a
      stray entry left behind in the README is still caught
  E9  progress.md is missing
  E10 a block of bound-table rows with no header separator: a row cut off from its table by a
      blank line (or stranded in another section). kramdown starts a new header-less table there,
      while the checks here still read its numbers (#1664, and #1681/#1686 on 30 Dec 2026)
  W4  a bold bullet heading ("- **Name.**") repeated within one section (same cause)
  I1  constants/ page not linked from the README (often intentional while a number is assigned)
  I2  a README cell half that W1, W6 and W7 cannot check, because it is a closed form rather
      than a plain decimal ("$1/\\binom{252}{6}$"). Not a defect: a note saying which cells
      must be compared with the page by eye, since a stale one of these is invisible here

Every check here reads structure: a table, a marker, a link, a number. That is
what makes a clean run mean something, and it is why W9 is no longer in this
list. W9 read the English in a Comments cell -- an unasterisked row whose own
comment still called the result unverified -- and catching that means a regex
that grows an alternative every time somebody words a comment differently. It
now lives in scripts/audit_prose.py, advisory and run alongside the rounding
audit. The bound-reading itself is in scripts/bounds.py, shared with triage.py
so that the gate and the review pass cannot disagree about what a cell says.

W2 and W3 follow how kramdown actually parses the pages (GFM input, as on GitHub Pages). W2 was checked
against every historical version of every page in this repository: it finds all 27 lines that ever rendered
with broken inline math. It also flags 2 more lines that kramdown really does break but a naive check
misses, and nothing else.

Usage:  python3 scripts/check_pages.py [--check-order] [repo_root]
Exit status is 1 if any E-level problem is found. Pure Python 3 standard library.
"""
import argparse
import datetime
import math
import os
import re
import sys
import unicodedata
from collections import Counter
from decimal import Decimal, localcontext

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bounds import (  # noqa: E402  (what a cell says; this file decides whether it is wrong)
    CALC_PREC, HAS_ELLIPSIS, NUM, best_row, bound_cells, cell_values, is_infinity_bound,
    bound_table_sections, is_excluded_row, parse_bound_with_tol,
    norm_sym, number_matches, parse_readme_cell_halves, scan_page_bounds, starred, sym_lhs,
    with_outer_pipes,
)


def _is_ws(c):
    return c is None or c.isspace()


def _is_punct(c):
    if c is None:
        return False
    return unicodedata.category(c).startswith("P") or unicodedata.category(c).startswith("S")


def math_mask(line):
    """Boolean per character: True inside a single-$ inline math span. $$...$$ spans are left alone,
    because kramdown handles them itself."""
    mask = [False] * len(line)
    i, n = 0, len(line)
    while i < n:
        if line[i] == "\\":
            i += 2
            continue
        if line.startswith("$$", i):
            j = line.find("$$", i + 2)
            if j < 0:
                break
            for k in range(i, j + 2):
                mask[k] = None  # display math: kramdown parses it, so emphasis never applies
            i = j + 2
            continue
        if line[i] == "$":
            j = i + 1
            while j < n and not (line[j] == "$" and line[j - 1] != "\\"):
                j += 1
            if j >= n:
                break
            for k in range(i + 1, j):
                mask[k] = True
            i = j + 1
            continue
        i += 1
    return mask


def code_mask(line):
    """True inside `code` spans, where emphasis is not parsed."""
    mask = [False] * len(line)
    i, n = 0, len(line)
    while i < n:
        if line[i] == "`":
            j = line.find("`", i + 1)
            if j < 0:
                break
            for k in range(i, j + 1):
                mask[k] = True
            i = j + 1
            continue
        i += 1
    return mask


def broken_emphasis(line):
    """Return a list of (char, open_index, close_index) emphasis pairs that touch inline math."""
    mm, cm = math_mask(line), code_mask(line)
    n = len(line)
    runs = []  # (char, start, length, can_open, can_close)
    i = 0
    while i < n:
        c = line[i]
        if c == "\\":
            i += 2
            continue
        if c in "*_" and not cm[i] and mm[i] is not None:
            j = i
            while j < n and line[j] == c:
                j += 1
            before = line[i - 1] if i > 0 else None
            after = line[j] if j < n else None
            lf = not _is_ws(after) and (not _is_punct(after) or _is_ws(before) or _is_punct(before))
            rf = not _is_ws(before) and (not _is_punct(before) or _is_ws(after) or _is_punct(after))
            if c == "*":
                can_open, can_close = lf, rf
            else:
                can_open = lf and (not rf or _is_punct(before))
                can_close = rf and (not lf or _is_punct(after))
            runs.append([c, i, j - i, can_open, can_close])
            i = j
            continue
        i += 1
    # kramdown pairing: scan left to right; an unused opener takes the FIRST later closer of the same character.
    pairs, used, k = [], set(), 0
    while k < len(runs):
        c, start, length, can_open, can_close = runs[k]
        if can_open and k not in used:
            for m in range(k + 1, len(runs)):
                if runs[m][0] == c and runs[m][4] and m not in used:
                    pairs.append((c, start, runs[m][1]))
                    used.update({k, m})
                    k = m
                    break
        k += 1
    return [(c, a, b) for (c, a, b) in pairs if mm[a] or mm[b]]


def broken_line(line):
    """Table rows are split into cells first (kramdown parses each cell separately)."""
    if line.lstrip().startswith("|"):
        cells, cur, i = [], "", 0
        while i < len(line):
            if line[i] == "\\" and i + 1 < len(line):
                cur += line[i:i + 2]
                i += 2
                continue
            if line[i] == "|":
                cells.append(cur)
                cur = ""
            else:
                cur += line[i]
            i += 1
        cells.append(cur)
        return [b for cell in cells for b in broken_emphasis(cell)]
    return broken_emphasis(line)


ROW = re.compile(r"^\|\s*\[([^\]]+)\]\((?:https://teorth\.github\.io/optimizationproblems/)?constants/([\w-]+)\.html\)\s*\|(.*)$")


LIST = re.compile(r"^\s*(?:[-*+]|\d+\.)\s")


def bare_pipe_in_math(line):
    mm = math_mask(line)
    return any(c == "|" and mm[k] and (k == 0 or line[k - 1] != "\\") for k, c in enumerate(line))


def has_bare_pipe(line):
    cm = code_mask(line)
    return any(c == "|" and not cm[k] and (k == 0 or line[k - 1] != "\\") for k, c in enumerate(line))


CONFLICT = re.compile(r"^(<{7}|={7}|>{7})(\s|$)")


def conflict_markers(path, rel):
    """Unresolved merge-conflict markers. Cheap, and they have reached main."""
    out = []
    for ln, line in enumerate(open(path, encoding="utf-8").read().split("\n"), 1):
        if CONFLICT.match(line):
            out.append(("E4", f"{rel}:{ln}", f"merge-conflict marker {line.strip()[:9]!r}"))
    return out


REFKEY = re.compile(r"^- \[([^\]]+)\]")
_REF_ANY = re.compile(r'^\s*-\s*(?:<a id="[^"]+"></a>\s*)?\*{0,2}\[([^\]]+)\]\*{0,2}(?!\s*:)(?:\s|$)')
BULLET = re.compile(r"^- \*\*([^*]+)\*\*")


def control_damage(path, rel):
    """E5: characters that should never appear in the source, on any page.

    Three classes, each the residue of a script rather than of anything a
    contributor typed:

      * a C0 control inside a line, left by a backslash escape written with
        one backslash too few, so that an intended rvert macro collapses into
        a carriage return followed by "vert";
      * a C1 control (U+0080-U+009F), which no text here legitimately
        contains, and which appears when UTF-8 bytes are decoded as Latin-1:
        an en dash arrives as U+00E2 U+0080 U+0093;
      * U+FFFD, meaning a decode has already lost the original byte.

    Read without newline translation, since universal newlines would split a
    stray carriage return into two lines and hide it.

    All three were introduced here by maintenance scripts, passed every other
    check, and would have rendered as visible mojibake on the site. README.md
    was not scanned for any of them until now, which is where they landed.
    """
    out = []
    raw = open(path, encoding="utf-8", newline="").read()
    for ln, line in enumerate(raw.split("\n"), 1):
        body = line[:-1] if line.endswith("\r") else line
        for c in body:
            o = ord(c)
            if o < 0x20 and c != "\t":
                why = "a backslash escape with one backslash too few?"
            elif 0x80 <= o <= 0x9F:
                why = "UTF-8 bytes decoded as Latin-1?"
            elif o == 0xFFFD:
                why = "a decode has already lost the original byte"
            else:
                continue
            out.append(("E5", f"{rel}:{ln}",
                        f"character U+{o:04X} inside the line ({why})"))
            break
    return out


_TABLE_SEP = re.compile(r"^\|?\s*:?-{3,}")


def orphaned_rows(lines, rel):
    """E10: a run of "| a | b | c |" lines, outside display math, with no "| --- |" separator line in it.
    A blank line ends a kramdown table, so a bound row appended after one renders as a separate,
    header-less table; this file would still read the number out of it, so nothing else sees it."""
    out, display, i = [], False, 0
    while i < len(lines):
        st = lines[i].strip()
        if st.startswith("$$") and st.count("$$") == 1:
            display = not display
        if display or not st.startswith("|"):
            i += 1
            continue
        j = i
        while j < len(lines) and lines[j].strip().startswith("|"):
            j += 1
        block = [b.strip() for b in lines[i:j]]
        if block[0].count("|") >= 4 and not any(_TABLE_SEP.match(b) for b in block):
            out.append(("E10", f"{rel}:{i + 1}", f"{len(block)} table row(s) with no header separator: a row cut off from its table by a blank line"))
        i = j
    return out


def page_damage(path, rel):
    """Damage a merge or a script can leave in a page: a control character inside a line (read without newline
    translation, since universal newlines would split a stray carriage return into two lines), a reference key
    defined twice under "## References", a reference entry placed outside "## References", a table row
    repeated with the same reference and description, and a bold bullet heading repeated within one section."""
    out = control_damage(path, rel)
    raw = open(path, encoding="utf-8", newline="").read()
    section, refs, all_ref_keys, outside_refs, rows, bullets = "", {}, set(), [], {}, {}
    seen_refs = False
    for ln, line in enumerate(raw.replace("\r\n", "\n").split("\n"), 1):
        st = line.strip()
        if line.startswith("#"):
            section, rows, bullets = st, {}, {}
            if re.match(r"^##\s+References\s*$", section):
                seen_refs = True
            continue
        if not st:
            rows = {}
        in_refs = bool(re.match(r"^##\s+References\s*$", section))
        m = REFKEY.match(line)
        if m and in_refs:
            if m.group(1) in refs:
                out.append(("E6", f"{rel}:{ln}", f"reference [{m.group(1)}] is defined twice (first at line {refs[m.group(1)]})"))
            refs.setdefault(m.group(1), ln)
        m_any = _REF_ANY.match(line)
        if m_any:
            key = m_any.group(1)
            if in_refs:
                all_ref_keys.add(key)
            elif re.match(r"^##\s+Contribution\s+notes\s*$", section, re.I) or seen_refs:
                outside_refs.append((ln, section, key))
        if st.startswith("|") and not re.match(r"^\|\s*:?-", st):
            cells = [c.strip() for c in st.strip("|").split("|")]
            if len(cells) >= 3 and cells[1].startswith("[") and cells[2]:
                key = (cells[1], cells[2][:80])
                if key in rows:
                    out.append(("E7", f"{rel}:{ln}", f"table row repeats the {cells[1]} row at line {rows[key]} (same reference and description)"))
                rows.setdefault(key, ln)
        m = BULLET.match(line)
        if m:
            if m.group(1) in bullets:
                out.append(("W4", f"{rel}:{ln}", f"bullet '{m.group(1)}' repeats line {bullets[m.group(1)]} in the same section"))
            bullets.setdefault(m.group(1), ln)
    for ln, sec, key in outside_refs:
        if key not in all_ref_keys:
            out.append(("W11", f"{rel}:{ln}", f"reference entry [{key}] appears under {sec!r} instead of '## References'"))
    return out


def _rounds_to_unstarred(x, rows):
    """True if some unasterisked row's number lies within one unit in the last place of x.

    The README prints at most 10 significant figures, so a certified 2.15622552815421
    appears there as 2.156225528; an asterisked row that happens to print exactly
    2.156225528 must not make the README figure look as if only that row carried it.
    """
    ulp = Decimal(1).scaleb(-len(x.split(".")[1]))
    dx = Decimal(x)
    return any(not star and abs(Decimal(y) - dx) < ulp
               for _, marks in rows for y, star in marks.items())


def marker_disagreements(cid, cells, page_text, where):
    """W5: the asterisk has to mean the same thing in the README and on the page."""
    out = []
    rows = bound_cells(page_text)
    for cell in cells:
        for m in NUM.finditer(cell):
            x, want = m.group(0), starred(cell, m.end())
            hits = [marks[x] for _, marks in rows if x in marks]
            if not hits:
                continue
            if not want and all(hits) and not _rounds_to_unstarred(x, rows):
                out.append(("W5", where, f"[{cid}] README records {x} as certified, but every row "
                                         f"carrying it on the page is asterisked"))
            elif want and not any(hits):
                out.append(("W5", where, f"[{cid}] README marks {x} with an asterisk, but no row "
                                         f"carrying it on the page is asterisked"))
    return out


README_SIG = 10


def _abbreviates(cell, row, side, sig=README_SIG):
    """True if cell could be row shortened to sig significant figures.

    README bound cells are held to ten significant figures (abbrev_readme.py),
    so a cell and the page row it summarises no longer match digit for digit.
    A cell counts as summarising a row when it lies within one ulp at that
    precision *and* on the weaker side, which is the only direction
    abbreviation is allowed to move it. The window is one ulp wide, so a cell
    genuinely left behind by a newer row still reports.
    """
    if cell == row:
        return True
    big = max(abs(cell), abs(row))
    if not big:
        return False
    # cell_values() rounds to 9 decimal places, which costs another half-ulp.
    tol = 10.0 ** (math.floor(math.log10(big)) - sig + 1) + 5e-10
    if abs(cell - row) > tol:
        return False
    return cell >= row - tol if side == "upper" else cell <= row + tol


def unverifiable_cells(cid, cells, page_text, where):
    """I2: a closed-form cell half whose table's newest row it does not mention.

    W1, W6 and W7 all read plain decimals, so a cell written as a closed form is
    invisible to them and can go stale unnoticed. Rather than name every such
    cell, this reports only those where the latest row of the matching table
    does not appear in the cell at all -- the signature of a cell left behind.
    """
    out = []
    last = {}
    section = None
    for line in page_text.split("\n"):
        st = line.strip()
        low = st.lower()
        if st.startswith("#"):
            if "upper bound" in low:
                section = "upper"
            elif "lower bound" in low:
                section = "lower"
            else:
                section = None
            continue
        if section is None or not st.startswith("|"):
            continue
        cl = [c.strip() for c in st.strip("|").split("|")]
        if len(cl) < 2 or cl[0].lower() in ("bound", "") or set(cl[0]) <= set("- :"):
            continue
        last[section] = cl[0]

    for which, cell in (("lower", cells[1]), ("upper", cells[2])):
        txt = cell.strip()
        if not txt or which not in last:
            continue
        bare = txt.replace("$", "").replace("*", "").replace(chr(92) + "*", "")
        for tok in (chr(92) + "ge", chr(92) + "le", chr(92) + "approx", ">", "<", "="):
            bare = bare.replace(tok, " ")
        bare = bare.replace("(", " ").replace(")", " ").strip()
        if bare and all(re.fullmatch(r"-?\d+(?:\.\d+)?", t) for t in bare.split()):
            continue                      # a plain decimal: W1/W6/W7 have it
        row = last[which]
        rv, cv = cell_values(row), cell_values(txt)
        if not rv or any(_abbreviates(c, r, which) for c in cv for r in rv):
            continue                      # the newest row's value is in the cell
        out.append(("I2", where,
                    f"[{cid}] the {which} cell is a closed form, so W1, W6 and W7 cannot "
                    f"check it; compare by eye with the newest row, {row[:48]}"))
    return out


def _strictly_better(cand, ref, tol, side):
    """True if cand is strictly stronger than ref beyond rounding tolerance tol."""
    if tol == 0:
        return cand < ref if side == "upper" else cand > ref
    prec = max(CALC_PREC, len(cand.as_tuple().digits), len(ref.as_tuple().digits)) + 20
    with localcontext() as ctx:
        ctx.prec = prec
        return (cand + tol < ref) if side == "upper" else (cand - tol > ref)


def _order_breaks(text):
    rows, _ = bound_table_sections(text)
    for side, table in rows.items():
        previous = None
        last_line = 0
        for ln, cell, comments in table:
            if ln != last_line + 1:  # a new table, even on the same side
                previous = None
            last_line = ln
            if is_excluded_row(comments):
                continue
            value, ulp = parse_bound_with_tol(cell)
            if value is None:
                continue
            # Compare stated bounds as written. Allow one unit in the last
            # place for a displayed approximation or truncated expansion.
            tol = ulp if HAS_ELLIPSIS.search(cell) or r"\approx" in cell else Decimal(0)
            if previous:
                prior_line, prior, prior_tol = previous
                if _strictly_better(prior, value, max(prior_tol, tol), side):
                    yield (side, prior, value), prior_line, ln
            previous = ln, value, tol


def bound_order(text, rel, before=""):
    """W13: only flag new reversals when comparing a PR with its merge base."""
    old = Counter(pair for pair, _, _ in _order_breaks(before))
    out = []
    for pair, first, second in _order_breaks(text):
        if old[pair]:
            old[pair] -= 1
            continue
        side, a, b = pair
        verb = "decreases" if side == "lower" else "increases"
        out.append(("W13", f"{rel}:{second}",
                    f"{side} bound {verb} from {a} on line {first} to {b}"))
    return out


def _cell_tol(cell_txt, cell_ulp, best_v, best_ulp, best_raw, page_text):
    """Rounding tolerance for comparing a README cell half with the page's best row.

    A cell may be the best row cut short, so its own ulp is normally a fair
    allowance (5/9 shown as 0.5556 is fine). The exception is a cell whose
    number is printed on an *older* row of the page and not on the best row:
    that cell is the old value left behind, not an abbreviation, and its coarse
    ulp must not hide the newer row. 3a after #1483 kept 1.21418, the [O2026]
    row, against 1.214181425095974371. There the allowance is capped at one
    ulp of the page value at README_SIG figures (or the page value's own ulp
    if that is coarser).
    """
    with localcontext() as ctx:
        ctx.prec = CALC_PREC
        tol = max(cell_ulp, best_ulp)
        m = NUM.search(cell_txt or "")
        if m and best_v:
            x = m.group(0)
            older = any(x in marks for _, marks in bound_cells(page_text))
            if older and x not in NUM.findall(best_raw):
                cap = Decimal(1).scaleb(best_v.adjusted() - README_SIG + 1)
                tol = max(best_ulp, min(cell_ulp, cap))
        return tol * Decimal("1.0001")

def certified_half_stale(cid, cells, page_text, where):
    """W7: the unmarked half of the cell must match the best unmarked row on the page."""
    out = []
    rows, _ = scan_page_bounds(page_text)
    for which, cell in (("lower", cells[1]), ("upper", cells[2])):
        best = best_row(rows[which], which, unstarred_only=True)
        if best is None:
            continue
        (cert_txt, cert_val, cert_ulp), _ = parse_readme_cell_halves(cell)
        best_v, best_ulp, _, best_raw, _ = best
        if cert_txt is None:
            # The whole cell is asterisked although the page has a certified row
            # (21b after #1493 cleared the marker on the page only).
            out.append(("W7", where, f"[{cid}] README shows no certified {which} bound, but the page "
                                     f"has the unasterisked row {best_raw}"))
            continue
        if cert_val is None:
            continue
        tol = _cell_tol(cert_txt, cert_ulp, best_v, best_ulp, best_raw, page_text)
        if _strictly_better(best_v, cert_val, tol, which):
            out.append(("W7", where, f"[{cid}] README's certified {which} bound is weaker than the best "
                                     f"unasterisked row on the page, {best_raw}"))
    return out


def certified_cell_unbacked(cid, cells, page_text, where):
    """W8: the certified README half must be backed by at least one finite unasterisked row of equal strength."""
    out = []
    rows, has_table = scan_page_bounds(page_text)
    for which, cell in (("lower", cells[1]), ("upper", cells[2])):
        (cert_txt, cert_val, cert_ulp), _ = parse_readme_cell_halves(cell)
        if not cert_txt or is_infinity_bound(cert_txt) or not has_table[which]:
            continue
        finite_unstarred = [
            (v, u, raw) for v, u, st, raw, is_inf in rows[which]
            if not st and not is_inf
        ]
        if not finite_unstarred:
            out.append(("W8", where, f"[{cid}] README presents {cert_txt} as certified {which} bound, "
                                     f"but no unasterisked row backs it on the page"))
            continue
        if re.search(r"\\approx|=", cert_txt):
            lhs = sym_lhs(cert_txt)
            if lhs and any(sym_lhs(raw) == lhs for _, _, raw in finite_unstarred):
                continue
        if cert_val is None or not all(v is not None for v, _, _ in finite_unstarred):
            continue
        best_v, best_ulp, best_raw = (min(finite_unstarred, key=lambda item: item[0]) if which == "upper"
                                      else max(finite_unstarred, key=lambda item: item[0]))
        if HAS_ELLIPSIS.search(best_raw):
            factor = Decimal("1.0001") if (which == "lower") == (best_v >= 0) else Decimal(0)
        else:
            factor = Decimal("0.5001")
        with localcontext() as ctx:
            ctx.prec = CALC_PREC
            tol = best_ulp * factor
        if _strictly_better(cert_val, best_v, tol, which):
            out.append(("W8", where, f"[{cid}] README certified {which} bound {cert_txt} is stronger than "
                                     f"every unasterisked row on the page (best: {best_raw})"))
    return out


def repeated_progress(lines, rel="progress.md"):
    """E8: an entry under "## Recent progress" that appears more than once, verbatim.

    The list lived in README.md until 14 Dec 2026 and now lives in progress.md;
    `rel` only names the file in the message, so this reads either.
    """
    out = []
    start = None
    for n, line in enumerate(lines):
        if line.startswith("## Recent progress"):
            start = n
        elif start is not None and line.startswith("## "):
            break
    else:
        n = len(lines)
    if start is None:
        return out
    seen = {}
    for ln in range(start + 1, n):
        line = lines[ln].strip()
        if not line.startswith("- "):
            continue
        if line in seen:
            out.append(("E8", f"{rel}:{ln + 1}",
                        f"Recent progress entry repeats {rel}:{seen[line]} verbatim"))
        else:
            seen[line] = ln + 1
    return out


_MONTHS = {m: i for i, m in enumerate(
    "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}
_ENTRY_DATE = re.compile(r"\b(\d{1,2})\s+(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?,?\s+(\d{4})\b")


def entry_date(line):
    """The first "D Mon YYYY" date in a progress entry, ignoring link targets, or None."""
    m = _ENTRY_DATE.search(re.sub(r"\]\([^)]*\)", "]", line))
    if not m:
        return None
    try:
        return datetime.date(int(m.group(3)), _MONTHS[m.group(2)], int(m.group(1)))
    except ValueError:
        return None


def progress_order(lines, rel="progress.md", before=None):
    """W15: an entry dated later than the nearest dated entry above it.

    With `before` (the merge base's lines), only pairs whose lower entry is new
    on the branch are reported, so a branch is not blamed for old disorder.
    """
    old = None if before is None else {l.strip() for l in before}
    out, above = [], None
    for ln, line in enumerate(lines, 1):
        if not line.startswith("- "):
            continue
        d = entry_date(line)
        if d is None:
            continue
        if above and d > above[0] and (old is None or line.strip() not in old):
            out.append(("W15", f"{rel}:{ln}", f"entry dated {d:%d %b %Y} sits below an entry dated "
                                              f"{above[0]:%d %b %Y} ({rel}:{above[1]}); the list is newest first"))
        above = (d, ln)
    return out


# Macros that mean nothing outside math. One of these sitting outside a $...$
# span renders the backslash and the name literally, which is exactly how
# "{23b} \ge 1/4 = 0.25" reached progress.md in #1245.
MATH_MACRO = re.compile(
    r"\\(?:[gl]eq?|[gl]{2}|[dt]?frac|times|cdot|approx|sim(?:eq)?|equiv|neq?"
    r"|sqrt|infty|pm|mp|binom|[lr]vert|lceil|rceil|lfloor|rfloor|left|right"
    r"|log|ln|exp|sum|prod|int|lim|sup|inf|max|min|bmod|pmod"
    r"|alpha|beta|gamma|delta|varepsilon|epsilon|zeta|eta|theta|kappa|lambda"
    r"|mu|nu|xi|rho|sigma|tau|upsilon|varphi|phi|chi|psi|omega"
    r"|Gamma|Delta|Theta|Lambda|Xi|Pi|Sigma|Upsilon|Phi|Psi|Omega"
    r"|math(?:bb|rm|cal|bf|sf|frak)|operatorname"
    r"|[lc]dots|dots|vdots|ddots|quad|qquad)\b")


#: The other delimiter pair MathJax is configured with in _layouts/default.html:
#: inlineMath also accepts \( \), and displayMath also accepts \[ \]. Five pages
#: use \( today (4a, 4b, 15a, 45a, 46a) and 13b used it on every row until
#: January, so a check that only knows about "$" calls all of that broken math.
MATH_DELIMS = {"\\(": "\\)", "\\[": "\\]"}


def _math_split(text):
    """(inside, outside, unclosed) for the math spans of one line.

    A backslash escapes the next character, so "\\$" is a literal dollar and does
    not open math, and "$$" is one delimiter rather than two empty spans. Inside
    a \\( ... \\) span a "$" is just a character, so only its own closer ends it.
    """
    inside, outside, buf, in_math, closer = [], [], [], False, None
    i = 0
    while i < len(text):
        two = text[i:i + 2]
        if not in_math and two in MATH_DELIMS:
            outside.append("".join(buf))
            buf, in_math, closer = [], True, MATH_DELIMS[two]
            i += 2
            continue
        if in_math and two == closer:
            inside.append("".join(buf))
            buf, in_math, closer = [], False, None
            i += 2
            continue
        if text[i] == "\\" and i + 1 < len(text):
            buf.append(text[i:i + 2])
            i += 2
            continue
        if text[i] == "$" and closer is None:
            (inside if in_math else outside).append("".join(buf))
            buf, in_math = [], not in_math
            i += 2 if two == "$$" else 1
            continue
        buf.append(text[i])
        i += 1
    (inside if in_math else outside).append("".join(buf))
    return inside, outside, in_math


def _literal_math(text, where, what):
    """W14 for one bound cell or progress entry.

    Code spans are blanked first. Inside backticks a backslash is *meant* to
    render literally -- 57c's entry quotes a Lean term as `1531/2500 > \\sqrt{3/8}`
    -- so reading them would make this fire on correct prose.
    """
    code = code_mask(text)
    text = "".join(" " if code[i] else c for i, c in enumerate(text))
    _, outside, unclosed = _math_split(text)
    if unclosed:
        # Once a delimiter is missing the spans are guesswork, so say only this.
        return [("W14", where, f'{what} has an unclosed "$", so its math renders '
                               f'as literal text (and W6/W7 still read a value out of it)')]
    stray = sorted({m.group(0) for seg in outside for m in MATH_MACRO.finditer(seg)})
    if stray:
        return [("W14", where, f'{what} has {" ".join(stray[:3])} outside math, '
                               f'which renders literally')]
    return []


def literal_math_rows(page_text, rel):
    """W14 over a page's bound cells.

    #1245 wrote `| $\\ge 1/4 = 0.25 |` -- a single dollar sign -- and the gate
    said nothing about the line, while W6 and W7 both fired *using* it, parsing
    0.25 as a valid bound and comparing it against the README. A row that renders
    as broken literal text must not also be treated as a bound, so the Bound cell
    is checked on its own. Only the Bound cell: the Comments column is prose, and
    the 19 Dec lesson about scanning whole rows for an asterisk was that the
    value-bearing cell is the one to parse.
    """
    out = []
    raw_rows, _ = bound_table_sections(page_text)
    for side in ("upper", "lower"):
        for ln, cell, _comments in raw_rows[side]:
            out += _literal_math(cell, f"{rel}:{ln}", "bound cell")
    return out


def literal_math_progress(lines, rel="progress.md"):
    """W14 over the Recent progress entries."""
    out = []
    for n, line in enumerate(lines, 1):
        st = line.strip()
        if st.startswith("- ["):
            out += _literal_math(st, f"{rel}:{n}", "progress entry")
    return out


def missing_from_readme(cid, cells, page_text, where):
    """W6: the page has a strictly better bound than the README cell records."""
    out = []
    rows, _ = scan_page_bounds(page_text)
    for which, cell in (("lower", cells[1]), ("upper", cells[2])):
        best = best_row(rows[which], which, unstarred_only=False)
        if best is None:
            continue
        best_v, best_ulp, best_st, best_raw, _ = best
        (cert_txt, cert_val, cert_ulp), (star_txt, star_val, star_ulp) = parse_readme_cell_halves(cell)
        target_txt, target_val = (star_txt, star_val) if best_st else (cert_txt, cert_val)
        if target_txt is not None and target_val is None:
            sym = norm_sym(target_txt)
            if sym and sym == sym_lhs(best_raw):
                continue  # best row already matches the unparsed closed-form half
        shown = [(v, u, t) for v, u, t in ((cert_val, cert_ulp, cert_txt), (star_val, star_ulp, star_txt))
                 if v is not None]
        if not shown:
            continue
        readme_best_v, readme_best_u, readme_best_t = (min(shown, key=lambda item: item[0]) if which == "upper"
                                                       else max(shown, key=lambda item: item[0]))
        tol = _cell_tol(readme_best_t, readme_best_u, best_v, best_ulp, best_raw, page_text)
        if _strictly_better(best_v, readme_best_v, tol, which):
            mark = "*" if best_st else ""
            shown_v = f"{best_v:.15g}" if len(best_v.as_tuple().digits) > 32 else str(best_v)
            out.append(("W6", where, f"[{cid}] page has a better {which} bound {best_raw} ({shown_v}{mark}) than the "
                                     f"README cell records"))
    return out


# A key can have a local anchor, or sit inside an extra pair of brackets.
# Ordinary link labels, TeX subscripts and code examples are not citations.
_CITATION = re.compile(r"(?<![!\\])\[([\w./=+-]+)\](?!\((?!#))")
_DEFINITION = re.compile(r'^\s*[-*+]\s+(?:<a id="[^"]+"></a>\s*)?\*{0,2}\[([^\]]+)\]')
_PROGRESS_PAGE = re.compile(r"\[[^]]+\]\((?:https://teorth\.github\.io/optimizationproblems/)?constants/([\w-]+)\.html(?:#[^)]*)?\)")


def _cited_keys(text):
    math, code = math_mask(text), code_mask(text)
    return {m[1] for m in _CITATION.finditer(text)
            if math[m.start()] is False and not code[m.start()] and any(c.isalpha() for c in m[1])}


def undefined_references(pages, progress):
    """W12: check the Reference column and single-page progress bullets against that page's bibliography."""
    out, defined = [], {}

    def check(page, where, text):
        for key in sorted(_cited_keys(text) - defined[page]):
            out.append(("W12", where, f"[{key}] is not defined under ## References in constants/{page}.md"))

    for page, lines in pages.items():
        section, rows = "", []
        defined[page] = set()
        for ln, line in enumerate(lines, 1):
            if line.startswith("#"):
                section = line.strip()
            elif re.fullmatch(r"##\s+References", section):
                m = _DEFINITION.match(line)
                if m:
                    defined[page].add(m[1])
            elif re.fullmatch(r"##\s+Known (upper|lower) bounds", section, re.I):
                # Some tables, e.g. 22c, omit the outer pipes.
                cells = line.strip().strip("|").split("|")
                if len(cells) >= 3 and "[" in cells[1]:
                    rows.append((ln, cells[1]))
        for ln, cell in rows:
            check(page, f"constants/{page}.md:{ln}", cell)

    for ln, line in enumerate(progress, 1):
        if not line.startswith("- "):
            continue
        links = list(_PROGRESS_PAGE.finditer(line))
        if len({m[1] for m in links}) == 1 and links[0][1] in defined:
            check(links[0][1], f"progress.md:{ln}", line[links[0].end():])
    return out


LABEL = re.compile(r"^([|\-]) \[([0-9]+[a-z]?)\]\(https://[^)]*/constants/([0-9]+[a-z])\.html\)")


def label_letters(readme_lines, page_ids):
    """W10: a label carries its letter exactly when the number has siblings.

    page_ids is every constant id that has a page, so the number of variants is
    known. A number with one variant is written bare -- [86] -- and a number
    with several is written in full -- [1b], [89c]. The repository follows this
    without exception once 17 and 21 were fixed, and the rule only breaks later:
    a bare label becomes wrong the day somebody adds a sibling, which is exactly
    when nobody thinks to revisit it.
    """
    out = []
    families = {}
    for cid in page_ids:
        m = re.match(r"^([0-9]+)([a-z])$", cid)
        if m:
            families.setdefault(m.group(1), set()).add(m.group(2))
    for ln, line in enumerate(readme_lines, 1):
        m = LABEL.match(line)
        if not m:
            continue
        label, target = m.group(2), m.group(3)
        num = re.match(r"^([0-9]+)", target).group(1)
        siblings = len(families.get(num, ()))
        if siblings > 1 and label == num:
            out.append(("W10", "README.md:%d" % ln,
                        "label [%s] points at %s, but %s has %d variants; "
                        "write [%s]" % (label, target, num, siblings, target)))
        elif siblings == 1 and label != num:
            out.append(("W10", "README.md:%d" % ln,
                        "label [%s] points at %s, the only variant of %s; "
                        "write [%s]" % (label, target, num, num)))
    return out


def main(root, check_order=False):
    problems = []
    pages, progress = {}, []
    readme_path = os.path.join(root, "README.md")
    const_dir = os.path.join(root, "constants")
    readme = open(readme_path, encoding="utf-8").read().splitlines()
    problems += conflict_markers(readme_path, "README.md")
    problems += control_damage(readme_path, "README.md")
    progress_path = os.path.join(root, "progress.md")
    if os.path.exists(progress_path):
        progress = open(progress_path, encoding="utf-8").read().splitlines()
        problems += conflict_markers(progress_path, "progress.md")
        problems += control_damage(progress_path, "progress.md")
        problems += repeated_progress(progress, "progress.md")
        problems += literal_math_progress(progress, "progress.md")
        if check_order:
            problems += progress_order(progress, "progress.md")
    else:
        problems += [("E9", "progress.md", "the Recent progress list is missing")]
    problems += repeated_progress(readme, "README.md")
    seen_id, seen_file, linked = {}, {}, set()
    for ln, line in enumerate(readme, 1):
        m = ROW.match(line)
        if not m:
            continue
        cid, fname, rest = m.group(1), m.group(2), m.group(3)
        where = f"README.md:{ln}"
        linked.add(fname)
        path = os.path.join(const_dir, fname + ".md")
        if not os.path.exists(path):
            problems.append(("E1", where, f"row [{cid}] links constants/{fname}.md, which does not exist"))
        if cid in seen_id:
            problems.append(("E2", where, f"row [{cid}] duplicates README.md:{seen_id[cid]}"))
        elif fname in seen_file:
            problems.append(("E2", where, f"row links {fname}.md again (first at README.md:{seen_file[fname]})"))
        seen_id.setdefault(cid, ln)
        seen_file.setdefault(fname, ln)
        cells = [c.strip() for c in rest.split("|")]
        if os.path.exists(path) and len(cells) >= 3:
            page_text = with_outer_pipes(open(path, encoding="utf-8").read())
            page_nums = NUM.findall(page_text)
            problems += marker_disagreements(cid, cells[1:3], page_text, where)
            problems += missing_from_readme(cid, cells, page_text, where)
            problems += certified_half_stale(cid, cells, page_text, where)
            problems += certified_cell_unbacked(cid, cells, page_text, where)
            problems += unverifiable_cells(cid, cells, page_text, where)
            for cell in cells[1:3]:
                for x in NUM.findall(cell):
                    if number_matches(x, page_nums):
                        continue
                    near = [p for p in page_nums if abs(Decimal(p) - Decimal(x)) <= Decimal("0.05") * max(abs(Decimal(x)), Decimal("1e-9"))]
                    if near:  # a different nearby value is on the page: likely a stale cell or a typo
                        problems.append(("W1", where, f"[{cid}] README value {x}; nearest on {fname}.md: {sorted(near, key=lambda p: abs(Decimal(p) - Decimal(x)))[0]}"))

    for fname in sorted(os.listdir(const_dir)):
        if not fname.endswith(".md"):
            continue
        rel = f"constants/{fname}"
        text = open(os.path.join(const_dir, fname), encoding="utf-8").read()
        lines = text.split("\n")
        problems += conflict_markers(os.path.join(const_dir, fname), rel)
        pages[fname[:-3]] = lines
        problems += page_damage(os.path.join(const_dir, fname), rel)
        problems += orphaned_rows(text.split("\n"), rel)
        problems += literal_math_rows(text, rel)
        if check_order:
            problems += bound_order(text, rel)
        if not re.search(r"^##\s+References\s*$", text, re.M):
            problems.append(("E3", rel, 'no "## References" heading'))
        if fname[:-3] not in linked:
            problems.append(("I1", rel, "not linked from README.md"))
        display = False
        for i, line in enumerate(lines):
            st = line.strip()
            if st.startswith("$$") and st.count("$$") == 1:
                display = not display
                continue
            if display:
                continue
            if broken_line(line):
                problems.append(("W2", f"{rel}:{i + 1}", 'inline math has "_" or "*" that kramdown pairs into emphasis (escape as \\_ or \\*)'))
            if st.startswith("|") or st.startswith("#") or not bare_pipe_in_math(line):
                continue
            prev = lines[i - 1].strip() if i > 0 else ""
            if prev and not LIST.match(line):
                continue  # continuation of a paragraph: not a block start
            block, j = [line], i + 1
            while j < len(lines) and lines[j].strip() and not LIST.match(lines[j]) and not lines[j].strip().startswith("#"):
                block.append(lines[j])
                j += 1
            if all(has_bare_pipe(b) for b in block):
                problems.append(("W3", f"{rel}:{i + 1}", 'bare "|" in inline math makes kramdown render this block as a table (use \\lvert ... \\rvert)'))

    problems += undefined_references(pages, progress)
    problems += label_letters(readme, sorted(pages))

    order = {"E": 0, "W": 1, "I": 2}
    problems.sort(key=lambda p: (order[p[0][0]], p[0], p[1]))
    for level, where, msg in problems:
        print(f"{level}  {where}: {msg}")
    counts = {k: sum(1 for p in problems if p[0][0] == k) for k in "EWI"}
    print(f"\n{counts['E']} errors, {counts['W']} warnings, {counts['I']} notes")
    return 1 if counts["E"] else 0


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser()
    parser.add_argument("repo_root", nargs="?", default=os.path.join(here, ".."))
    parser.add_argument("--check-order", action="store_true",
                        help="report all bound table reversals, including historical ones")
    args = parser.parse_args()
    sys.exit(main(args.repo_root, args.check_order))
