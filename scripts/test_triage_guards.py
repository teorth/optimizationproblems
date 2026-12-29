#!/usr/bin/env python3
r"""Tests for the triage guards.

`_removed_rows` exists because of #1273, which rewrote its own `141/44` row into
`16/5` when its preprint reached v2 -- same author, same reference key -- and
repointed the reference at a different Zenodo record. The gate cannot see that:
the result is a perfectly well-formed page. Only the branch's own progress entry,
which still said "previously 141/44*", gave it away.

`behind_origin` exists because on 19 Dec the clone was 5 commits behind and every
bucket was computed against the stale tree, reporting 13 unrelated branches as one
"cluster of 14" across nine pages none of them had touched.

`require_full_history` exists because in a shallow clone `git merge-base` can
return an older commit reachable through a merged branch instead of failing. In
a `--depth 50` clone of `0a990b5`, #803 got an 11 Dec merge base instead of
14 Dec and was paired in phantom two-member clusters with unrelated branches.

Run via scripts/test_all.py.
"""
import os
import subprocess
import sys
import tempfile
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest import SkipTest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import triage  # noqa: E402
from triage import (_filled_rows, _removed_rows, behind_origin,  # noqa: E402
                    require_current_clone, require_full_history)

HEAD = "## Known lower bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n"
UP = "## Known upper bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n"


def _page(rows, heading=HEAD):
    return heading + "".join(r + "\n" for r in rows)


# --- _removed_rows ----------------------------------------------------------

def test_a_rewritten_row_is_reported():
    """#1273 exactly: one row, same key, a different value."""
    before = _page([r"| $\frac{141}{44} \approx 3.20454545$\* | [Ye2026-53a] | v1 |"], UP)
    after = _page([r"| $\frac{16}{5}=3.2$\* | [Ye2026-53a] | v2 |"], UP)
    hits = _removed_rows(before, after, "53a")
    assert len(hits) == 1, hits
    assert "removes the 53a upper row" in hits[0]
    assert "Ye2026-53a" in hits[0]


def test_appending_beside_it_is_silent():
    """The same two claims recorded the way the convention asks for."""
    before = _page([r"| $\frac{141}{44} \approx 3.20454545$\* | [Ye2026-53a] | v1 |"], UP)
    after = _page([r"| $\frac{141}{44} \approx 3.20454545$\* | [Ye2026-53a] | v1 |",
                   r"| $\frac{16}{5}=3.2$\* | [Ye2026-53a-v2] | v2 |"], UP)
    assert _removed_rows(before, after, "53a") == []


# --- prose Bound cells being filled in (#1290, #1291, #1292) ----------------

D100 = ("0.302825279490987594821834194063173855725667276911"
        "7227532257507837938813995943003792847868638896665989")
PROSE = r"| 100-digit certified UB (width 10^{-105}, +40 digits)* | [Tir2026-59a-v3] | ran |"
DIGITS = r"| $%s$\* | [Tir2026-59a-v3] | ran |" % D100


def test_writing_digits_into_a_prose_cell_is_not_a_removal():
    """#1290. The cell stated no value, so nothing readable was deleted."""
    assert _removed_rows(_page([PROSE], UP), _page([DIGITS], UP), "59a") == []


def test_writing_digits_into_a_prose_cell_is_reported_as_a_fill_in():
    hits = _filled_rows(_page([PROSE], UP), _page([DIGITS], UP), "59a")
    assert len(hits) == 1, hits
    assert "writes a value into the 59a upper prose cell" in hits[0]
    assert "Tir2026-59a-v3" in hits[0]


def test_a_fill_in_under_a_different_key_is_still_a_removal():
    """The key is what ties the digits to the claim they replace."""
    other = DIGITS.replace("Tir2026-59a-v3", "Tir2026-59a-v4")
    hits = _removed_rows(_page([PROSE], UP), _page([other], UP), "59a")
    assert len(hits) == 1, hits
    assert _filled_rows(_page([PROSE], UP), _page([other], UP), "59a") == []


def test_a_rewritten_value_is_not_excused_as_a_fill_in():
    """#1273 must not slip through: its old cell did state a value."""
    before = _page([r"| $\frac{141}{44} \approx 3.20454545$\* | [Ye2026-53a] | v1 |"], UP)
    after = _page([r"| $\frac{16}{5}=3.2$\* | [Ye2026-53a] | v2 |"], UP)
    assert len(_removed_rows(before, after, "53a")) == 1
    assert _filled_rows(before, after, "53a") == []


def test_prose_replaced_by_more_prose_is_still_a_removal():
    """Only digits out counts. Rewording the prose deletes a row and adds one."""
    reworded = r"| 100-digit certified upper bound (see comments)* | [Tir2026-59a-v3] | ran |"
    hits = _removed_rows(_page([PROSE], UP), _page([reworded], UP), "59a")
    assert len(hits) == 1, hits


def test_a_prose_cell_with_no_reference_is_still_a_removal():
    """Nothing anchors it to a successor, so it cannot be matched up."""
    bare = r"| 100-digit certified UB (see comments)* |  | ran |"
    after = r"| $%s$\* |  | ran |" % D100
    assert len(_removed_rows(_page([bare], UP), _page([after], UP), "59a")) == 1


def test_a_fill_in_on_the_lower_side_is_named_correctly():
    prose = r"| 100-digit certified enclosure (see comments)* | [Tir2026-51a-v2] | ran |"
    digits = r"| $>0.5850788196745135931824038724393763529047$\* | [Tir2026-51a-v2] | ran |"
    hits = _filled_rows(_page([prose]), _page([digits]), "51a")
    assert len(hits) == 1, hits
    assert "51a lower prose cell" in hits[0]
    assert _removed_rows(_page([prose]), _page([digits]), "51a") == []


def test_reformatting_a_cell_is_not_a_removal():
    """#1264 dropped the \\* escaping on a half; that must not read as a deletion."""
    before = _page([r"| $>1.707529849$\* | [Tir2026-47a-v3] | a note |"])
    after = _page([r"| $>1.707529849$* | [Tir2026-47a-v3] | a note |"])
    assert _removed_rows(before, after, "47a") == []


def test_adding_a_second_credit_to_the_reference_cell_is_not_a_removal():
    before = _page([r"| $3.25352113$\* | [Hou2026-53a] | a note |"], UP)
    after = _page([r"| $3.25352113$\* | [Hou2026-53a], independently [Tir2026-53a] | a note |"], UP)
    assert _removed_rows(before, after, "53a") == []


def test_reordering_a_table_is_not_a_removal():
    """#942 reordered a six-row block; multisets make that invisible, as they should."""
    rows = [r"| $0.25$ | [A] | x |", r"| $0.26$ | [B] | y |", r"| $0.27$ | [C] | z |"]
    before, after = _page(rows), _page(list(reversed(rows)))
    assert _removed_rows(before, after, "9a") == []


def test_a_comment_only_edit_is_not_a_removal():
    before = _page([r"| $0.25$ | [A] | an old comment |"])
    after = _page([r"| $0.25$ | [A] | a longer, rewritten comment |"])
    assert _removed_rows(before, after, "9a") == []


def test_a_deletion_on_the_other_side_is_named_correctly():
    before = _page([r"| $0.9$ | [A] | x |"], UP) + _page([r"| $0.25$ | [B] | y |"])
    after = _page([r"| $0.9$ | [A] | x |"], UP) + _page([])
    hits = _removed_rows(before, after, "9a")
    assert len(hits) == 1 and "9a lower row" in hits[0], hits


def test_dropping_a_duplicate_row_is_not_reported():
    """De-duplicating is a fix, not a deletion.

    A consolidation merged in the wrong order produced duplicate rows here once
    already, which is the reason the consolidation requests get sent at all. A
    branch that removes the copy leaves the claim on the page, so the survivor
    test correctly keeps quiet.
    """
    before = _page([r"| $0.25$ | [A] | x |", r"| $0.25$ | [A] | x |"])
    after = _page([r"| $0.25$ | [A] | x |"])
    assert _removed_rows(before, after, "9a") == []


def test_an_empty_page_before_cannot_remove_anything():
    assert _removed_rows("", _page([r"| $0.25$ | [A] | x |"]), "9a") == []


# --- the clone currency guard ----------------------------------------------

def _git(cwd, *args):
    p = subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=T",
                        *args], cwd=cwd, capture_output=True, text=True)
    if p.returncode:
        raise SkipTest("git unavailable or refused: %s" % (p.stderr.strip()[:120]))
    return p.stdout


def _pair(tmp):
    """An 'origin' repo on main and a clone of it. Returns (origin, clone)."""
    origin = os.path.join(tmp, "origin")
    clone = os.path.join(tmp, "clone")
    os.makedirs(origin)
    _git(tmp, "init", "-q", "-b", "main", origin)
    open(os.path.join(origin, "f.txt"), "w").write("one\n")
    _git(origin, "add", "f.txt")
    _git(origin, "commit", "-qm", "one")
    _git(tmp, "clone", "-q", origin, clone)
    return origin, clone


def test_a_current_clone_is_not_behind():
    with tempfile.TemporaryDirectory() as tmp:
        _origin, clone = _pair(tmp)
        assert behind_origin(cwd=clone, fetch=False) == 0


def test_a_clone_is_behind_after_origin_moves():
    with tempfile.TemporaryDirectory() as tmp:
        origin, clone = _pair(tmp)
        open(os.path.join(origin, "f.txt"), "a").write("two\n")
        _git(origin, "commit", "-qam", "two")
        assert behind_origin(cwd=clone, fetch=False) == 0, "not fetched yet"
        assert behind_origin(cwd=clone) == 1, "fetch should reveal the new commit"


def test_an_unresolvable_origin_reports_unknown():
    with tempfile.TemporaryDirectory() as tmp:
        solo = os.path.join(tmp, "solo")
        os.makedirs(solo)
        _git(tmp, "init", "-q", "-b", "main", solo)
        assert behind_origin(cwd=solo) is None


def test_being_behind_stops_the_run():
    with redirect_stdout(StringIO()):
        try:
            _saved, triage.behind_origin = triage.behind_origin, lambda **k: 5
            try:
                require_current_clone()
            except SystemExit as exc:
                assert exc.code == 2
            else:
                raise AssertionError("a behind clone must stop the run")
        finally:
            triage.behind_origin = _saved


def test_allow_behind_continues_with_a_warning():
    out = StringIO()
    _saved, triage.behind_origin = triage.behind_origin, lambda **k: 5
    try:
        with redirect_stdout(out):
            require_current_clone(allow_behind=True)
    finally:
        triage.behind_origin = _saved
    assert "may be fiction" in out.getvalue(), out.getvalue()


def test_an_unknown_origin_does_not_stop_the_run():
    out = StringIO()
    _saved, triage.behind_origin = triage.behind_origin, lambda **k: None
    try:
        with redirect_stdout(out):
            require_current_clone()
    finally:
        triage.behind_origin = _saved
    assert "unchecked" in out.getvalue(), out.getvalue()


# --- require_full_history ---------------------------------------------------

def test_a_shallow_clone_stops_the_run_until_unshallowed():
    with tempfile.TemporaryDirectory() as tmp:
        origin = os.path.join(tmp, "origin")
        clone = os.path.join(tmp, "clone")
        os.makedirs(origin)
        _git(tmp, "init", "-q", "-b", "main", origin)
        for name in ("a.txt", "b.txt"):
            with open(os.path.join(origin, name), "w", encoding="utf-8") as f:
                f.write(name + "\n")
            _git(origin, "add", name)
            _git(origin, "commit", "-qm", name)
        _git(tmp, "clone", "-q", "--depth", "1", Path(origin).as_uri(), clone)
        with redirect_stderr(StringIO()) as errors:
            try:
                require_full_history(cwd=clone)
            except SystemExit as exc:
                assert exc.code == 2 and "--unshallow" in errors.getvalue()
            else:
                raise AssertionError("a shallow clone must stop the run")
        _git(clone, "fetch", "-q", "--unshallow", "origin")
        require_full_history(cwd=clone)
