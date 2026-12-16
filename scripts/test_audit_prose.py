"""W9's cases, every one of them drawn from a page that carried the defect.

Run:  python scripts/test_all.py   (or this file on its own)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import audit_prose  # noqa: E402


def _tbl(rows, side="upper"):
    body = "\n".join(f"| {r} |" for r in rows)
    return f"# Ex\n\n## Known {side} bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n{body}\n"


def test_w9_unstarred_unverified_prose():
    # One pair per phrasing that has appeared on a real page: the unasterisked
    # row is flagged, its asterisked twin is not. Seven of the fifteen rows
    # below claim unverified or pending status without carrying the marker.
    page_w9 = _tbl([
        "$1.5$ | [A] | Self-hosted, not yet independently replayed.",
        "$1.4$* | [A2] | Self-hosted, not yet independently replayed.",
        "$2.5$ | [B] | Pending independent third-party replay.",
        "$2.4$* | [B2] | Pending independent third-party replay.",
        "$3.5$ | [C] | Asterisked: single implementation only.",
        "$3.4$* | [C2] | Asterisked: single implementation only.",
        "$4.5$ | [D] | Independently replayed, asterisk kept pending a second party.",
        "$4.4$* | [D2] | Independently replayed, asterisk kept pending a second party.",
        "$5.5$ | [E] | Proof checked; marker therefore stays on this row.",
        "$5.4$* | [E2] | Proof checked; marker therefore stays on this row.",
        "$0.4395$ | [F] | Naslund, revised (24 May 2026).  Unverified.",
        "$0.423^*$ | [F2] | Unverified. GitHub repository with Lean 4 formalization.",
        "$2.2195$ | [G] | Announced (unverified) bound, matching construction.",
        "$2.2194$* | [G2] | Announced (unverified) bound, matching construction.",
        "$1.19102809$ ($1.19519192$*) | [H] | Scope caveat: the marker stays on this superseded row.",
    ])
    w9 = audit_prose.unstarred_unverified_prose(page_w9, "constants/ex.md")
    assert len(w9) == 7 and all(item[0] == "W9" for item in w9)
    assert [item[1] for item in w9] == [f"constants/ex.md:{ln}" for ln in (7, 9, 11, 13, 15, 17, 19)]


def test_w9_says_nothing_about_a_row_it_cannot_read():
    """The check is advisory and fallible, and silence is its failure mode.

    A comment that means the same thing in words the regex does not know is not
    flagged. That is the cost of moving this out of the gate and the reason it
    must never be read as evidence that a row is fine.
    """
    page = _tbl(["$1.5$ | [A] | Nobody has run this a second time.",
                 "$1.6$ | [B] | Awaiting a replay from someone other than the author."])
    assert audit_prose.unstarred_unverified_prose(page, "constants/ex.md") == []


def test_w9_replay_self_contradiction():
    # Pre-fix #657: starred row simultaneously says 'pending independent third-party replay' and 'Independently replayed'
    page_bad = _tbl([
        "$0.380855628332897922$* | [Pang2026b] | Asterisked pending independent third-party replay. Independently replayed by [WeiW2026b].",
        # Fixed text narrows the pending clause
        "$0.380855628332897923$* | [Pang2026c] | Asterisked at submission pending independent third-party replay. Independently replayed by [WeiW2026b].",
        # Single pending claim without recorded replay (1d / 3b)
        "$4/3$* | [Tom2026] | Nested-contour certificate; not yet independently replayed across all 2,048 parts here.",
        # Replay recorded, marker kept pending maintainer review
        "$1.451299672123143$* | [VH2026d] | Independently replayed by [WeiW2026c]; marker kept pending maintainer review.",
    ])
    got = audit_prose.unstarred_unverified_prose(page_bad, "constants/ex.md")
    assert len(got) == 1 and got[0][0] == "W9", got
    assert got[0][1] == "constants/ex.md:7" and "contradicts" in got[0][2], got


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
