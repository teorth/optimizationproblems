r"""Reading a bound: the parsing layer shared by the gate, the review pass and the audits.

Nothing here reports a problem or touches the filesystem. It answers only
questions of the form "what does this cell say?" -- what number, to what
precision, carrying an asterisk or not, and which rows a page's bound tables
hold. Every judgement about whether an answer is *wrong* belongs to a caller:

  * ``check_pages.py``  -- the merge gate, structural checks only
  * ``triage.py``       -- the pull request review pass
  * ``audit_prose.py``  -- the occasional prose audit
  * ``audit_approx.py`` -- the occasional rounding audit

The split exists because ``triage.py`` reads bound cells too, and had its own
float-based copy of part of this in ``plain()``. A second parser is worse than
none: two readings of the same cell that disagree turn a check into a coin
toss. Scale factors are the concrete case -- a bound written $2^{-20}$ or
$6.1 \times 10^{-5}$ has to keep its magnitude, and triage's copy drops it, so
a claim of $0.6869 \cdot 2^{-20}$ reads as $0.6869$ and compares against the
wrong cell entirely. Open pull request #678 replaces that copy with this
module; until it lands the duplication is still there, and this is the side to
trust.

Decimal throughout, at ``CALC_PREC`` digits. A bound is a claim about a real
number and float rounding has already cost this repository two corrections, so
nothing here goes through float.

Pure Python 3 standard library.
"""
import re
from decimal import Decimal, localcontext


# The sign is part of the bound. Without it, README `-1.25` and page `1.25` compare equal.
NUM = re.compile(r"(?<![\w.])-?\d+\.\d+")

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
_NEG_WITHDRAWN = re.compile(
    r"\b(?:not|never)\s+(?:been\s+)?withdrawn\b"
    # "superseding withdrawn 1.40 submission" describes the row this one
    # REPLACES, not this row. Without this alternation 1a's $1.43*$ lower
    # row was excluded from every bound check -- the only row repo-wide
    # that the phrasing caught, and silently. From #941 by @kvnloo.
    r"|\bsuperseding\s+(?:an?\s+|the\s+)?withdrawn\b",
    re.I)
UNCONDITIONAL_PREFIX = re.compile(r"^\s*\*{0,2}unconditional\b", re.I)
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


HAS_ELLIPSIS = re.compile(r"\\l?dots|\u2026|\\cdots|\.{3}")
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


def has_any_star(cell):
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


CALC_PREC = 80


def _token_ulp(num_str, scale=Decimal(1)):
    """1 ULP in the last printed decimal digit of num_str (times scale), or 0 for exact integers/fractions."""
    if "." not in num_str:
        return Decimal(0)
    d = len(num_str.split(".", 1)[1])
    with localcontext() as ctx:
        ctx.prec = CALC_PREC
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
        ctx.prec = CALC_PREC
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


def norm_sym(txt):
    """Normalized form of a closed-form bound expression for symbolic equality matching."""
    t = _strip_trailing_star(_strip_star_qual(txt))
    t = re.sub(r"^(?:C\\?_\{?[\w]+\}?\s*)?(?:\\ge(?:q)?|\\le(?:q)?|\\approx|>=|<=|>|<|=|\s)+", "", t)
    return re.sub(r"\s+", "", t)


def sym_lhs(raw):
    """Normalized symbolic expression before the first '=' or '\\approx'."""
    return norm_sym(re.split(r"\\approx|=", raw, maxsplit=1)[0])


_BARE_SEPARATOR = re.compile(r"\s*:?-{3,}:?\s*(?:\|\s*:?-{3,}:?\s*)+$")


def with_outer_pipes(text):
    """Give each table written without outer pipes, as on 22c, a leading "|" on every row.

    kramdown accepts both styles. A table is recognised by its separator row, so
    prose holding a "|" is left alone, and line numbers do not change.
    """
    lines = text.splitlines()
    for i, line in enumerate(lines):
        if i and "|" in lines[i - 1] and _BARE_SEPARATOR.match(line):
            j = i - 1
            while j < len(lines) and "|" in lines[j]:
                if not lines[j].lstrip().startswith("|"):
                    lines[j] = "|" + lines[j]
                j += 1
    return "\n".join(lines)


def bound_table_sections(page_text):
    """Extract raw bound-table rows keyed by 'upper' / 'lower' along with header presence flags."""
    raw_rows = {"upper": [], "lower": []}
    has_table = {"upper": False, "lower": False}
    section = None
    in_bound = False
    for ln, line in enumerate(with_outer_pipes(page_text).splitlines(), 1):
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
    raw_rows, has_table = bound_table_sections(page_text)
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


def best_row(rows, side, unstarred_only=False):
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
