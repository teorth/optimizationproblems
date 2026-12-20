#!/usr/bin/env python3
"""Hold the README's bound cells to at most 10 significant figures.

The index table is read at a glance; the constant's own page is the record.
Before this script ran, 102 of 146 rows carried a cell wider than ten digits
and the upper-bound column was 193 characters across, which no terminal and
no reasonable browser width renders as a table.

Rounding direction is not cosmetic. A shortened cell must still be *true*,
so a decimal that is itself the bound rounds AWAY from the true value --
upper bounds toward +infinity, lower bounds toward -infinity -- exactly the
standing convention for a bare decimal. The pay-off is visible on 16 and 80,
whose two columns hold the same hundred-digit value: rounding away turns
them into a correct two-sided enclosure instead of two identical numbers.
Rounding to nearest would have published a bound nobody proved.

Three rules, by what the decimal *is*:

  AWAY     it is the bound, or a parenthetical bound, or the coefficient of
           a positive power (0.7406877629 \\cdot 2^{-14} grows with the
           coefficient, so away is still away).
  NEAREST  it restates a closed form after \\approx. This is not an assertion
           of a bound, and the repo deliberately rounds these to nearest.
  REFUSE   it sits directly after a minus sign, where the direction inverts:
           in $1 - 4.91392793 \\times 10^{-9}$ a weaker upper bound needs a
           SMALLER coefficient. None currently exceed ten figures; the script
           refuses them anyway so that stays true when one does.

Abbreviating never makes a cell read as stale to sync_readme.py: rounding
away lands strictly inside the cell's own ulp, which is that script's
tolerance. The two are consistent by construction, not by coincidence.

Usage:
  python3 scripts/abbrev_readme.py          # report, exit 1 if any cell is long
  python3 scripts/abbrev_readme.py --fix    # rewrite README.md in place
"""

import argparse
import re
import sys
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_EVEN, localcontext

SIG = 10

ROW = re.compile(r"^\| \[([0-9]+[a-z]?)\]\(")
# README line 15 is "| Number | Description | Best lower bound | Best upper bound |".
# Lower comes FIRST. Getting this backwards rounds every bound toward the true
# value and publishes bounds nobody proved, so it is named once, here.
COLUMNS = ((3, "lower"), (4, "upper"))
DECIMAL = re.compile(r"\d+\.\d+")
# A decimal restating a closed form: "\approx 3.4142135624", "\approx $0.85..."
APPROX = re.compile(r"\\approx\s*\$?\s*$")
# A decimal directly after a minus sign, where rounding direction inverts.
MINUS = re.compile(r"-\s*$")

AWAY, NEAREST, REFUSE = "away", "nearest", "refuse"


def classify(before):
    """Which rounding rule applies to a decimal with this text before it."""
    if APPROX.search(before):
        return NEAREST
    if MINUS.search(before):
        return REFUSE
    return AWAY


def shorten(text, side, rule, sig=SIG):
    """Round text to sig significant figures under rule. None if already short."""
    value = Decimal(text)
    if len(value.as_tuple().digits) <= sig:
        return None
    if rule is NEAREST:
        rounding = ROUND_HALF_EVEN
    elif side == "upper":
        rounding = ROUND_CEILING
    else:
        rounding = ROUND_FLOOR
    with localcontext() as ctx:
        ctx.prec = len(value.as_tuple().digits) + sig
        short = value.quantize(Decimal(1).scaleb(value.adjusted() - sig + 1),
                               rounding=rounding)
    # Guard the whole point of the exercise: an AWAY bound must not tighten.
    if rule is AWAY:
        assert short >= value if side == "upper" else short <= value, (text, side)
    return format(short, "f")


def rewrite_cell(cell, side, sig=SIG):
    """Return (new_cell, changes, refused) for one bound half."""
    out, last, changes, refused = [], 0, [], []
    for m in DECIMAL.finditer(cell):
        rule = classify(cell[:m.start()])
        if rule is REFUSE:
            if len(Decimal(m.group(0)).as_tuple().digits) > sig:
                refused.append(m.group(0))
            continue
        short = shorten(m.group(0), side, rule, sig)
        if short is None:
            continue
        out.append(cell[last:m.start()])
        out.append(short)
        last = m.end()
        changes.append((m.group(0), short, rule))
    out.append(cell[last:])
    return "".join(out), changes, refused


PAREN = re.compile(r"^(?P<main>.*?)\s*\((?P<paren>[^()]*)\)\s*$")


def _bare(text):
    """Cell text with marker and math delimiters stripped, for comparison."""
    return re.sub(r"\s+", "", text.replace("$", "")
                  .replace(chr(92) + "*", "").replace("*", ""))


def drop_collapsed_paren(cell):
    """Remove a parenthetical that abbreviation has made redundant.

    Rounding to ten figures can erase an improvement that lived in the
    eleventh, leaving "0.001648779435 (0.001648779435*)". The standing
    convention already says the parenthetical disappears when the asterisked
    value is weaker or *equal*, and where the main value is itself asterisked
    this leaves the best asterisked value alone -- the form the convention
    prescribes for a page with no unasterisked row (21c). The finer value is
    still on the page; only the index stops repeating it.
    """
    m = PAREN.match(cell.strip())
    if not m or not m.group("main").strip():
        return cell, None
    if _bare(m.group("main")) != _bare(m.group("paren")):
        return cell, None
    lead = cell[:len(cell) - len(cell.lstrip())]
    trail = cell[len(cell.rstrip()):]
    return lead + m.group("main").strip() + trail, m.group("paren")


def scan(text, sig=SIG):
    """Yield (cid, side, old_line, new_line, changes, refused) per changed row."""
    for line in text.split("\n"):
        m = ROW.match(line)
        if not m:
            continue
        cells = line.split("|")
        changes, refused, new = [], [], list(cells)
        for index, side in COLUMNS:
            if index >= len(cells):
                continue
            fixed, got, no = rewrite_cell(cells[index], side, sig)
            fixed, dropped = drop_collapsed_paren(fixed)
            if dropped is not None:
                got.append((dropped, "(dropped as redundant)", "collapsed"))
            new[index] = fixed
            changes.extend((side,) + c for c in got)
            refused.extend((side, r) for r in no)
        joined = "|".join(new)
        if joined != line or refused:
            yield m.group(1), line, joined, changes, refused


PLAIN = re.compile(r"^\s*\$?\s*([0-9]+\.[0-9]+)\$?\s*(?:\(|$)")


def enclosure(line):
    """(lower, upper) when a row leads with a plain decimal in both columns.

    A lower bound above its upper bound is impossible, so this is a cheap
    total check that the two columns have not been read in the wrong order.
    """
    cells = line.split("|")
    if len(cells) <= 4:
        return None
    lo, hi = (PLAIN.match(cells[i]) for i, _ in COLUMNS)
    if not (lo and hi):
        return None
    return Decimal(lo.group(1)), Decimal(hi.group(1))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--fix", action="store_true", help="rewrite README.md in place")
    ap.add_argument("--sig", type=int, default=SIG, metavar="N")
    ap.add_argument("--path", default="README.md")
    a = ap.parse_args(argv)

    with open(a.path, encoding="utf-8", newline="") as fh:
        text = fh.read()
    newline = "\r\n" if "\r\n" in text else "\n"
    body = text.replace("\r\n", "\n")

    for line in body.split("\n"):
        pair = enclosure(line) if ROW.match(line) else None
        if pair and pair[0] > pair[1]:
            print("BEFORE: [%s] lower %s exceeds upper %s -- columns misread?"
                  % (ROW.match(line).group(1), pair[0], pair[1]))
            return 2

    results = list(scan(body, a.sig))
    total = sum(len(c) for _, _, _, c, _ in results)
    refused = [(cid, s, r) for cid, _, _, _, no in results for s, r in no]

    for cid, _, _, changes, _ in results:
        for side, old, short, rule in changes:
            print("  [%-5s] %-5s %-9s %s -> %s" % (cid, side, rule, old, short))
    for cid, side, value in refused:
        print("  [%-5s] %-5s REFUSED   %s (direction inverts after a minus sign)"
              % (cid, side, value))

    print("\n%d numbers over %d significant figures in %d rows; %d refused."
          % (total, a.sig, len(results), len(refused)))

    if not a.fix:
        if total or refused:
            print("Run with --fix to rewrite. Refused cells need a human.")
            return 1
        return 0

    for _, old, new, _, _ in results:
        pair = enclosure(new)
        if pair and pair[0] > pair[1]:
            print("AFTER: [%s] lower %s would exceed upper %s -- refusing to write"
                  % (ROW.match(new).group(1), pair[0], pair[1]))
            return 2
        body = body.replace(old, new, 1)
    with open(a.path, "w", encoding="utf-8", newline="") as fh:
        fh.write(body.replace("\n", newline) if newline == "\r\n" else body)
    print("Rewrote %s." % a.path)
    return 1 if refused else 0


if __name__ == "__main__":
    sys.exit(main())
