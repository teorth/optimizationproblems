#!/usr/bin/env python3
r"""Tests for W14: a bound cell or progress entry whose math renders as literal text.

The defect this exists for shipped in #1245. Its bound cell read

    | $\ge 1/4 = 0.25 | [Tir2026-23b-v2] | ... |

-- a single dollar sign -- and the gate reported nothing on the line, while W6
and W7 both fired *using* it, parsing 0.25 as a valid bound and comparing it
against the README. The same branch lost the `$C\_` prefix from its progress
entry, which is the identical defect with *zero* dollar signs, so parity alone
does not catch it and the macro-outside-math test is not optional.

Run via scripts/test_all.py.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from check_pages import (  # noqa: E402
    _literal_math, _math_split, literal_math_progress, literal_math_rows,
)

UPPER = "## Known upper bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n"
LOWER = "## Known lower bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n"


def _page(rows, heading=LOWER):
    return heading + "".join(rows)


def test_an_unclosed_dollar_in_a_bound_cell_is_flagged():
    page = _page([r"| $\ge 1/4 = 0.25 | [Tir2026-23b-v2] | a verifier ran |" + "\n"])
    hits = literal_math_rows(page, "constants/23b.md")
    assert len(hits) == 1, hits
    assert hits[0][0] == "W14"
    assert "unclosed" in hits[0][2]


def test_a_well_formed_cell_is_silent():
    page = _page([r"| $\ge 1/4 = 0.25$ | [Tir2026-23b-v2] | a verifier ran |" + "\n"])
    assert literal_math_rows(page, "constants/23b.md") == []


def test_a_progress_entry_that_lost_its_math_prefix_is_flagged():
    entry = (r"- [23b](https://teorth.github.io/optimizationproblems/constants/23b.html) "
             r"**improved lower bound (unverified):** {23b} \ge 1/4 = 0.25 "
             r"[Tir2026-23b-v2] by Nakul Tiruviluamala, 18 Dec 2026")
    hits = literal_math_progress([entry])
    assert len(hits) == 1, hits
    assert r"\ge" in hits[0][2]


def test_the_same_entry_with_its_prefix_restored_is_silent():
    entry = (r"- [23b](https://teorth.github.io/optimizationproblems/constants/23b.html) "
             r"**improved lower bound (unverified):** $C\_{23b} \ge 1/4 = 0.25$ "
             r"[Tir2026-23b-v2] by Nakul Tiruviluamala, 18 Dec 2026")
    assert literal_math_progress([entry]) == []


def test_backslash_paren_math_is_math():
    """MathJax is configured with \\( \\) as well as $; 13b used it on every row."""
    page = _page([r"| \(\frac{\pi}{3}=1.0471975512\dots\) | Trivial | Jung's theorem |" + "\n"])
    assert literal_math_rows(page, "constants/13b.md") == []


def test_backslash_bracket_display_math_is_math():
    page = _page([r"| \[\frac{\pi}{3}\] | Trivial | display delimiters |" + "\n"])
    assert literal_math_rows(page, "constants/13b.md") == []


def test_an_unclosed_backslash_paren_is_still_flagged():
    page = _page([r"| \(\frac{\pi}{3}=1.047 | Trivial | never closed |" + "\n"])
    hits = literal_math_rows(page, "constants/13b.md")
    assert len(hits) == 1 and "unclosed" in hits[0][2], hits


def test_a_code_span_may_hold_a_backslash():
    """Inside backticks a backslash is meant to render literally (57c quotes Lean)."""
    entry = (r"- [57c](https://teorth.github.io/optimizationproblems/constants/57c.html) "
             r"**improved lower bound (unverified):** $C\_{57c} \ge 0.6124$* "
             r"[Du2026-57c] by G. Du, 12 Dec 2026: proof (`1531/2500 > \sqrt{3/8}`)")
    assert literal_math_progress([entry]) == []


def test_double_dollar_is_one_delimiter_not_two_empty_spans():
    inside, outside, unclosed = _math_split(r"$$\frac{1}{2}$$")
    assert not unclosed
    assert any("frac" in s for s in inside), (inside, outside)
    assert not any("frac" in s for s in outside), outside


def test_an_escaped_dollar_does_not_open_math():
    inside, outside, unclosed = _math_split(r"costs \$5 and \$6")
    assert not unclosed, (inside, outside)


def test_a_dollar_inside_backslash_paren_does_not_close_it():
    inside, outside, unclosed = _math_split(r"\(a $ b\)")
    assert not unclosed, (inside, outside)


def test_only_the_bound_cell_is_read_not_the_comments():
    """The Comments column is prose; the 19 Dec lesson was to parse the Bound cell."""
    page = _page([r"| $0.25$ | [Ref1] | the author writes x \ge y in their note |" + "\n"])
    assert literal_math_rows(page, "constants/23b.md") == []


def test_the_message_names_the_macro_it_found():
    hits = _literal_math(r"0.5 \approx 1/2", "constants/9a.md:40", "bound cell")
    assert len(hits) == 1 and r"\approx" in hits[0][2], hits


def test_a_header_or_separator_row_is_not_a_bound_cell():
    assert literal_math_rows(LOWER, "constants/9a.md") == []
