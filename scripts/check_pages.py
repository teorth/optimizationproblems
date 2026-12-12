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
  W9  a bound-table row lacks an asterisk even though its comment still states it is
      unverified or not independently replayed (MAINTENANCE defect #8), or a bound-table
      row's comment contradicts itself by stating both that it is still pending/not
      replayed and that it was independently replayed
  W10 a README label that has lost step with its variant family (bare when siblings
      exist, or lettered when it is the sole variant)
  W11 a reference entry placed outside "## References" (e.g. under "## Contribution notes")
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
  E8  a "Recent progress" entry in the README repeated verbatim (same cause; one sat in the list
      twice from September until it was spotted by sorting the section)
  W4  a bold bullet heading ("- **Name.**") repeated within one section (same cause)
  I1  constants/ page not linked from the README (often intentional while a number is assigned)
  I2  a README cell half that W1, W6 and W7 cannot check, because it is a closed form rather
      than a plain decimal ("$1/\\binom{252}{6}$"). Not a defect: a note saying which cells
      must be compared with the page by eye, since a stale one of these is invisible here

W2 and W3 follow how kramdown actually parses the pages (GFM input, as on GitHub Pages). W2 was checked
against every historical version of every page in this repository: it finds all 27 lines that ever rendered
with broken inline math. It also flags 2 more lines that kramdown really does break but a naive check
misses, and nothing else.

Usage:  python3 scripts/check_pages.py [repo_root]
Exit status is 1 if any E-level problem is found. Pure Python 3 standard library.
"""
import os
import re
import sys
import unicodedata
from decimal import Decimal, localcontext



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
# The sign is part of the bound. Without it, README `-1.25` and page `1.25` compare equal.
NUM = re.compile(r"(?<![\w.])-?\d+\.\d+")
LIST = re.compile(r"^\s*(?:[-*+]|\d+\.)\s")


def number_matches(x, page_nums):
    """True if some number on the page agrees with x to within one unit in the last digit of the less precise of the two."""
    dx = len(x.split(".")[1])
    xv = Decimal(x)
    tolerance_unit = Decimal(10)
    for p in page_nums:
        dp = len(p.split(".")[1])
        if abs(Decimal(p) - xv) <= tolerance_unit ** (-min(dx, dp)) * Decimal("1.0000001"):
            return True
    return False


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


STAR = re.compile(r"\\?\*")
# a value is asterisked when the marker follows it through at most $, ^, \ and spaces,
# optionally past an ellipsis: "0.824120*", "$2.15622$^\*$", "(0.824120*)",
# "$3.6960839126\ldots$*" -- but not "0.826280 (0.824120*)" for the first number
TRAILING_STAR = re.compile(r"(?:\\l?dots|\u2026)?[\$\^\\\s]*\*")


def starred(text, at):
    """Is the value ending at index `at` marked with an asterisk?"""
    return bool(TRAILING_STAR.match(text[at:at + 14]))


def bound_cells(text):
    """First cell of every table row on a page, as (cell, starred-numbers set)."""
    out = []
    for line in text.split("\n"):
        if not line.startswith("|"):
            continue
        cells = line.split("|")
        if len(cells) < 4:
            continue
        cell = cells[1]
        marks = {m.group(0): starred(cell, m.end()) for m in NUM.finditer(cell)}
        out.append((cell, marks))
    return out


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
            if not want and all(hits):
                out.append(("W5", where, f"[{cid}] README records {x} as certified, but every row "
                                         f"carrying it on the page is asterisked"))
            elif want and not any(hits):
                out.append(("W5", where, f"[{cid}] README marks {x} with an asterisk, but no row "
                                         f"carrying it on the page is asterisked"))
    return out


# Genuine conditional/withdrawn qualifiers used for filtering bound tables, so words
# like "unconditional", "conditional-copy", "conditional extremal", or
# "zero external hypotheses" do not exclude real certified bounds.
EXCLUDED_ROW = re.compile(
    r"(?<!un)\bconditional\s+(?:on|upon)\b"
    r"|\b(?:G?RH|ERH)-conditional\b"
    r"|(?<!optimal )(?<!not )(?<!never )\bassum(?:e[sd]?|ing)\s+(?:the\s+)?(?:G?RH|ERH|generali[sz]ed\s+Riemann|Riemann|Schanuel|ABC|conjectur|hypothes|unproven)"
    r"|\bunder\s+(?:the\s+)?(?:G?RH|ERH|generali[sz]ed\s+Riemann|Riemann\s+hypothes|unproven|an\s+extra\s+hypothes)"
    r"|\bdepends?\s+on\s+(?:the\s+)?(?:G?RH|ERH|generali[sz]ed\s+Riemann|Riemann|unproven|conjectur)",
    re.I)
_WITHDRAWN_ROW = re.compile(r"\bwithdrawn\b", re.I)
_NEG_WITHDRAWN = re.compile(r"\b(?:not|never)\s+(?:been\s+)?withdrawn\b", re.I)
UNCONDITIONAL_PREFIX = re.compile(r"^\s*\*{0,2}unconditional\b", re.I)

UNVERIFIED_PROSE = re.compile(
    r"\bnot\s+(?:yet\s+)?independently\s+replayed\b"
    r"|\bpending\s+independent(?:\s+(?:third-party|second-party|community))?\s+(?:replay|review)\b"
    r"|\basterisked\s*:"
    r"|\b(?:asterisk|marker)\s+(?:is\s+retained\s+pending|kept\s+pending|pending\s+a\s+second\s+party|remains|(?:therefore\s+)?stays)\b"
    r"|(?:^|[.;:)\]]\s+)(unverified(?:\.|(?:\s+by\s+a\s+third\s+party\b)|(?=\s*\()))"
    r"|(\(unverified\))",
    re.I)

_STILL_UNREPLAYED = re.compile(
    r"\bnot\s+(?:yet\s+)?independently\s+replayed\b"
    r"|(?<!at submission )(?<!originally )\bpending\s+independent(?:\s+(?:third-party|second-party|community))?\s+replay\b"
    r"|\bno\s+independent(?:\s+(?:third-party|second-party))?\s+replay\b",
    re.I)
_NEG_REPLAY = re.compile(
    r"\b(?:not(?:\s+yet)?|no|never|without|pending|awaiting)\s+(?:been\s+)?independently\s+(?:exact(?:ly)?\s+)?replayed\b",
    re.I)
_RECORDED_REPLAY = re.compile(
    r"\bindependently\s+(?:exact(?:ly)?\s+)?replayed\b"
    r"|\bindependent\s+(?:second-party|third-party)\s+(?:exact\s+)?replay\s+(?:by|recorded|confirmed|posted)\b",
    re.I)

FRAC = re.compile(r"\\[dt]?frac\s*\{\s*(-?\d+)\s*\}\s*\{\s*(\d+)\s*\}")
RATIO = re.compile(r"(?<![\d.])(-?\d+)\s*/\s*(\d+)(?![\d.])")
_FRAC_EXPR = re.compile(r"\\[dt]?frac\s*\{\s*(-?\d+(?:\.\d+)?)\s*\}\s*\{\s*(\d+(?:\.\d+)?)\s*\}")
_COMPACT_FRAC = re.compile(r"\\([dt]?frac)\s*(\d)\s*(\d)")
_RATIO_EXPR = re.compile(r"(?<![\w.])(-?\d+)\s*/\s*(\d+)(?![\w.])")
_RATIO_POW = re.compile(r"^(-?\d+)\s*/\s*(2|10)\s*\^\s*(?:\{\s*(\d+)\s*\}|(\d+))$")
_SCALED_POW2 = re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:\\cdot|\\times|\*|×)\s*2\s*\^\s*\{\s*(-?\d+)\s*\}")
_SCI_EXPR = re.compile(r"(-?\d+(?:\.\d+)?)\s*(?:\\times|\\cdot|\*|×)\s*10\s*\^\s*\{\s*(-?\d+)\s*\}")
_POW2_EXPR = re.compile(r"^2\s*\^\s*\{\s*(-?\d+)\s*\}$")
_POW10_EXPR = re.compile(r"^10\s*\^\s*\{\s*(-?\d+)\s*\}$")
_EXISTENTIAL_CLAUSE = re.compile(
    r"\b(?:for\s+some|for\s+an?\s+absolute|with\s+\\?delta|with\s+[a-z]\s*\\?approx)\b",
    re.I)
_INF_BOUND = re.compile(
    r"^(?:C\\?_\{?[\w]+\}?\s*)?(?:\\le(?:q)?|\\ge(?:q)?|<=|>=|<|>)?\s*[+-]?\s*(?:\\infty|\u221e)\s*$",
    re.I)
_HAS_ELLIPSIS = re.compile(r"\\l?dots|\u2026|\\cdots|\.{3}")
_END_STAR = re.compile(r"(?:\^\{\\?\*\}|\^\\?\*|\\?\*)\s*\$?\s*$")
_PAREN_TAIL = re.compile(r"^(.*?)\s*\(([^()]+)\)\s*$")
_STARRED_MATH_QUAL = re.compile(r"(\$\\?\*)\s+[a-zA-Z][a-zA-Z\s-]*$")
_BOUND_HEADERS = {"bound", "lower bound", "upper bound", "value"}


def is_excluded_row(comments_text):
    """True when a row's comment marks it withdrawn or conditional on an unproven hypothesis."""
    cleaned = _NEG_WITHDRAWN.sub("", comments_text)
    if _WITHDRAWN_ROW.search(cleaned):
        return True
    if UNCONDITIONAL_PREFIX.match(comments_text):
        return False
    return bool(EXCLUDED_ROW.search(cleaned))


def is_row_starred(cell):
    """True if a bound cell ends with an asterisk marker (ignoring inline symbols like 2\\theta^* = ...)."""
    s = cell.strip()
    s_no_paren = re.sub(r"\s*\([^()]*\)\s*$", "", s).strip()
    return any(_END_STAR.search(cand) for cand in (s_no_paren, s))


def _is_starred_paren(inner):
    """True when a parenthetical half carries a trailing verification marker (not an inner multiplication *)."""
    t = inner.strip()
    return is_row_starred(t) or bool(_STARRED_MATH_QUAL.search(t))


def _strip_star_qual(inner):
    """Strip a trailing word qualifier after a starred math span (e.g. '$...$* explicit' -> '$...$*')."""
    return _STARRED_MATH_QUAL.sub(r"\1", inner.strip())


def _has_any_star(cell):
    """True if a bound cell or its parenthetical hybrid half carries a verification asterisk."""
    if is_row_starred(cell):
        return True
    m = _PAREN_TAIL.match(cell.strip())
    return bool(m and m.group(1).strip() and _is_starred_paren(m.group(2)))


def is_infinity_bound(expr):
    """True for explicit standalone infinity bounds (<\\infty, \\infty, >-\\infty), not sums to \\infty."""
    t = re.sub(r"\s*\([^()]*\)\s*$", "", expr.strip()).strip()
    t = _END_STAR.sub("", t).replace("$", "").strip()
    return bool(_INF_BOUND.fullmatch(t))


def _strip_trailing_star(expr):
    """Strip surrounding $ and any trailing verification asterisk marker without touching inner * operators."""
    t = expr.strip()
    t = _END_STAR.sub("", t).strip()
    t = t.replace("$", "").strip()
    t = _END_STAR.sub("", t).strip()
    return re.sub(r"\^\s*$", "", t).strip()


_CALC_PREC = 80


def _token_ulp(num_str, scale=Decimal(1)):
    """1 ULP in the last printed decimal digit of num_str (times scale), or 0 for exact integers/fractions."""
    if "." not in num_str:
        return Decimal(0)
    d = len(num_str.split(".", 1)[1])
    with localcontext() as ctx:
        ctx.prec = _CALC_PREC
        return (Decimal(10) ** (-d)) * scale


def _parse_atomic_bound(expr):
    """Parse one atomic token under high precision, returning (Decimal, ULP) or (None, None)."""
    t = _COMPACT_FRAC.sub(r"\\\1{\2}{\3}", _strip_trailing_star(expr))
    t = re.sub(r"\\l?dots|\u2026|\\cdots|\.{3}", "", t).strip()
    t = re.sub(r"^(?:\\ge(?:q)?|\\le(?:q)?|\\approx|>=|<=|>|<|=|\\!|\\,|\\;|\s)+", "", t).strip()
    t = t.replace("{,}", "").replace("\\,", "")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    if not t or "\\infty" in t or "\u221e" in t:
        return None, None
    with localcontext() as ctx:
        ctx.prec = _CALC_PREC
        m = _SCALED_POW2.fullmatch(t)
        if m:
            scale = Decimal(2) ** int(m.group(2))
            return Decimal(m.group(1)) * scale, _token_ulp(m.group(1), scale)
        m = _SCI_EXPR.fullmatch(t)
        if m:
            scale = Decimal(10) ** int(m.group(2))
            return Decimal(m.group(1)) * scale, _token_ulp(m.group(1), scale)
        m = _POW2_EXPR.fullmatch(t)
        if m:
            return Decimal(2) ** int(m.group(1)), Decimal(0)
        m = _POW10_EXPR.fullmatch(t)
        if m:
            return Decimal(10) ** int(m.group(1)), Decimal(0)
        m = _FRAC_EXPR.fullmatch(t)
        if m and Decimal(m.group(2)) != 0:
            return Decimal(m.group(1)) / Decimal(m.group(2)), Decimal(0)
        m = _RATIO_POW.fullmatch(t)
        if m:
            exp = int(m.group(3) if m.group(3) is not None else m.group(4))
            return Decimal(m.group(1)) / (Decimal(m.group(2)) ** exp), Decimal(0)
        m = _RATIO_EXPR.fullmatch(t)
        if m and int(m.group(2)) != 0:
            return Decimal(m.group(1)) / Decimal(m.group(2)), Decimal(0)
        if re.fullmatch(r"-?\d+(?:\.\d+)?", t):
            return Decimal(t), _token_ulp(t)
    return None, None


def _parse_core_bound(expr):
    """Parse a bound expression chaining LHS = RHS or LHS \\approx RHS, returning (Decimal, ulp) or (None, None)."""
    t = expr.strip()
    if _EXISTENTIAL_CLAUSE.search(t.replace("$", "")):
        return None, None
    val, ulp = _parse_atomic_bound(t)
    if val is not None:
        return val, ulp
    parts = re.split(r"\\approx|\\le(?:q)?|\\ge(?:q)?|<=|>=|[=<>]", t)
    if len(parts) > 1:
        for part in parts:
            vp, up = _parse_atomic_bound(part)
            if vp is not None:
                return vp, up
    return None, None


def parse_bound_with_tol(expr):
    """Parse a bound cell (or README half) at high precision, returning (Decimal, ulp) or (None, None)."""
    t = expr.strip()
    paren_m = re.search(r"\(([^()]+)\)\s*$", t)
    paren_pair = (None, None)
    if paren_m:
        inner = re.sub(r"^(?:hence|exact|or|i\.e\.,?)\s+", "", paren_m.group(1).strip(), flags=re.I)
        if re.search(r"\d", inner) and not re.search(r"\b(?:unpublished|conjectured|heuristic)\b", inner, re.I):
            paren_pair = _parse_core_bound(inner)
        t_main = t[:paren_m.start()].strip()
    else:
        t_main = t
    v_main, u_val = _parse_core_bound(t_main)
    if v_main is not None:
        if paren_pair[0] is not None and re.search(r"\b(?:hence|exact)\b", paren_m.group(1), re.I):
            return paren_pair
        return v_main, u_val
    if paren_pair[0] is not None:
        return paren_pair
    return None, None


def parse_bound_value(expr):
    """Parse a bound cell (or single README half) to Decimal at high precision, or None."""
    return parse_bound_with_tol(expr)[0]


def parse_readme_cell_halves(cell):
    """Split 'certified (starred*)' into ((cert_txt, cert_val, cert_ulp), (star_txt, star_val, star_ulp))."""
    s = cell.strip()
    m = _PAREN_TAIL.match(s)
    if m:
        outer, inner = m.group(1).strip(), m.group(2).strip()
        if outer and _is_starred_paren(inner):
            if is_row_starred(outer):
                return (None, None, None), (outer, *parse_bound_with_tol(outer))
            return (outer, *parse_bound_with_tol(outer)), (inner, *parse_bound_with_tol(_strip_star_qual(inner)))
    if is_row_starred(s):
        return (None, None, None), (s, *parse_bound_with_tol(s))
    return (s, *parse_bound_with_tol(s)), (None, None, None)


def _norm_sym(txt):
    """Normalized form of a closed-form bound expression for symbolic equality matching."""
    t = _strip_trailing_star(_strip_star_qual(txt))
    t = re.sub(r"^(?:C\\?_\{?[\w]+\}?\s*)?(?:\\ge(?:q)?|\\le(?:q)?|\\approx|>=|<=|>|<|=|\s)+", "", t)
    return re.sub(r"\s+", "", t)


def _sym_lhs(raw):
    """Normalized symbolic expression before the first '=' or '\\approx'."""
    return _norm_sym(re.split(r"\\approx|=", raw, maxsplit=1)[0])


def _bound_table_sections(page_text):
    """Extract raw bound-table rows keyed by 'upper' / 'lower' along with header presence flags."""
    raw_rows = {"upper": [], "lower": []}
    has_table = {"upper": False, "lower": False}
    section = None
    in_bound = False
    for ln, line in enumerate(page_text.splitlines(), 1):
        st = line.strip()
        low = st.lower()
        if st.startswith("##"):
            section = ("upper" if "upper bound" in low else
                       "lower" if "lower bound" in low else None)
            in_bound = False
            continue
        if not st.startswith("|"):
            in_bound = False
            continue
        cl = [c.strip() for c in st.strip("|").split("|")]
        if len(cl) < 2:
            continue
        h0 = cl[0].lower()
        if h0 in _BOUND_HEADERS or h0.startswith("bound on "):
            in_bound = True
            if section:
                has_table[section] = True
            continue
        if set(cl[0]) <= set("- :"):
            continue
        if section is None or not in_bound:
            continue
        comments = " ".join(cl[2:]) if len(cl) >= 3 else ""
        raw_rows[section].append((ln, cl[0], comments))
    return raw_rows, has_table


def scan_page_bounds(page_text):
    """Return (parsed_rows_by_side, has_table_by_side) splitting hybrid rows and skipping excluded rows."""
    raw_rows, has_table = _bound_table_sections(page_text)
    parsed = {}
    for side, items in raw_rows.items():
        side_list = []
        for _, raw, comments in items:
            if is_excluded_row(comments):
                continue
            hm = _PAREN_TAIL.match(raw.strip())
            if hm:
                c_txt, s_txt = hm.group(1).strip(), hm.group(2).strip()
                if c_txt and _is_starred_paren(s_txt):
                    sv, su = parse_bound_with_tol(_strip_star_qual(s_txt))
                    if sv is not None:
                        cv, cu = parse_bound_with_tol(c_txt)
                        side_list.append((cv, cu, is_row_starred(c_txt), c_txt, is_infinity_bound(c_txt)))
                        side_list.append((sv, su, True, s_txt, is_infinity_bound(s_txt)))
                        continue
            val, ulp = parse_bound_with_tol(raw)
            side_list.append((val, ulp, is_row_starred(raw), raw, is_infinity_bound(raw)))
        parsed[side] = side_list
    return parsed, has_table


def _best_row(rows, side, unstarred_only=False):
    """Best parsed (value, ulp, starred, raw_text, is_inf) entry for one side, or None."""
    candidates = [
        item for item in rows
        if item[0] is not None and (not unstarred_only or not item[2])
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda item: item[0]) if side == "upper" else max(candidates, key=lambda item: item[0])


def cell_values(text):
    """Every number a cell or row denotes: decimals and simple fractions.

    Constant names are stripped first: "C_{20b}" must not contribute 20.
    """
    text = re.sub(r"C\\?_\{[^}]*\}", " ", text)
    text = re.sub(r"C\\?_[0-9a-z]+", " ", text)
    vals = set()
    for a, b in FRAC.findall(text):
        if int(b):
            vals.add(round(int(a) / int(b), 9))
    for a, b in RATIO.findall(text):
        if int(b):
            vals.add(round(int(a) / int(b), 9))
    for t in NUM.findall(text):
        vals.add(round(float(t), 9))
    for t in re.findall(r"(?<![\d.])(-?\d+)(?![\d.])", text):
        vals.add(round(float(t), 9))
    return vals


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
        if not rv or (rv & cv):
            continue                      # the newest row's value is in the cell
        out.append(("I2", where,
                    f"[{cid}] the {which} cell is a closed form, so W1, W6 and W7 cannot "
                    f"check it; compare by eye with the newest row, {row[:48]}"))
    return out


def _strictly_better(cand, ref, tol, side):
    """True if cand is strictly stronger than ref beyond rounding tolerance tol."""
    if tol == 0:
        return cand < ref if side == "upper" else cand > ref
    prec = max(_CALC_PREC, len(cand.as_tuple().digits), len(ref.as_tuple().digits)) + 20
    with localcontext() as ctx:
        ctx.prec = prec
        return (cand + tol < ref) if side == "upper" else (cand - tol > ref)


def certified_half_stale(cid, cells, page_text, where):
    """W7: the unmarked half of the cell must match the best unmarked row on the page."""
    out = []
    rows, _ = scan_page_bounds(page_text)
    for which, cell in (("lower", cells[1]), ("upper", cells[2])):
        best = _best_row(rows[which], which, unstarred_only=True)
        if best is None:
            continue
        (_, cert_val, cert_ulp), _ = parse_readme_cell_halves(cell)
        if cert_val is None:
            continue
        best_v, best_ulp, _, best_raw, _ = best
        with localcontext() as ctx:
            ctx.prec = _CALC_PREC
            tol = max(cert_ulp, best_ulp) * Decimal("1.0001")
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
            lhs = _sym_lhs(cert_txt)
            if lhs and any(_sym_lhs(raw) == lhs for _, _, raw in finite_unstarred):
                continue
        if cert_val is None or not all(v is not None for v, _, _ in finite_unstarred):
            continue
        best_v, best_ulp, best_raw = (min(finite_unstarred, key=lambda item: item[0]) if which == "upper"
                                      else max(finite_unstarred, key=lambda item: item[0]))
        if _HAS_ELLIPSIS.search(best_raw):
            factor = Decimal("1.0001") if (which == "lower") == (best_v >= 0) else Decimal(0)
        else:
            factor = Decimal("0.5001")
        with localcontext() as ctx:
            ctx.prec = _CALC_PREC
            tol = best_ulp * factor
        if _strictly_better(cert_val, best_v, tol, which):
            out.append(("W8", where, f"[{cid}] README certified {which} bound {cert_txt} is stronger than "
                                     f"every unasterisked row on the page (best: {best_raw})"))
    return out


def unstarred_unverified_prose(page_text, rel):
    """W9: an unasterisked bound row stating it is unverified, or any row contradicting itself on replay status."""
    out = []
    raw_rows, _ = _bound_table_sections(page_text)
    for side in ("upper", "lower"):
        for ln, raw_cell, comments in raw_rows[side]:
            if not _has_any_star(raw_cell):
                m = UNVERIFIED_PROSE.search(comments)
                if m:
                    phrase = next((g for g in m.groups() if g), m.group(0)).strip()
                    out.append(("W9", f"{rel}:{ln}",
                                f"row is unasterisked, but its comment still says {phrase!r} "
                                f"(update the prose or restore the asterisk)"))
                    continue
            m_pend = _STILL_UNREPLAYED.search(comments)
            if m_pend:
                cleaned = _NEG_REPLAY.sub("", _STILL_UNREPLAYED.sub("", comments))
                m_rec = _RECORDED_REPLAY.search(cleaned)
                if m_rec:
                    out.append(("W9", f"{rel}:{ln}",
                                f"row comment contradicts itself: states both {m_pend.group(0)!r} "
                                f"and {m_rec.group(0)!r} (narrow the pending clause)"))
    return out


def repeated_progress(lines):
    """E8: an entry under "## Recent progress" that appears more than once, verbatim."""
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
            out.append(("E8", f"README.md:{ln + 1}",
                        f"Recent progress entry repeats README.md:{seen[line]} verbatim"))
        else:
            seen[line] = ln + 1
    return out


def missing_from_readme(cid, cells, page_text, where):
    """W6: the page has a strictly better bound than the README cell records."""
    out = []
    rows, _ = scan_page_bounds(page_text)
    for which, cell in (("lower", cells[1]), ("upper", cells[2])):
        best = _best_row(rows[which], which, unstarred_only=False)
        if best is None:
            continue
        best_v, best_ulp, best_st, best_raw, _ = best
        (cert_txt, cert_val, cert_ulp), (star_txt, star_val, star_ulp) = parse_readme_cell_halves(cell)
        target_txt, target_val = (star_txt, star_val) if best_st else (cert_txt, cert_val)
        if target_txt is not None and target_val is None:
            sym = _norm_sym(target_txt)
            if sym and sym == _sym_lhs(best_raw):
                continue  # best row already matches the unparsed closed-form half
        shown = [(v, u) for v, u in ((cert_val, cert_ulp), (star_val, star_ulp)) if v is not None]
        if not shown:
            continue
        readme_best_v, readme_best_u = (min(shown, key=lambda item: item[0]) if which == "upper"
                                        else max(shown, key=lambda item: item[0]))
        with localcontext() as ctx:
            ctx.prec = _CALC_PREC
            tol = max(readme_best_u, best_ulp) * Decimal("1.0001")
        if _strictly_better(best_v, readme_best_v, tol, which):
            mark = "*" if best_st else ""
            shown_v = f"{best_v:.15g}" if len(best_v.as_tuple().digits) > 32 else str(best_v)
            out.append(("W6", where, f"[{cid}] page has a better {which} bound {best_raw} ({shown_v}{mark}) than the "
                                     f"README cell records"))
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


def main(root):
    problems = []
    readme_path = os.path.join(root, "README.md")
    const_dir = os.path.join(root, "constants")
    readme = open(readme_path, encoding="utf-8").read().splitlines()
    problems += conflict_markers(readme_path, "README.md")
    problems += control_damage(readme_path, "README.md")
    problems += repeated_progress(readme)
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
            page_text = open(path, encoding="utf-8").read()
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
        problems += page_damage(os.path.join(const_dir, fname), rel)
        problems += unstarred_unverified_prose(text, rel)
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

    problems += label_letters(readme, sorted(seen_id))

    order = {"E": 0, "W": 1, "I": 2}
    problems.sort(key=lambda p: (order[p[0][0]], p[0], p[1]))
    for level, where, msg in problems:
        print(f"{level}  {where}: {msg}")
    counts = {k: sum(1 for p in problems if p[0][0] == k) for k in "EWI"}
    print(f"\n{counts['E']} errors, {counts['W']} warnings, {counts['I']} notes")
    return 1 if counts["E"] else 0


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..")))
