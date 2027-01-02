"""Tests for triage.py's cluster rule.

Every case here is one that was misclassified on 7 December 2026, when triage
reported five clusters and none of them was a genuine two-contributor race.
The rule had asked "does this branch touch README.md or add any row or key?"
and answered yes for almost everything, so any two branches sharing a page
became a race, and five consolidation requests would have gone to people who
had done nothing wrong.

Run:  python scripts/test_triage.py
"""
import collections
import os
import sys
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import triage  # noqa: E402


UPPER_LOWER_PAGE = """\
# C_93a

Some prose.

## Known upper bounds

| Bound | Reference | Comments |
| --- | --- | --- |
| $0.30349081$* | [Tom2026] | First. |
| $0.303490059061597222$* | [BCK2026] | Second. |

## Known lower bounds

| Bound | Reference | Comments |
| --- | --- | --- |
| $>0.30272004$* | [Tom2026] | First. |
| $>0.30283009$* | [AF2026] | Second. |

## References

- <a id="Tom2026"></a>**[Tom2026]** Tomar. *A paper.*
- <a id="AF2026"></a>**[AF2026]** Abi-Farah. *Another.*
"""


def test_page_rows_separates_the_two_sides():
    rows, keys = triage._page_rows(UPPER_LOWER_PAGE)
    assert len(rows["upper"]) == 2, rows["upper"]
    assert len(rows["lower"]) == 2, rows["lower"]
    # the header and separator rows must not be counted as bounds
    assert ("Bound", "Reference") not in rows["upper"]
    assert all(not set(b) <= set("-: ") for b, _ in rows["upper"]), rows["upper"]
    assert keys == {"Tom2026", "AF2026"}, keys
    # a table outside a Known-bounds section is not a bound table
    stray = UPPER_LOWER_PAGE + "\n## Additional comments\n\n| a | b | c |\n"
    assert triage._page_rows(stray)[0] == rows


def test_page_rows_sees_a_new_row_on_one_side_only():
    before = triage._page_rows(UPPER_LOWER_PAGE)[0]
    after = triage._page_rows(UPPER_LOWER_PAGE.replace(
        "| $>0.30283009$* | [AF2026] | Second. |",
        "| $>0.30283009$* | [AF2026] | Second. |\n"
        "| $>0.30294016$* | [AF2026b] | Third. |"))[0]
    assert before["upper"] == after["upper"], "the upper side must not move"
    assert before["lower"] != after["lower"], "the lower side must move"


def test_page_rows_reads_a_table_without_outer_pipes():
    # 22c is written this way, so #1107's new row went unseen.
    page = ("## Known upper bounds\n\nBound | Reference | Comments\n--- | --- | ---\n"
            "$32.76$ | [A] | text\n$32.5$* | [B] | text\n")
    assert triage._page_rows(page)[0]["upper"] == {("$32.76$", "[A]"): 1, ("$32.5$*", "[B]"): 1}


def test_page_rows_ignores_a_comment_only_edit():
    """Recording a replay edits only the Comments cell. #540 did that on 31
    rows across 20 pages and was reported as a cluster member on every one."""
    before = triage._page_rows(UPPER_LOWER_PAGE)[0]
    after = triage._page_rows(UPPER_LOWER_PAGE.replace(
        "| $>0.30283009$* | [AF2026] | Second. |",
        "| $>0.30283009$* | [AF2026] | Second. Replayed by X, 1 Dec 2026. |"))[0]
    assert before == after, "a Comments-only edit must contest nothing"


def test_readme_halves_reports_only_the_half_that_moves():
    row = ("| [93](https://teorth.github.io/optimizationproblems/constants/"
           "93a.html) | Positive sign uncertainty | %s | %s |")
    # #580 moved the upper half and left the lower alone
    diff = "\n".join(["--- a/README.md", "+++ b/README.md",
                      "-" + row % (">0.30294016*", "0.303490059061597222*"),
                      "+" + row % (">0.30294016*", "0.303487806321338135*")])
    assert triage._readme_halves(diff) == {("93a", "upper")}
    # #576 moved the lower half
    diff2 = "\n".join(["--- a/README.md", "+++ b/README.md",
                       "-" + row % (">0.30283009*", "0.303490059061597222*"),
                       "+" + row % (">0.30294016*", "0.303490059061597222*")])
    assert triage._readme_halves(diff2) == {("93a", "lower")}
    # a row rewritten on both halves reports both
    diff3 = "\n".join(["--- a/README.md", "+++ b/README.md",
                       "-" + row % ("1", "2"), "+" + row % ("3", "4")])
    assert triage._readme_halves(diff3) == {("93a", "lower"), ("93a", "upper")}
    # a row only reflowed reports neither
    diff4 = "\n".join(["--- a/README.md", "+++ b/README.md",
                       "-" + row % ("1", "2"), "+" + row % ("1", "2")])
    assert triage._readme_halves(diff4) == set()


def test_93a_opposite_halves_are_not_a_race():
    """#576 added a lower bound, #580 an upper one. Reported as a cluster;
    neither contested anything the other touched."""
    slots = {576: {("93a", "lower")}, 580: {("93a", "upper")}}
    login = {576: "babifarah9", 580: "alexanderlvdi"}
    races, contested_by, stack_of = triage.partition_races(slots, login)
    assert races == {}, races
    assert contested_by == {}, contested_by
    assert stack_of == {}, stack_of


def test_same_author_on_one_half_is_a_stack_not_a_race():
    """97a #566 and #595, both SlatPat, the second declaring the first as base."""
    slots = {566: {("97a", "lower")}, 595: {("97a", "lower")}}
    login = {566: "SlatPat", 595: "SlatPat"}
    races, contested_by, stack_of = triage.partition_races(slots, login)
    assert races == {}, races
    assert stack_of[566] == ([566, 595], [("97a", "lower")]), stack_of
    assert stack_of[595][0] == [566, 595]


def test_two_authors_on_one_half_is_a_race():
    slots = {101: {("5b", "upper")}, 102: {("5b", "upper")}}
    login = {101: "alice", 102: "bob"}
    races, contested_by, stack_of = triage.partition_races(slots, login)
    assert races == {("5b", "upper"): [101, 102]}, races
    assert contested_by[101] == {("5b", "upper")}
    assert stack_of == {}


def test_a_stack_does_not_shield_a_third_party():
    """Where a stacked pair and an outsider all contest one slot, all three
    are in the race: the consolidation has to cover the outsider too."""
    slots = {1: {("9a", "lower")}, 2: {("9a", "lower")}, 3: {("9a", "lower")}}
    login = {1: "alice", 2: "alice", 3: "bob"}
    races, contested_by, stack_of = triage.partition_races(slots, login)
    assert races == {("9a", "lower"): [1, 2, 3]}, races
    assert stack_of == {}, stack_of


def test_same_key_on_one_page_is_a_race_across_authors_and_a_stack_within():
    """1b #594/#598, both jsamar, each defining [Sam2026i] -- E6 would reject
    the merged page, but it is their stack to order, not a consolidation."""
    slots = {594: {("1b", "Sam2026i")}, 598: {("1b", "Sam2026i")}}
    races, _, stack_of = triage.partition_races(
        slots, {594: "jsamar", 598: "jsamar"})
    assert races == {} and stack_of[594][0] == [594, 598]
    # two different people colliding on one key is a real race
    races2, _, _ = triage.partition_races(
        slots, {594: "jsamar", 598: "someone-else"})
    assert races2 == {("1b", "Sam2026i"): [594, 598]}, races2


def test_different_keys_on_one_page_do_not_collide():
    """Any reference key used to make a branch a cluster member everywhere."""
    slots = {1: {("1b", "Aaa2026")}, 2: {("1b", "Bbb2026")}}
    races, _, stack_of = triage.partition_races(slots, {1: "alice", 2: "bob"})
    assert races == {} and stack_of == {}


def test_a_branch_contesting_nothing_is_never_in_a_cluster():
    """#523 was two prose bullets and sat in CLUSTER for three days, waiting
    for a consolidation that would have had nothing to consolidate."""
    slots = {523: set(), 999: {("16a", "upper")}}
    races, contested_by, stack_of = triage.partition_races(
        slots, {523: "alice", 999: "bob"})
    assert races == {} and 523 not in contested_by and 523 not in stack_of


def _branch(n, rows, keys, side="lower"):
    return {"number": n, "_added": {("98a", side): collections.Counter(rows)},
            "_key_slots": {("98a", key) for key in keys}}


def test_consolidation_counts_from_the_branch_base():
    # A second copy needs two on the proposed consolidation (#764).
    line = "| $>0.30283009$* | [AF2026] | Second. |"
    double = UPPER_LOWER_PAGE.replace(line, line + "\n" + line.replace("Second.", "Again."))
    added = {}
    with patch.object(triage, "sh", side_effect=[UPPER_LOWER_PAGE, double]):
        slots, keys = triage.contested_slots("base", "ref", ["constants/93a.md"], added)
    assert slots == {("93a", "lower")} and not keys
    assert added == {("93a", "lower"): {("$>0.30283009$*", "[AF2026]"): 2}}
    # Don't recommend a branch that also dropped an old row on this half.
    added = {}
    dropped = double.replace("| $>0.30272004$* | [Tom2026] | First. |", "")
    with patch.object(triage, "sh", side_effect=[UPPER_LOWER_PAGE, dropped]):
        triage.contested_slots("base", "ref", ["constants/93a.md"], added)
    assert not added


def test_nested_consolidation_includes_the_shared_reference_slots():
    # #1116 carries #1074, and a subsequent branch carries both plus its own row.
    a, b, c = ("$1$*", "[A]"), ("$2$*", "[B]"), ("$3$*", "[C]")
    prs = [_branch(1, [a], "A"), _branch(2, [a, b], "AB"),
           _branch(3, [a, b, c], "ABC")]
    races = {("98a", "lower"): [1, 2, 3], ("98a", "A"): [1, 2, 3],
             ("98a", "B"): [2, 3]}
    found = triage.consolidations(prs, races, set())
    assert set(found) == {"98a lower", "98a [A]", "98a [B]"}, found
    assert all(x == [{"number": 3, "missing": []}] for x in found.values())


def test_equal_consolidations_and_an_unrelated_key_collision():
    # Two branches can both carry the same union (100a). A key defined on
    # all three branches but absent from the common row still needs review.
    a, b = ("$1$*", "[A]"), ("$2$*", "[B]")
    prs = [_branch(1, [a], "AX"), _branch(2, [a, b], "ABX"), _branch(3, [b, a], "ABX")]
    races = {("98a", k): [1, 2, 3] for k in ("lower", "A", "X")}
    both = [{"number": 2, "missing": []}, {"number": 3, "missing": []}]
    assert triage.consolidations(prs, races, {2}) == {"98a lower": both, "98a [A]": both}


def test_consolidation_requires_rows_not_just_keys_or_equal_numbers():
    a, b = ("$1$*", "[A]"), ("$1$*", "[B]")  # 53a has two independent proofs
    races = {("98a", "lower"): [1, 2], ("98a", "A"): [1, 2]}
    for other in [_branch(2, [b], "AB"), _branch(2, [a], "A"), _branch(2, [a, a], "A"),
                  _branch(2, [a, b], "B"), _branch(2, [a, b], "AB", "upper"),
                  _branch(2, [("$1$", "[A]"), b], "AB")]:
        assert not triage.consolidations([_branch(1, [a], "A"), other], races, set())
    combined = _branch(2, [a, b], "AB")
    for source in ([], [a, a]):
        assert not triage.consolidations([_branch(1, source, "A"), combined], races, set())
    assert not triage.consolidations([_branch(1, [a], "A"), combined],
                                     {("98a", "A"): [1, 2]}, set())


def test_a_partial_consolidation_does_not_hide_an_outsider():
    # #1129 carries #771, but not parked #688. Show what remains for review.
    a, b, c = ("$1$*", "[A]"), ("$2$*", "[B]"), ("$3$*", "[C]")
    prs = [_branch(1, [a], "A"), _branch(2, [a, b], "AB"), _branch(3, [c], "C")]
    races = {("98a", "lower"): [1, 2, 3]}
    assert not triage.consolidations(prs, races, set())
    assert triage.consolidations(prs, races, {3}) == {
        "98a lower": [{"number": 2, "missing": [3]}]}


def test_same_bound_with_two_independent_credits():
    # On 53a, #1173 puts both proofs against one value. Neither #1084
    # nor #1092 alone carries the other proof.
    a, b = ('<a href="#A">[A]</a>', '<a href="#B">[B]</a>')
    sources = [_branch(1, [("$1$*", a)], "A"), _branch(2, [("$1$*", b)], "B")]
    races = {("98a", "lower"): [1, 2, 3], ("98a", "A"): [1, 3], ("98a", "B"): [2, 3]}
    expected = {s: [{"number": 3, "missing": []}] for s in ("98a lower", "98a [A]", "98a [B]")}
    for ref, value, keys, valid in [
            (a + ", independently " + b, "$1$*", "AB", True),
            (a + ", independently " + b, "$1$", "AB", False),
            (a + ", independently " + b, "$1$*", "A", False),
            (a + ", independently " + a, "$1$*", "AB", False),
            (a + " disagrees with " + b, "$1$*", "AB", False)]:
        combined = _branch(3, [(value, ref)], keys)
        found = triage.consolidations(sources + [combined], races, set())
        assert found == (expected if valid else {}), found
    duplicate = _branch(2, [("$1$*", a + ", independently [A]")], "A")
    assert not triage.consolidations([sources[0], duplicate], {("98a", "lower"): [1, 2]}, set())


def test_consolidation_can_also_carry_a_marker_request():
    # #1170 combines new rows with the exact marker change in #1144.
    before = "## Known lower bounds\n| $1$\\* | [A] | old |\n"
    cleared = before.replace(r"\*", "")
    extra = "| $2$* | [B] | new |\n"

    def branch(n, page):
        added = {}
        with patch.object(triage, "sh", side_effect=[before, page]):
            _, keys = triage.contested_slots("base", "ref", ["constants/49a.md"], added)
        return {"number": n, "_added": added, "_key_slots": keys}

    sources = [branch(1, cleared), branch(2, before + extra)]
    races = {("49a", "lower"): [1, 2, 3]}
    assert triage.consolidations(sources + [branch(3, cleared + extra)], races, set()) == {
        "49a lower": [{"number": 3, "missing": []}]}
    for bad in [before, "", cleared.replace("$1$", "$0$"), cleared.replace("[A]", "[X]")]:
        assert not triage.consolidations(sources + [branch(3, bad + extra)], races, set())


def test_added_bounds_sees_only_genuinely_new_rows():
    base = UPPER_LOWER_PAGE
    commented = UPPER_LOWER_PAGE.replace(
        "| $>0.30283009$* | [AF2026] | Second. |",
        "| $>0.30283009$* | [AF2026] | Second. Replayed by X. |")
    assert triage._added_bounds(base, commented) == set(), \
        "a Comments-only edit adds no bound"
    added = UPPER_LOWER_PAGE.replace(
        "| $>0.30283009$* | [AF2026] | Second. |",
        "| $>0.30283009$* | [AF2026] | Second. |" + "\n"
        "| $>0.30294016$* | [AF2026b] | Third. |")
    assert triage._added_bounds(base, added) == {"$>0.30294016$*"}


def test_a_shared_reference_key_is_not_evidence_the_content_landed():
    """#594 and #598 both defined [Sam2026i] on 1b, one for a lower bound and
    one for an upper. Once #594 merged, key presence alone made #598 read as
    SUPERSEDED -- and a pass is told to CLOSE a superseded branch, which would
    have discarded an upper bound that had never landed. The branch's own row
    has to be on the page too."""
    page_after_594 = UPPER_LOWER_PAGE.replace(
        "| $>0.30283009$* | [AF2026] | Second. |",
        "| $>0.30283009$* | [AF2026] | Second. |" + "\n"
        "| $>0.38063623$* | [Sam2026i] | #594's lower bound. |")
    pr598 = UPPER_LOWER_PAGE.replace(
        "| $0.303490059061597222$* | [BCK2026] | Second. |",
        "| $0.303490059061597222$* | [BCK2026] | Second. |" + "\n"
        "| $0.380855628332932095$* | [Sam2026i] | #598's upper bound. |")
    adds = triage._added_bounds(UPPER_LOWER_PAGE, pr598)
    assert adds == {"$0.380855628332932095$*"}, adds
    # the key is on the page, which is what used to be checked ...
    assert "[Sam2026i]" in page_after_594
    # ... but the row is not, which is what now keeps #598 out of SUPERSEDED
    assert not any(r in page_after_594 for r in adds)


def test_added_bounds_tolerates_a_consolidation_rewording_other_columns():
    """The row test matches on the Bound cell alone, so a consolidation that
    rewords Reference or Comments still reads as landed. When it is wrong it
    errs towards 'pending', which leaves a branch open for a human; the
    opposite error closes somebody's work."""
    branch = UPPER_LOWER_PAGE.replace(
        "| $>0.30283009$* | [AF2026] | Second. |",
        "| $>0.30283009$* | [AF2026] | Second. |" + "\n"
        "| $>0.30294016$* | [AF2026b] | As submitted. |")
    bound = next(iter(triage._added_bounds(UPPER_LOWER_PAGE, branch)))
    consolidated = UPPER_LOWER_PAGE.replace(
        "| $>0.30283009$* | [AF2026] | Second. |",
        "| $>0.30283009$* | [AF2026] | Second. |" + "\n"
        "| $>0.30294016$* | [AF2026b], [Oth2026] | Carried by the "
        "consolidation, wording changed. |")
    assert bound in consolidated


STARRED_PAGE = """\
# C_22a

## Known upper bounds

| Bound | Reference | Comments |
| --- | --- | --- |
| $9.3405$* | [V2026d] | A certified bound. |
"""
CLEARED_PAGE = STARRED_PAGE.replace("$9.3405$*", "$9.3405$")


def _missing(added, page_text):
    have = triage._bound_counts(triage._page_rows(page_text)[0])
    return [b for (side, b), n in added.items() if have.get((side, b), 0) < n]


def test_an_asterisk_removal_is_not_landed_while_main_still_has_the_marker():
    """@willk30 found this in #678. The row test used to be a substring match,
    so a branch whose whole purpose is removing an asterisk turned "$9.3405$*"
    into "$9.3405$" -- a substring of the still-asterisked cell on main. The
    branch read as SUPERSEDED, and a pass is told to CLOSE a superseded branch,
    so an asterisk-removal request would have been closed ungranted."""
    added = triage._added_bound_counts(STARRED_PAGE, CLEARED_PAGE)
    assert added == {("upper", "$9.3405$"): 1}, added
    # substring logic would find nothing missing here; cell logic must
    assert _missing(added, STARRED_PAGE) == ["$9.3405$"]
    assert "$9.3405$" in STARRED_PAGE, "the substring really is present"
    # and once the removal has landed, it is landed
    assert _missing(added, CLEARED_PAGE) == []


def test_the_row_test_still_tolerates_a_reworded_consolidation():
    """Bound cells are compared exactly, but Reference and Comments are not,
    so a consolidation may reword those and still carry the row."""
    branch = STARRED_PAGE.replace(
        "| $9.3405$* | [V2026d] | A certified bound. |",
        "| $9.3405$* | [V2026d] | A certified bound. |" + "\n"
        "| $9.1$* | [X2026] | As submitted. |")
    added = triage._added_bound_counts(STARRED_PAGE, branch)
    assert added == {("upper", "$9.1$*"): 1}, added
    consolidated = STARRED_PAGE.replace(
        "| $9.3405$* | [V2026d] | A certified bound. |",
        "| $9.3405$* | [V2026d] | A certified bound. |" + "\n"
        "| $9.1$* | [X2026], [Oth2026] | Carried, wording changed. |")
    assert _missing(added, consolidated) == []


def test_an_existing_copy_cannot_satisfy_a_request_for_another():
    """In #764 the only parsed addition was a repeat of an existing row.
    The measurement on the next line lacked its opening pipe."""
    row = "| $9.3405$* | [V2026d] | A certified bound. |"
    branch = STARRED_PAGE + row + "\n9.4 | [V2026d] | Measurement. |\n"
    added = triage._added_bound_counts(STARRED_PAGE, branch)
    assert _missing(added, STARRED_PAGE) == ["$9.3405$*"]
    # Two copies on the same side suffice even if the reference changes.
    assert _missing(added, STARRED_PAGE + row.replace("V2026d", "X2026")) == []


def test_a_row_on_the_other_side_does_not_count_as_landed():
    """An upper bound is not carried by the same cell appearing under lower."""
    branch = STARRED_PAGE.replace(
        "| $9.3405$* | [V2026d] | A certified bound. |",
        "| $9.3405$* | [V2026d] | A certified bound. |" + "\n"
        "| $9.1$* | [X2026] | As submitted. |")
    added = triage._added_bound_counts(STARRED_PAGE, branch)
    other_side = STARRED_PAGE.replace("Known upper bounds", "Known lower bounds") \
        .replace("| $9.3405$* | [V2026d] | A certified bound. |",
                 "| $9.1$* | [X2026] | On the other side. |")
    assert _missing(added, other_side) == ["$9.1$*"]


def test_slot_label():
    assert triage.slot_label(("93a", "upper")) == "93a upper"
    assert triage.slot_label(("1b", "Sam2026i")) == "1b [Sam2026i]"


def test_asked_pattern():
    """A consolidation request that cites only the issue number must register.

    The pattern carried a literal 0x08 byte where its word boundary belonged,
    so every request this pass posted -- all of which said "#453" -- read back
    as never asked, and would have been re-posted every 48 hours on threads the
    contributors cannot opt out of.
    """
    for body in ("Please coordinate per #453.", "See #453", "issue #453",
                 "One consolidated branch is enough."):
        assert triage.ASKED.search(body), body
    for body in ("See #4530", "issue #4530", "See #453a", "nothing to see"):
        assert not triage.ASKED.search(body), body
    assert "\x08" not in triage.ASKED.pattern


def test_asked_pattern_reads_the_19_dec_wording():
    """The requests of 19 Dec used neither stock phrase and read as never asked."""
    for body in ("**Two branches are contesting the 12a lower bound, so this is a "
                 "consolidation request** -- not a decision",
                 "**Consolidation request -- the full text is on #1284**",
                 "this and #1246 are the same mathematical route, and a consolidation "
                 "is being asked for.",
                 "it is covered by the consolidation request on #1264."):
        assert triage.ASKED.search(body), body
    for body in ("They are a sequencing question, and no consolidation request was sent.",
                 "This is not a consolidation request; it is a merge-order note.",
                 "Consolidation is the wrong ask here."):
        assert not triage.ASKED.search(body), body


def _fold(comments, owner="maint"):
    """Run fold_comment over (author, body) pairs on one branch, newest date last."""
    replays, objections, asked = (collections.defaultdict(set),
                                  collections.defaultdict(set), {})
    for k, (who, body) in enumerate(comments):
        triage.fold_comment(7, who, body, "2026-12-%02d" % (k + 1),
                            replays, objections, asked, owner=owner)
    return replays[7], objections[7], asked.get(7)


def test_only_the_maintainer_can_have_asked():
    """The flag that suppresses a consolidation request must not be settable by
    the person it would be sent to. Before this, an author writing "#453" on
    their own branch made the cluster read as already asked."""
    _, _, asked = _fold([("maint", "Please open one consolidated branch, see #453.")])
    assert asked == ("2026-12-01", "maint")

    _, _, asked = _fold([("author", "Happy to consolidate, see #453.")])
    assert asked is None

    # and the author cannot pre-empt it either: the maintainer's later comment
    # is what registers, with the maintainer's date
    _, _, asked = _fold([("author", "per #453"), ("maint", "per #453")])
    assert asked == ("2026-12-02", "maint")


def test_a_replay_is_credited_to_a_third_party_and_never_to_the_maintainer():
    replays, _, _ = _fold([("maint", "Independently replayed by someone, I expect.")])
    assert replays == set()
    replays, _, _ = _fold([("wei", "I independently replayed this and got the same value.")])
    assert replays == {"wei"}


def test_an_objection_counts_from_anybody():
    _, obj, _ = _fold([("maint", "This does not hold: the exponent is wrong."),
                       ("reader", "I cannot reproduce it either.")])
    assert obj == {"maint", "reader"}


def test_claim_check_respects_scale_factors():
    """#618 on 89d added $1.69556\\times 10^{-9}$* below $0.6869 \\cdot 2^{-20}$;
    dropping scale factors compared 1.69556 against 0.6869 and flagged CROSSES."""
    cells = {
        "89d": (r"$1/\binom{539}{6}$ ($1.5\times 10^{-9}$*)",
                r"$0.6869 \cdot 2^{-20}$ ($0.661372438711 \cdot 2^{-20}$*)"),
        "101a": ("3", "$2^{143}$*"),
    }
    base_89d = "## Known lower bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n| $1.5\\times 10^{-9}$* | [Old] | Prev. |\n"
    pr_618 = base_89d + "| $1.69556\\times 10^{-9}$* | [Roe2026] | Improved. |\n"
    vals_618 = triage._added_bound_entries(base_89d, pr_618)
    assert len(vals_618) == 1 and vals_618[0][0] == "lower"
    assert triage.claim_check("89d: improved lower bound", cells, ["constants/89d.md"], vals_618) == []

    # True crossing: lower 1.0e-6 > upper 6.55e-7
    pr_cross = base_89d + "| $1.0\\times 10^{-6}$* | [Bad] | Too high. |\n"
    notes_cross = triage.claim_check(
        "89d: lower", cells, ["constants/89d.md"], triage._added_bound_entries(base_89d, pr_cross))
    assert any("CROSSES" in x for x in notes_cross), notes_cross

    # Large binary exponent (#673 on 101a): 2^{112}* vs 2^{143}*
    base_101a = "## Known upper bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n| $2^{143}$* | [SA617c] | Cutoff. |\n"
    pr_673 = base_101a + "| $2^{112}$* | [Iqb2026g] | Improved. |\n"
    notes_101a = triage.claim_check(
        "101a: improved upper bound", cells, ["constants/101a.md"],
        triage._added_bound_entries(base_101a, pr_673))
    assert notes_101a == [], notes_101a


def test_claim_check_ignores_new_sibling_page():
    """#629 proposed 9c (not yet in README); fallback matched 9a and flagged CROSSES."""
    cells = {"9a": ("3.2588", "3.3177")}
    base_9c = ""
    pr_629 = "## Known lower bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n| $>6.30293$* | [Sparks] | C13. |\n"
    vals = triage._added_bound_entries(base_9c, pr_629)
    assert triage.claim_check("9c: lower bound", cells, ["constants/9c.md"], vals) == []


def test_claim_check_uses_row_side_and_ignores_marker_flips():
    cells = {"93a": ("0.3028", "0.3035")}
    base = UPPER_LOWER_PAGE
    # Dual-side PR whose title omits 'lower'/'upper'
    dual = (base
            .replace("| $0.303490059061597222$* | [BCK2026] | Second. |",
                     "| $0.303490059061597222$* | [BCK2026] | Second. |\n| $0.303400$* | [NewU] | Better upper. |")
            .replace("| $>0.30283009$* | [AF2026] | Second. |",
                     "| $>0.30283009$* | [AF2026] | Second. |\n| $>0.302900$* | [NewL] | Better lower. |"))
    entries = triage._added_bound_entries(base, dual)
    assert ("upper", triage.Decimal("0.303400")) in entries
    assert ("lower", triage.Decimal("0.302900")) in entries
    assert triage.claim_check("93a: tighten both sides", cells, ["constants/93a.md"], entries) == []

    # Pure asterisk removal does not emit new bound entries
    unstar = base.replace("| $0.303490059061597222$* | [BCK2026] |", "| $0.303490059061597222$ | [BCK2026] |")
    assert triage._added_bound_entries(base, unstar) == []


def test_missing_recent_progress_note():
    row_fmt = "| [1a](https://teorth.github.io/optimizationproblems/constants/1a.html) | Sidon | %s | 1.50 | |"
    before_readme = "\n".join([
        row_fmt % "1.36",
        "",
        "## Recent progress",
        "",
        "- [1a](https://teorth.github.io/optimizationproblems/constants/1a.html) **old**, 9 Dec 2026: old.",
    ])
    # #647: edits cell without adding a Recent progress bullet
    after_no_prog = before_readme.replace(row_fmt % "1.36", row_fmt % "1.38*")
    diff_no_prog = "\n".join([
        "--- a/README.md", "+++ b/README.md",
        "-" + (row_fmt % "1.36"), "+" + (row_fmt % "1.38*"),
    ])
    note = triage._missing_progress_note(
        [before_readme, ""], [after_no_prog, ""], diff_no_prog)
    assert note is not None and "Recent progress" in note and "CROSSES" not in note, note

    # Normal PR adds a Recent progress bullet
    after_ok = after_no_prog.replace(
        "## Recent progress\n\n",
        "## Recent progress\n\n- [1a](https://teorth.github.io/optimizationproblems/constants/1a.html) **new**, 10 Dec 2026: new.\n")
    assert triage._missing_progress_note(
        [before_readme, ""], [after_ok, ""], diff_no_prog) is None

    # Since 14 Dec 2026 the entry normally lands in progress.md instead, with
    # the README carrying only the cell change.
    prog_before = "## Recent progress\n\n- [1a](x) **old**, 9 Dec 2026: old."
    prog_after = prog_before.replace("## Recent progress\n\n",
                                     "## Recent progress\n\n- [1a](x) **new**, 10 Dec 2026: new.\n")
    assert triage._missing_progress_note(
        [before_readme, prog_before], [after_no_prog, prog_after], diff_no_prog) is None
    # ... and a cell change with no entry in either file is still flagged.
    assert triage._missing_progress_note(
        [before_readme, prog_before], [after_no_prog, prog_before], diff_no_prog) is not None
    # A bare string is a programming error, not a quiet zero.
    try:
        triage._missing_progress_note(before_readme, after_no_prog, diff_no_prog)
    except TypeError:
        pass
    else:
        raise AssertionError("a single string should be refused")

    # Prose-only README edit without touching table cells -> None
    diff_prose = "--- a/README.md\n+++ b/README.md\n-old\n+new\n"
    assert triage._missing_progress_note(
        [before_readme, ""], [before_readme.replace("old.", "new."), ""], diff_prose) is None


def test_claim_check_ignores_parenthetical_prose_gloss():
    """#667 on 50a had upper cell '$<1$ (0.5 for product states)': the parenthetical
    is prose, not a starred bound, so claim_check must compare against 1 rather than 0.5."""
    cells = {"50a": ("0.614 (0.61480*)", "$<1$ (0.5 for product states)")}
    assert triage.plain(cells["50a"][1]) == [triage.Decimal("1")]
    assert triage.claim_check(
        "50a: improved lower bound 0.62156*",
        cells,
        ["constants/50a.md"],
        [("lower", triage.Decimal("0.62156"))],
    ) == []
    # Genuine crossing (> 1) still flags CROSSES
    cross = triage.claim_check(
        "50a: improved lower bound 1.05*",
        cells,
        ["constants/50a.md"],
        [("lower", triage.Decimal("1.05"))],
    )
    assert any("CROSSES" in x for x in cross), cross



# --- the two categories the unattended pass may never act on -----------------
# Added 16 December 2026, after triage bucketed #945 (which removes the
# asterisk from a claim that would settle Zolotarev's conjecture) and #941
# (which edits scripts/) as MERGEABLE. Neither was merged, but the bucket gave
# no warning, and the nightly pass reads the bucket.

RULE3_PAGE = """\
# C_19a

## Known upper bounds

| Bound | Reference | Comments |
| --- | --- | --- |
| $0.4690$ | [Sha2010] | Published. |
| $0.4097321837$\\* | [KR2026] | Candidate. |

## Known lower bounds

| Bound | Reference | Comments |
| --- | --- | --- |
| $0.4097321837$ | [Esseen1956] | Published. |
"""

RULE3_CLEARED = RULE3_PAGE.replace("$0.4097321837$\\* | [KR2026]",
                                   "$0.4097321837$ | [KR2026]")
RULE3_ADDED_UNMARKED = RULE3_PAGE.replace(
    "| $0.4097321837$\\* | [KR2026] | Candidate. |",
    "| $0.4097321837$\\* | [KR2026] | Candidate. |\n| $0.4500$ | [New2026] | Fresh. |")


def test_marker_cleared_is_seen_whatever_the_marker_syntax():
    """The repository writes the marker four ways; all four must be caught."""
    for marker in ("*", "\\*", "^\\*$", "$\\*"):
        cell = "$0.4097321837$" + marker if not marker.startswith("^") \
            else "$0.4097321837" + marker
        before = {("upper", "0.4097321837"): True}
        assert triage.bounds.is_row_starred(cell), cell
    was = triage._page_markers(RULE3_PAGE)
    now = triage._page_markers(RULE3_CLEARED)
    assert was[("upper", "0.4097321837")] is True, was
    assert now[("upper", "0.4097321837")] is False, now


def test_adding_an_unmarked_row_is_seen():
    was = triage._page_markers(RULE3_PAGE)
    now = triage._page_markers(RULE3_ADDED_UNMARKED)
    fresh = [s for s, v in now.items() if v is False and s not in was]
    assert fresh == [("upper", "0.4500")], fresh


ELIDED_PAGE = """\
# C_83a

## Known upper bounds

| Bound | Reference | Comments |
| --- | --- | --- |
| $0.30366327$ | [MR1987] | Published. |
| $0.30366300289873265859\\!\\ldots\\!1759221$* (width $10^{-221}$) | [Du2026-83a] | Candidate. |

## Known lower bounds

| Bound | Reference | Comments |
| --- | --- | --- |
| $0.30366300289873265859\\!\\ldots\\!1759220$\\* (width $10^{-221}$) | [Du2026-83a] | Candidate. |
"""


def test_marker_cleared_on_an_elided_cell_is_seen():
    """#1321, 20 Dec: both 83a markers came off cells the parser cannot read,
    and the branch read MERGEABLE. An unparsed cell must still be watched."""
    cleared = ELIDED_PAGE.replace("1759221$*", "1759221$").replace("1759220$\\*", "1759220$")
    was, now = triage._page_markers(ELIDED_PAGE), triage._page_markers(cleared)
    gone = sorted(s[0] for s, v in was.items() if v and now.get(s) is False)
    assert gone == ["lower", "upper"], (was, now)
    # and a reformatted-but-still-starred elided row is not a removal
    restyled = ELIDED_PAGE.replace("1759221$*", "1759221$\\*")
    now = triage._page_markers(restyled)
    assert [s for s, v in was.items() if v and now.get(s) is False] == []


def test_an_unparsed_unmarked_row_added_is_seen():
    added = ELIDED_PAGE.replace(
        "| $0.30366327$ | [MR1987] | Published. |",
        "| $0.30366327$ | [MR1987] | Published. |\n"
        "| $0.30366300289873265859\\!\\ldots\\!1759300$ | [New2026] | Fresh. |")
    was, now = triage._page_markers(ELIDED_PAGE), triage._page_markers(added)
    fresh = [s for s, v in now.items() if v is False and s not in was]
    assert len(fresh) == 1 and fresh[0][0] == "upper", fresh
    assert triage._short(fresh[0][1]).startswith("$0.3036630028987326585"), fresh


def test_an_ordinary_asterisked_improvement_is_not_flagged():
    """The guard must stay quiet on the overwhelmingly common branch."""
    better = RULE3_PAGE.replace(
        "| $0.4097321837$\\* | [KR2026] | Candidate. |",
        "| $0.4097321837$\\* | [KR2026] | Candidate. |\n"
        "| $0.4000$\\* | [New2026] | Better. |")
    was, now = triage._page_markers(RULE3_PAGE), triage._page_markers(better)
    cleared = [s for s, v in was.items() if v and now.get(s) is False]
    fresh = [s for s, v in now.items() if v is False and s not in was]
    assert cleared == [], cleared
    assert fresh == [], fresh



def test_unmarked_row_sharing_eighty_digits_with_a_starred_row_is_seen():
    """#1762, 1 Jan: 21c's new unmarked 150-digit row and the asterisked
    240-digit row agree to the ~80 digits the parser keeps, so both landed in
    one slot and the starred row hid the unmarked one."""
    digits = "2306073618964546098606595074855350275979184367701596338458912385850857226046527985310802"
    page = ("# C_21c\n\n## Known lower bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n"
            "| $>0.%s1234$\\* | [Pin] | Candidate. |\n" % digits)
    added = page + "| $\\ge 0.%s5678$ | [Du] | Registered. |\n" % digits
    was, now = triage._page_markers(page), triage._page_markers(added)
    fresh = [s for s, v in now.items() if v is False and s not in was]
    assert len(fresh) == 1 and fresh[0][0] == "lower", (was, now)
    cleared = [s for s, v in was.items() if v and now.get(s) is False]
    assert cleared == [], cleared


def test_carried_verbatim_reports_only_the_lines_left_out():
    cons = {"| 0.3075* | [A] |", "- [A] ref", "| 0.30745* | [T] |", "- [T] ref"}
    assert triage.carried_verbatim(cons, {"| 0.30745* | [T] |", "- [T] ref"}) == []
    assert triage.carried_verbatim(cons, {"| 0.30745* | [T] | reworded", "- [T] ref"}) == \
        ["| 0.30745* | [T] | reworded"]

def test_writes_outside_content():
    assert triage.writes_outside_content(
        ["constants/1a.md", "README.md", "progress.md"]) == []
    # #941's exact file list
    assert triage.writes_outside_content(
        ["scripts/bounds.py", "scripts/check_pages.py",
         "scripts/test_check_pages.py"]) == [
        "scripts/bounds.py", "scripts/check_pages.py",
        "scripts/test_check_pages.py"]
    # a branch that edits the gate *and* a page is still editing the gate
    assert triage.writes_outside_content(
        ["constants/13a.md", "scripts/bounds.py"]) == ["scripts/bounds.py"]
    assert triage.writes_outside_content(
        [".github/workflows/maintenance.yml"]) == [
        ".github/workflows/maintenance.yml"]


def test_short_trims_a_long_parsed_value():
    long = "1.3043656742343524064784521432961882195446314215191071804249"
    assert triage._short(long).endswith("...")
    assert len(triage._short(long)) == 25
    assert triage._short("0.4097321837") == "0.4097321837"

def test_post_merge_comments():
    comments = [(5, "alice", "Replayed the certificate independently.\nDetails...", "2026-12-26T10:00:00Z"),
                (5, "alice", "before merge", "2026-12-24T10:00:00Z"),
                (5, triage.OWNER, "thanks, merged", "2026-12-26T11:00:00Z"),
                (6, "bob", "an issue thread", "2026-12-26T12:00:00Z"),
                (7, "carol", "closed unmerged", "2026-12-26T12:00:00Z")]
    out = triage.post_merge_comments(comments, {5: "2026-12-25T00:00:00Z", 7: None})
    assert list(out) == [5] and len(out[5]) == 1
    when, who, first, _ = out[5][0]
    assert who == "alice" and first.startswith("Replayed")


def test_open_issues_skips_prs_and_bots_and_flags_replays():
    issues = [
        {"number": 10, "title": "a PR", "user": {"login": "alice"},
         "body": "replayed", "created_at": "2026-12-26T00:00:00Z",
         "pull_request": {}},
        {"number": 511, "title": "Maintenance report",
         "user": {"login": "github-actions[bot]"}, "body": "replayed",
         "created_at": "2026-12-02T00:00:00Z"},
        {"number": 512, "title": "Bot check",
         "user": {"login": "auto-checker", "type": "Bot"}, "body": "replayed",
         "created_at": "2026-12-26T00:00:00Z"},
        {"number": 1498, "title": "110a, 110b: independent replay: PASS",
         "user": {"login": "Lastoneparis"}, "body": "I replayed both.",
         "created_at": "2026-12-26T00:01:27Z"},
        {"number": 1500, "title": "Scope question",
         "user": {"login": "bob"}, "body": "Does this constant belong?",
         "created_at": "2026-12-27T00:00:00Z"},
        {"number": 1501, "title": "3e check",
         "user": {"login": "carol"}, "body": "This claim is incorrect.",
         "created_at": "2026-12-27T12:00:00Z"},
    ]
    out = triage.open_issues(issues)
    assert [r[0] for r in out] == [1498, 1500, 1501], out
    assert out[0][2] == "Lastoneparis" and out[0][4] == ["replay"]
    assert out[1][2] == "bob" and out[1][4] == []
    assert out[2][2] == "carol" and out[2][4] == ["objection"]


def test_open_issues_owner_issue_needs_third_party_comment():
    issues = [
        {"number": 20, "title": "owner only",
         "user": {"login": triage.OWNER}, "body": "replayed earlier",
         "created_at": "2026-12-20T00:00:00Z"},
        {"number": 21, "title": "owner with reply",
         "user": {"login": triage.OWNER}, "body": "replayed earlier",
         "created_at": "2026-12-20T00:00:00Z"},
        {"number": 22, "title": "owner with replay reply",
         "user": {"login": triage.OWNER}, "body": "please check",
         "created_at": "2026-12-20T00:00:00Z"},
    ]
    comments = [
        (20, triage.OWNER, "follow-up", "2026-12-21T00:00:00Z"),
        (20, "helper[bot]", "automated note", "2026-12-21T01:00:00Z"),
        (21, "dana", "Here is the value I found.", "2026-12-25T08:00:00Z"),
        (22, "eve", "independently replayed and confirmed", "2026-12-25T09:00:00Z"),
        (22, "helper[bot]", "later bot note", "2026-12-26T09:00:00Z"),
    ]
    out = triage.open_issues(issues, comments)
    assert [r[0] for r in out] == [21, 22], out
    assert out[0][1] == "2026-12-25T08:00:00Z" and out[0][4] == []
    assert out[1][1] == "2026-12-25T09:00:00Z" and out[1][4] == ["replay"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
