#!/usr/bin/env python3
"""W9: comments that contradict their asterisk or give conflicting replay statuses.

Advisory, and deliberately *not* part of the merge gate.

``check_pages.py`` earns its authority by being structural: every check it
makes reads a table, a marker or a link, so when it prints no warnings that
means something. This check reads English. It looks for a row that carries no
asterisk while its own comment still says the result is unverified or has not
been replayed -- a real defect, and the only way to catch it is to recognise
the phrasing, which means a regex that needs a new alternative every time a
contributor words a comment differently. Inside the gate that is an arms race
against English, and each new alternative erodes what a clean gate run means.

It also flags rows that say a replay is pending and record a completed
replay in the same comment, even when the asterisk is still present.

So it lives here instead, and a pass runs it beside the rounding audit. Being
advisory does not make it optional -- it makes it fallible, which is the
honest description.

What this must never become: evidence. Prose saying a result was replayed is
not a replay, and no asterisk is ever cleared on the strength of a sentence on
the page. Clearing one takes a second party (CONTRIBUTING, the asterisk rule).

Usage:  python3 scripts/audit_prose.py [repo_root]
Exit status is 1 if any row is flagged. Pure Python 3 standard library.
"""
import io
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from bounds import has_any_star, bound_table_sections  # noqa: E402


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


def unstarred_unverified_prose(page_text, rel):
    """W9: an unasterisked bound row stating it is unverified, or any row contradicting itself on replay status."""
    out = []
    raw_rows, _ = bound_table_sections(page_text)
    for side in ("upper", "lower"):
        for ln, raw_cell, comments in raw_rows[side]:
            if not has_any_star(raw_cell):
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


def main(root):
    const_dir = os.path.join(root, "constants")
    found = []
    for fname in sorted(os.listdir(const_dir)):
        if not fname.endswith(".md"):
            continue
        with io.open(os.path.join(const_dir, fname), encoding="utf-8") as fh:
            found += unstarred_unverified_prose(fh.read(), "constants/" + fname)
    for level, where, msg in found:
        print("%s  %s: %s" % (level, where, msg))
    print("\n%d row%s flagged" % (len(found), "" if len(found) == 1 else "s"))
    return 1 if found else 0


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else os.path.join(here, "..")))
