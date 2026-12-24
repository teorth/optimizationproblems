"""Regression tests for the offline conflict preview. No GitHub access."""
import check_stale as stale


def readme(page, low, high):
    return f"| [{page}](https://example.org/constants/{page}.html) | Name | {low} | {high} |\n"


def page(*rows):
    return ("## Known upper bounds\n\n| Bound | Reference | Comments |\n|---|---|---|\n"
            + "".join(f"| {bound} | [Du] | {text} |\n" for bound, text in rows))


def diff(base, main, result, previous="", path="README.md"):
    return list(stale.changes(*(stale.cells(path, t) for t in (base, main, result, previous))))


def test_neighboring_cell_and_new_row_at_risk():
    # #747 changes 98a. Taking the PR hunk can undo its neighbours.
    start = readme("98a", "1.5", "2")
    base = start + readme("99a", "0", "0.4*")
    main = start + readme("99a", "0", "0.35*") + readme("102a", "0", "1")
    branch = base.replace("1.5", "1.56")
    found = diff(base, main, stale.preview(main, base, branch))
    assert {k for k, *_ in found} == {"99a upper", "102a lower", "102a upper"}, found
    assert not diff(base, main, main.replace("1.5", "1.56"))


def test_same_readme_line_different_halves():
    base = readme("1a", "1", "4*")
    main = readme("1a", "1", "4")
    branch = readme("1a", "2", "4*")
    assert diff(base, main, branch) == [("1a upper", "changed on main", "4", "4*")]
    assert not diff(base, main, readme("1a", "2", "4"))


def test_old_base_alone_is_not_a_warning():
    # #754. Edits far apart in the same file merge without losing a cell.
    base = "".join(readme(f"{i}a", "0", "10") for i in range(1, 12))
    main = base.replace("10 |", "9 |", 1)
    branch = base.replace(readme("11a", "0", "10"), readme("11a", "0", "8"))
    merged = stale.preview(main, base, branch)
    assert merged == branch.replace("10 |", "9 |", 1)
    assert not diff(base, main, merged)


def test_synced_branch_restores_an_old_comment():
    # #764 had already synced the correction, then reintroduced the old text.
    old = ("7.06780*", "finite ratio < 7.081648")
    fixed = ("7.06780*", "finite ratio < 7.081649")
    new = ("7.081181740346522", "new measurement")

    def audit(row):
        return diff(page(fixed), page(fixed), page(row, new), page(old), "constants/22b.md")

    [(key, reason, before, after)] = audit(old)
    assert key == "upper [Du]" and reason == "older version restored"
    assert "7.081649" in before and "7.081648" in after
    assert not audit(fixed)
    assert not audit(("7.06780*", "new evidence"))


def test_comment_changed_on_main():
    # #746. A new row immediately below a corrected one.
    old = ("2.27*", "old text")
    base = page(old)
    main = page(("2.27*", "corrected text"))
    branch = page(old, ("2.16*", "new result"))
    [(key, _, before, after)] = diff(base, main, stale.preview(main, base, branch),
                                     path="constants/81a.md")
    assert key == "upper [Du]" and "corrected" in before and "old" in after


def test_marker_reversion_even_after_sync():
    now = page(("0.5", "replayed"))
    old = page(("0.5*", "replayed"))
    assert len(diff(now, now, old, old, "constants/1a.md")) == 1


def test_rows_without_outer_pipes_keep_their_reference():
    # 22c is written this way.
    bare = "\n".join(line.strip("| ") for line in page(("4*", "claimed")).split("\n"))
    assert stale.cells("constants/22c.md", bare) == {"upper [Du]": {"4* | claimed": 1}}


def test_repeated_reference_and_reordering():
    row, other = ("0.7", "first"), ("0.6", "second")
    base, main = page(row, other), page(row, row, other)
    assert not diff(base, main, page(row, other, row), path="constants/1a.md")
    assert len(diff(base, main, base, path="constants/1a.md")) == 1


def test_progress_only_conflict_and_escaped_pipe():
    base = readme("1a", "1", "2").replace("Name", r"Name \| description")
    assert not diff(base, base + "## Recent progress\n- One\n", base + "- Two\n")
    assert len(diff(base, base.replace("2 |", "2* |"), base)) == 1

def test_malformed_readme_cannot_look_clean():
    try:
        stale.cells("README.md", "| [1a](/constants/1a.html) | Missing upper | 0 |")
    except ValueError:
        return
    raise AssertionError("incomplete README row accepted")


def test_excerpt_shows_the_changed_digit_in_a_long_comment():
    prefix = "unchanged text " * 30
    line = stale.excerpt(prefix + "7.081649", prefix + "7.081648")
    assert len(line) < 180 and "7.081649" in line and "7.081648" in line


def progress(*entries):
    """A progress.md section. Each entry is (page, text)."""
    return ("# Recent progress\n\nPreamble with a [link](README.md).\n\n"
            "## Recent progress\n\n"
            + "".join(f"- [{pg}](https://example.org/constants/{pg}.html) {txt}\n"
                      for pg, txt in entries))


def test_a_dropped_progress_entry_is_found():
    """#814's resolution discarded 588 lines that looked like the old list."""
    base = progress(("4a", "**old**, 1 Dec 2026: a."))
    main = progress(("4a", "**new**, 14 Dec 2026: b."), ("4a", "**old**, 1 Dec 2026: a."))
    # A resolution that keeps only the branch's own entry loses main's.
    found = diff(base, main, progress(("4a", "**old**, 1 Dec 2026: a.")), path="progress.md")
    assert len(found) == 1, found
    key, reason, old, new = found[0]
    assert key == "4a progress" and reason == "changed on main", found
    assert "**new**, 14 Dec 2026" in old, old


def test_entries_of_one_constant_do_not_collapse():
    """Several entries share a key, so losing the new one among them still shows.

    As everywhere else here, only a loss of something main changed since the
    fork is reported: a branch simply deleting an old entry is a different
    defect and not what this checker is for.
    """
    rows = [("4a", "**one**, 1 Dec 2026: a."), ("4a", "**two**, 2 Dec 2026: b."),
            ("4a", "**three**, 3 Dec 2026: c.")]
    base, main = progress(*rows[1:]), progress(*rows)
    assert not diff(base, main, main, path="progress.md")
    found = diff(base, main, progress(*rows[1:]), path="progress.md")
    assert len(found) == 1 and found[0][0] == "4a progress", found
    assert "**one**" in found[0][2], found
    # the two untouched siblings are not reported as missing
    assert all("**two**" not in f[2] and "**three**" not in f[2] for f in found), found


def test_progress_preamble_and_other_sections_are_ignored():
    """Only bullets under the section count; the file header has links too."""
    main = progress(("4a", "**x**, 1 Dec 2026: a."))
    trimmed = main.replace("Preamble with a [link](README.md).\n", "")
    assert not diff(main, main, trimmed, path="progress.md")
    tail = main + "\n## Something else\n\n- [4a](https://example.org/constants/4a.html) not progress\n"
    assert not diff(tail, tail, main, path="progress.md")


def test_an_edited_progress_entry_reads_as_a_change_not_a_loss():
    base = progress(("1b", "**bound**, 1 Dec 2026: 0.3808548869841266."))
    main = progress(("1b", "**bound**, 1 Dec 2026: 0.3808548869841267."))
    found = diff(base, main, base, path="progress.md")
    assert len(found) == 1 and found[0][0] == "1b progress", found
    assert "-> " in stale.excerpt(found[0][2], found[0][3]), found
