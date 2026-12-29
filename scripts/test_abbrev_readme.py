"""Tests for abbrev_readme.py.

The case that matters is the column order. README line 15 reads
"| Number | Description | Best lower bound | Best upper bound |" -- lower
FIRST -- and the first version of the tool assumed upper first. Every one of
the 84 bounds it rounded was therefore rounded *toward* the true value, which
would have published 84 bounds nobody proved. The per-value assertion inside
shorten() did not catch it, because it checked the value against the same
wrong assumption. Only an invariant that does not depend on the assumption
catches that class of error, which is why enclosure() exists and is tested
here: a lower bound above its upper bound is impossible, whatever the tool
believes about column order.

Run:  python scripts/test_abbrev_readme.py
"""
import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import abbrev_readme  # noqa: E402

HEAD = ("| Number | Description | Best lower bound | Best upper bound |\n"
        "| --- | --- | --- | --- |\n")


def _readme(lower, upper, cid="9"):
    return HEAD + ("| [%s](https://teorth.github.io/optimizationproblems/"
                   "constants/%sa.html) | desc | %s | %s |\n" % (cid, cid, lower, upper))


def _row(text):
    return [l for l in text.split("\n") if l.startswith("| [")][0]


def _fix(lower, upper):
    out = _readme(lower, upper)
    for _, old, new, _, _ in abbrev_readme.scan(out):
        out = out.replace(old, new, 1)
    return _row(out).split("|")[3].strip(), _row(out).split("|")[4].strip()


def test_lower_rounds_down_and_upper_rounds_up():
    """Away from the true value: the only direction that stays true."""
    lo, hi = _fix("0.302825279490987594", "0.302825279490987594")
    assert lo == "0.3028252794", lo
    assert hi == "0.3028252795", hi


def test_identical_columns_become_a_valid_enclosure():
    """16 and 80 hold the same hundred-digit value in both columns."""
    v = "0.833078599739579233689086893266965908052132750262664499512116"
    lo, hi = _fix(v, v)
    assert lo == "0.8330785997" and hi == "0.8330785998", (lo, hi)
    assert float(lo) < float(v) < float(hi), "the enclosure must still hold"


def test_a_shortened_bound_is_never_stronger_than_the_real_one():
    """The whole point. Check both sides against the true value."""
    for side, value in (("lower", "1.4512995671364282871"),
                        ("upper", "1.4512995671364282871")):
        short = abbrev_readme.shorten(value, side, abbrev_readme.AWAY)
        if side == "lower":
            assert float(short) <= float(value), (side, short)
        else:
            assert float(short) >= float(value), (side, short)


def test_approx_restating_a_closed_form_rounds_to_nearest():
    """$2+\\sqrt{2}\\approx 3.4142135624$ is a reader aid, not an assertion."""
    cell = "$2+\\sqrt{2}\\approx 3.4142135624$"
    new, changes, refused = abbrev_readme.rewrite_cell(cell, "upper")
    assert "3.414213562" in new, new
    assert changes[0][2] is abbrev_readme.NEAREST, changes
    assert not refused


def test_a_decimal_after_a_minus_sign_is_refused():
    """In $1 - c\\times10^{-9}$ a weaker upper bound needs a SMALLER c."""
    cell = "$1 - 4.9139279312345 \\times 10^{-9}$"
    new, changes, refused = abbrev_readme.rewrite_cell(cell, "upper")
    assert new == cell, "refused decimals must be left exactly as they were"
    assert not changes and refused == ["4.9139279312345"], (changes, refused)


def test_a_coefficient_of_a_positive_power_is_still_rounded_away():
    """0.74... * 2^-14 grows with the coefficient, so away is still away."""
    new, changes, _ = abbrev_readme.rewrite_cell(
        "$0.7406877629353 \\cdot 2^{-14}$", "upper")
    assert "0.7406877630" in new, new
    assert changes[0][2] is abbrev_readme.AWAY


def test_redundant_parenthetical_is_dropped_but_a_real_one_is_kept():
    gone, _ = abbrev_readme.drop_collapsed_paren("0.001648779435 (0.001648779435*)")
    assert gone == "0.001648779435", gone
    # Both halves asterisked: the convention's "no unasterisked row" form.
    gone, _ = abbrev_readme.drop_collapsed_paren(">0.2306073618* (>0.2306073618*)")
    assert gone == ">0.2306073618*", gone
    kept, dropped = abbrev_readme.drop_collapsed_paren("0.001524 (0.00152415*)")
    assert dropped is None and kept == "0.001524 (0.00152415*)", kept


def test_short_numbers_are_untouched():
    lo, hi = _fix("0.3024", "$\\frac{31}{50} = 0.62$ (0.605*)")
    assert lo == "0.3024", lo
    assert hi == "$\\frac{31}{50} = 0.62$ (0.605*)", hi


def test_enclosure_catches_a_swapped_column_order():
    """The invariant that would have caught the original bug."""
    good = _row(_readme("0.3028252794", "0.3028252795"))
    lo, hi = abbrev_readme.enclosure(good)
    assert lo < hi, (lo, hi)
    swapped = _row(_readme("0.3028252795", "0.3028252794"))
    lo, hi = abbrev_readme.enclosure(swapped)
    assert lo > hi, "a lower bound above its upper bound must be detectable"


def test_main_refuses_to_write_when_a_row_is_inconsistent(tmp="_abbrev_tmp.md"):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), tmp)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(_readme("0.30282527954", "0.30282527941"))
    try:
        # Capture the tool's own "BEFORE: ... exceeds upper" message: printed to
        # stdout it opened the daily report's Tests block looking like a real
        # inversion on main (28 Dec). Assert on it instead of letting it leak.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = abbrev_readme.main(["--fix", "--path", path])
        assert rc == 2, "an impossible enclosure must stop the write"
        assert "exceeds upper" in out.getvalue(), out.getvalue()
        with open(path, encoding="utf-8") as fh:
            assert "0.30282527954" in fh.read(), "nothing may be written"
    finally:
        os.remove(path)


if __name__ == "__main__":
    mod = sys.modules[__name__]
    names = [n for n in dir(mod) if n.startswith("test_")]
    for n in sorted(names):
        getattr(mod, n)()
        print("ok  %s" % n)
    print("%d passed" % len(names))
