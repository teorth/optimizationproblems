#!/usr/bin/env python3
"""Which edits on main could a conflict resolution silently undo?

Run from the repository root with two local refs, e.g.
    python3 scripts/check_stale.py main pr-747
    python3 scripts/check_stale.py main pr-747 --result resolved-merge

By default simulate taking the PR side of conflicting hunks in Markdown
tables. With --result, inspect the actual resolved tree instead. In both
cases use the pre-merge main ref. README bound cells, constant page
bound tables and the Recent progress entries of progress.md are in scope.

progress.md only engages with --result. A branch cut before the list moved
there on 14 Dec 2026 does not carry the file at all, so there is nothing it
could revert and the preview stays quiet; but resolving such a branch means
discarding hundreds of lines that look like the old list, and --result on the
resolved tree is what checks none of them went missing. An exact rollback can also be found
one file revision before the merge base, as in #764. Review findings by
hand. Exit 0 for no findings, 1 for review, 2 for an incomplete check.
"""
import argparse
from collections import Counter, defaultdict
from pathlib import Path
import re
import subprocess
import tempfile

import bounds
from triage import ROW_KEY


def cells(path, text):
    """Group by README half or page row, preserving duplicate rows and comments."""
    out = defaultdict(Counter)
    lines = text.splitlines()
    if path == "README.md":
        for line in lines:
            if not line.lstrip().startswith("|"):
                continue
            parts = re.split(r"(?<!\\)\|", line.strip().strip("|"))
            match = ROW_KEY.search(parts[0])
            if not match:
                continue
            if len(parts) != 4:
                raise ValueError(f"Cannot split README row for {match[1]}")
            for side, value in zip(("lower", "upper"), parts[2:]):
                out[match[1] + " " + side][value.strip()] += 1
    elif path == "progress.md":
        # One Counter per constant, holding whole entries, so an edited entry
        # shows as a change within its key while a dropped one shows as a loss,
        # and a constant with several entries does not collapse them.
        section = False
        for line in lines:
            if line.startswith("## "):
                section = line.startswith("## Recent progress")
                continue
            entry = line.strip()
            if not section or not entry.startswith("- "):
                continue
            match = ROW_KEY.search(entry)
            out[(match[1] if match else "unlinked") + " progress"][entry] += 1
    else:
        lines = bounds.with_outer_pipes(text).splitlines()
        rows, _ = bounds.bound_table_sections(text)
        for side, records in rows.items():
            for ln, bound, comments in records:
                ref = lines[ln - 1].split("|")[2].strip()
                # Keep the marker in the value so a reverted marker can
                # match even if the reference has several distinct bounds.
                out[f"{side} {ref}"][f"{bound} | {comments}"] += 1
    return out


def changes(base, main, result, previous):
    """Look for lost edits since the fork, or an earlier version brought back.

    A branch can reintroduce obsolete text even after syncing with main
    (#764). Compare to the version of this file immediately before the
    fork's version, and require an exact return to an old value.
    """
    for key, current in sorted(main.items()):
        lost = current - result.get(key, Counter())
        if not lost:
            continue
        original = base.get(key, Counter())
        added = result.get(key, Counter()) - current
        recent = lost & (current - original)
        prior = added & (previous.get(key, Counter()) - original)
        if recent:
            restored = added & original
            yield key, "changed on main", next(iter(recent)), next(iter(restored or added), None)
        elif prior:
            yield key, "older version restored", next(iter(lost)), next(iter(prior))


def git(*args):
    return subprocess.run(["git", *args], check=True, stdout=subprocess.PIPE,
                          encoding="utf-8").stdout


def files(commit):
    blobs = {}
    for entry in git("ls-tree", "-rz", commit, "--",
                     "README.md", "progress.md", "constants").split("\0"):
        if entry:
            meta, path = entry.split("\t", 1)
            if path in ("README.md", "progress.md") or re.fullmatch(r"constants/\d+[a-z]\.md", path):
                blobs[path] = meta.split()[2]
    return blobs


def preview(main, base, branch):
    """Leave the worktree, index and object database untouched."""
    if main == base or main == branch:
        return branch
    if branch == base:
        return main
    with tempfile.TemporaryDirectory() as folder:
        paths = [Path(folder) / name for name in ("main", "base", "branch")]
        for path, data in zip(paths, (main, base, branch)):
            path.write_bytes(data.encode("utf-8"))
        return git("merge-file", "-p", "--theirs", *paths)


def audit(main, branch, result=None):
    if git("rev-parse", "--is-shallow-repository").strip() == "true":
        raise ValueError("Full history required for the previous version of each file")
    if git("rev-parse", "--show-prefix").strip():
        raise ValueError("Run from the repository root")

    def resolve(ref):
        return git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").strip()

    main, branch = resolve(main), resolve(branch)
    bases = git("merge-base", "--all", main, branch).splitlines()
    if len(bases) != 1:
        raise ValueError("Expected one merge base")
    base = bases[0]
    old, current = files(base), files(main)
    proposed = files(git("rev-parse", "--verify", "--end-of-options",
                         result + "^{tree}").strip() if result else branch)
    if "README.md" not in current:
        raise ValueError("Missing README.md on main")

    def read(blob):
        return git("cat-file", "blob", blob) if blob else ""

    for path in sorted(current):
        if proposed.get(path) == (current if result else old).get(path):
            continue
        before = read(old.get(path))
        now = read(current[path])
        after = read(proposed.get(path))
        if not result:
            after = preview(now, before, after)
        main_cells, next_cells = cells(path, now), cells(path, after)
        if main_cells == next_cells:
            continue
        history = git("log", "--first-parent", "-2", "--format=%H", base, "--", path).splitlines()
        previous = read(files(history[1]).get(path)) if len(history) == 2 else ""
        for change in changes(cells(path, before), main_cells, next_cells, cells(path, previous)):
            yield (path, *change)


def excerpt(old, new):
    if new is None:
        return old[:80] + " -> removed"
    # The tiny edit in #764 was hundreds of characters into the Comments cell.
    i = 0
    while i < min(len(old), len(new)) and old[i] == new[i]:
        i += 1
    span = slice(None) if max(len(old), len(new)) <= 90 else slice(max(0, i - 25), i + 40)
    return f"{old[span]} -> {new[span]}"


def main():
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("main")
    parser.add_argument("branch")
    parser.add_argument("--result", help="Commit or tree with the actual resolution")
    args = parser.parse_args()
    try:
        findings = list(audit(args.main, args.branch, args.result))
    except (OSError, subprocess.CalledProcessError, ValueError) as e:
        parser.error(str(e))
    print("Resolved tree" if args.result else "Preview taking the PR side of conflicts")
    for path, key, reason, old, new in findings:
        print(f"{path} {key} ({reason}): {excerpt(old, new)}")
    print(f"Entries to review: {len(findings)}")
    return int(bool(findings))


if __name__ == "__main__":
    raise SystemExit(main())
