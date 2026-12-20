#!/usr/bin/env python3
"""Keep the README's bound cells numerically in step with the constant pages.

Not a generator. The README's bound cells are *editorial*, not a mechanical
projection of the pages: of 292 cell halves, 145 carry the page's raw bound
text and 123 deliberately differ -- "\\frac{4}{3} = 1.3333\\dots" is condensed
to 1.33334, exact-ratio parentheticals are dropped, and some closed forms are
kept because "\\frac{2\\sqrt{2}}{3}" reads better than 0.9428090416. Generating
the table would either impose one rule on all of that or need a per-cell
override list, which is the README again under another name.

So this tool maintains the one thing that must not drift -- each half's
*value* -- and leaves the presentation alone. A half written as a bare decimal
is rewritten in place; a half written as a closed form is reported for a human,
because replacing its digits could contradict the form beside them.

  python scripts/sync_readme.py            # report only (exit 1 if anything stale)
  python scripts/sync_readme.py --fix      # rewrite the bare-decimal halves

Deliberately not part of the merge gate: check_pages.py's W1/W6/W7 already warn
about staleness, and this only changes how it gets fixed.
"""
import os
import re
import sys
from decimal import Decimal, localcontext

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bounds

# Cells deliberately left behind their page. --fix must never touch these.
HELD = {
    # 13a's asterisked upper row is disputed in issue #842, and main carries the
    # resulting W6 on purpose until that is settled. See MAINTENANCE.md.
    ("13a", "upper", "starred"),
}

LABEL = re.compile(r"^\| \[([0-9]+[a-z]?)\]\(https://[^)]*/constants/([0-9]+[a-z])\.html\)")
BARE = re.compile(r"^(?P<pre>[<>]?=?\s*\$?\s*[<>]?\s*)(?P<num>\d+(?:\.\d+)?)(?P<post>\$?\\?\*?)$")
CALC_PREC = 80


def _better(cand, ref, tol, side):
    """Same precision scaling as check_pages._strictly_better.

    A fixed precision is wrong here: 80a and 16a carry 100-digit bounds, and at
    80 digits "ref + tol" rounds to just under an equal "cand", so an unchanged
    cell reads as stale. Scale to the operands.
    """
    with localcontext() as ctx:
        ctx.prec = max(CALC_PREC, len(cand.as_tuple().digits),
                       len(ref.as_tuple().digits)) + 20
        return (cand < ref - tol) if side == "upper" else (cand > ref + tol)


def stale_halves(readme_text, page_of):
    """Yield (cid, side, which_half, half_text, page_best_raw, page_best_val, fixable)."""
    for line in readme_text.replace("\r\n", "\n").split("\n"):
        m = LABEL.match(line)
        if not m:
            continue
        cid = m.group(2)
        page = page_of.get(cid)
        if page is None:
            continue
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 5:
            continue
        rows, _ = bounds.scan_page_bounds(page)
        for side, cell in (("lower", cells[3]), ("upper", cells[4])):
            (ct, cv, cu), (st, sv, su) = bounds.parse_readme_cell_halves(cell)
            for which, txt, val, ulp, unstarred_only in (
                ("certified", ct, cv, cu, True),
                ("starred", st, sv, su, False),
            ):
                if txt is None or val is None:
                    continue
                best = bounds.best_row(rows[side], side, unstarred_only=unstarred_only)
                if best is None:
                    continue
                best_v, best_ulp, best_st, best_raw, _inf = best
                if unstarred_only and best_st:
                    continue
                if not unstarred_only and not best_st:
                    continue   # overall best is certified; the certified half owns it
                with localcontext() as ctx:
                    ctx.prec = CALC_PREC
                    tol = max(ulp or Decimal(0), best_ulp or Decimal(0)) * Decimal("1.0001")
                if _better(best_v, val, tol, side):
                    held = (cid, side, which) in HELD
                    yield (cid, side, which, txt, best_raw, best_v,
                           bool(BARE.match(txt.strip())) and not held)


def apply_fix(readme_text, items):
    """Rewrite each fixable half's decimal in place. Returns (text, n_fixed)."""
    out = readme_text
    n = 0
    for cid, side, which, txt, best_raw, best_v, fixable in items:
        if not fixable:
            continue
        m = BARE.match(txt.strip())
        new_num = bounds.parse_bound_value(best_raw)
        if new_num is None:
            continue
        replacement = "%s%s%s" % (m.group("pre"), new_num, m.group("post"))
        if out.count(txt) != 1:
            continue          # ambiguous, leave it for a human
        out = out.replace(txt, replacement)
        n += 1
    return out, n


def main(root="."):
    page_of = {}
    cdir = os.path.join(root, "constants")
    for fn in sorted(os.listdir(cdir)):
        if fn.endswith(".md"):
            with open(os.path.join(cdir, fn), encoding="utf-8") as fh:
                page_of[fn[:-3]] = fh.read()
    rpath = os.path.join(root, "README.md")
    with open(rpath, "rb") as fh:
        raw = fh.read().decode("utf-8")
    items = list(stale_halves(raw, page_of))
    fixable = [i for i in items if i[6]]
    manual = [i for i in items if not i[6]]
    for cid, side, which, txt, best_raw, best_v, fx in items:
        print("%-5s %-5s %-9s README %-26s page has %s%s"
              % (cid, side, which, txt[:26], str(best_v)[:24],
                 "" if fx else ("   [held on purpose]" if (cid, side, which) in HELD
                                else "   [needs a human]")))
    print("\n%d stale cell halves: %d rewritable in place, %d need a human"
          % (len(items), len(fixable), len(manual)))
    if "--fix" in sys.argv and fixable:
        new, n = apply_fix(raw, items)
        with open(rpath, "wb") as fh:
            fh.write(new.encode("utf-8"))
        print("rewrote %d" % n)
        return 0
    return 1 if items else 0


if __name__ == "__main__":
    sys.exit(main(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")))
