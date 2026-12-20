"""Tests for sync_readme.py.

Every case here is one the tool got wrong, or nearly did, on 19 December 2026.

The precision case is the important one. The first version compared at a fixed
80 digits, so for 80a and 16a -- which carry 100-digit bounds -- "ref + tol"
rounded to just under an equal "cand" and an unchanged cell read as stale. That
is a false "your README is behind" sent to a maintainer, which is worse than no
tool, and it happened because the comparison was reimplemented here instead of
borrowing the precision scaling check_pages._strictly_better already had.

Run:  python scripts/test_sync_readme.py
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sync_readme  # noqa: E402


def _page(upper_rows="", lower_rows=""):
    return (
        "# C_x\n\n## Known upper bounds\n\n"
        "| Bound | Reference | Comments |\n| --- | --- | --- |\n" + upper_rows +
        "\n## Known lower bounds\n\n"
        "| Bound | Reference | Comments |\n| --- | --- | --- |\n" + lower_rows
    )


def _readme(cid, lower, upper):
    return ("| Number | Description | Best lower bound | Best upper bound |\n"
            "| --- | --- | --- | --- |\n"
            "| [%s](https://teorth.github.io/optimizationproblems/constants/%s.html)"
            " | A constant | %s | %s |\n" % (cid.rstrip("a"), cid, lower, upper))


def test_equal_hundred_digit_bound_is_not_stale():
    """The 80a false positive: a 100-digit cell equal to its page row."""
    d = "0.8330785997395792336890868932669659080521327502626644995121153545894613629680905334138135980275498722"
    page = _page(lower_rows="| $> %s$* | [R] | x |\n" % d)
    out = list(sync_readme.stale_halves(_readme("80a", ">0 (%s*)" % d, "0.9"), {"80a": page}))
    assert out == [], out


def test_extra_digits_within_the_cells_own_ulp_are_not_stale():
    """Quoting fewer digits is less precise, not wrong.

    Asserted the other way round at first. A cell showing 98 digits beside a
    page row showing 100 of the same number differs by less than the cell's own
    last place, and for "> x" the shorter decimal is still a true claim. The
    tolerance is the cell's ulp for exactly this reason, so this must not be
    reported -- a maintainer told to "update" such a cell has been told nothing.
    """
    short = "0.83307859973957923368908689326696590805213275026266449951211535458946136296809053341381359802754987"
    page = _page(lower_rows="| $> %s99$* | [R] | x |\n" % short)
    out = list(sync_readme.stale_halves(_readme("80a", ">0 (%s*)" % short, "0.9"), {"80a": page}))
    assert out == [], out


def test_a_genuinely_stronger_lower_bound_is_stale():
    page = _page(lower_rows="| $> 0.8340$* | [R] | x |\n")
    out = list(sync_readme.stale_halves(_readme("80a", ">0 (0.8330*)", "0.9"), {"80a": page}))
    assert len(out) == 1, out
    assert out[0][1:3] == ("lower", "starred"), out[0]
    assert out[0][6] is True, out[0]


def test_bare_decimal_is_fixable_and_closed_form_is_not():
    page = _page(upper_rows="| $0.5$* | [R] | x |\n")
    bare = list(sync_readme.stale_halves(_readme("9z", "0.1", "0.9 (0.7*)"), {"9z": page}))
    assert len(bare) == 1 and bare[0][6] is True, bare
    closed = list(sync_readme.stale_halves(
        _readme("9z", "0.1", r"0.9 ($\frac{7}{10}$\*)"), {"9z": page}))
    assert len(closed) == 1 and closed[0][6] is False, closed


def test_held_cell_is_never_fixable():
    """13a's disputed row: reported, but --fix must refuse it."""
    page = _page(upper_rows="| $0.2463322372010956543928$* | [R] | x |\n")
    out = list(sync_readme.stale_halves(_readme("13a", "0.1", "0.3 (0.2567004688*)"), {"13a": page}))
    assert len(out) == 1, out
    assert out[0][6] is False, "a held cell must not be reported fixable"
    assert ("13a", "upper", "starred") in sync_readme.HELD


def test_apply_fix_rewrites_only_the_decimal():
    page = _page(upper_rows="| $0.5$* | [R] | x |\n")
    raw = _readme("9z", "0.1", "0.9 (0.7*)")
    items = list(sync_readme.stale_halves(raw, {"9z": page}))
    new, n = sync_readme.apply_fix(raw, items)
    assert n == 1, n
    assert "(0.5*)" in new and "(0.7*)" not in new, new
    assert "0.9 (" in new, "the certified half must be untouched"


if __name__ == "__main__":
    mod = sys.modules[__name__]
    names = [n for n in dir(mod) if n.startswith("test_")]
    for n in sorted(names):
        getattr(mod, n)()
        print("ok  %s" % n)
    print("%d passed" % len(names))
