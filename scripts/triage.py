#!/usr/bin/env python3
r"""Triage the open pull requests, and say which need a human.

Written for a recurring maintenance pass. It makes no changes: it reads the
repository and the GitHub API and prints a report, optionally as JSON.

For every open pull request it works out:

  * which constant pages it touches, and how many other open branches touch them
    (a "cluster" cannot be merged one branch at a time -- see CONTRIBUTING's
    section on submitting against a page that already has an open pull request);
  * whether the reference keys it adds are *already* on those pages, which means
    a consolidation has carried its content and the branch is superseded;
  * whether anyone other than its author has posted a replay in its thread,
    which is what CONTRIBUTING requires before an asterisk can come off;
  * whether anyone has posted something that reads like an objection;
  * the numeric claims in its title, checked against the page's current README
    cell for direction (does it improve the half it targets?) and for crossing
    (does it pass the bound on the other side?).

Then it sorts them:

  MERGEABLE   alone on its page, no conflict, not a draft -- mechanical
  SUPERSEDED  its keys are already on the page; close it
  CLUSTER     shares a page with other open branches; needs a consolidation
  HOLD        draft, conflicting, flagged, or a claim that fails a check

Usage:
  python3 scripts/triage.py [--json FILE] [--repo OWNER/NAME] [--no-comments]

Requires `gh` on PATH and authenticated. Pure standard library otherwise.
"""
import argparse
import collections
import json
import os
import re
import subprocess
import sys

# Pull request titles carry mathematics -- superscripts, dashes, accented names.
# On a cp1252 console, printing one raised UnicodeEncodeError and the report
# died part-way through a bucket, so the buckets after it were never seen. A
# triage tool that shows less than the whole queue is the defect it exists to
# prevent, so encoding trouble degrades to a replacement character instead.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

REPO = "teorth/optimizationproblems"
OWNER = REPO.split("/")[0]

KEYDEF = re.compile(r'^([+-])\s*-\s*(?:<a id="([^"]+)"></a>\s*)?\*{0,2}\[([^\]]+)\]')
ROW = re.compile(r"^\|\s*\[([^\]]+)\]\(([^)]*)\)\s*\|")
NUM = re.compile(r"\d+\.\d+")

REPLAY = re.compile(r"independent(ly)?\s+(exact\s+)?replay|second-party replay|replayed",
                    re.I)

# A comment that *asks* for a replay matches REPLAY just as well as one that
# reports a replay, and the maintainer's own request to a row's author is the
# commonest such comment here. Reported as "replayed by: teorth" it read as an
# independent replay plus a maintainer signoff -- both grounds CONTRIBUTING
# accepts for clearing an asterisk -- assembled out of a question about whether
# to clear one. A regex over prose cannot tell that a replay happened; at most
# it can point at a thread worth reading, and the output must not promise more.
REPLAY_ASK = re.compile(
    r"\b(could you|can you|would you|please confirm|holding until|awaiting|"
    r"asked|requesting|has anyone|did anyone|signs? off|confirm whether|"
    r"i did not verify|will not run|not verif)\b", re.I)
# A consolidation request already sitting in a thread. The recurring pass is
# told to ask each cluster for one consolidated branch, and with nothing to
# tell it the request had already been made it would re-post every 48 hours --
# twenty contributor-facing comments a pass, indefinitely. So the fact is
# computed here rather than judged from prose: the pass asks only where no
# request is recorded, or where the cluster has grown since one was.
ASKED = re.compile(r"issue #453|one consolidated branch|#453", re.I)

OBJECT = re.compile(
    r"\b(does not hold|is false|not an upper bound|not a lower bound|below its exact|"
    r"error in|bug in|incorrect|cannot reproduce|does not reproduce|retract|withdraw)\b",
    re.I)


def sh(args, check=False):
    p = subprocess.run(args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if check and p.returncode:
        sys.stderr.write(p.stderr)
    return p.stdout


def die(msg):
    """Stop with a non-zero exit. Never report an empty queue we cannot see."""
    sys.stderr.write("triage.py: %s\n" % msg)
    sys.exit(2)


def gh_api(path):
    """One REST call. Fails loudly rather than yielding nothing.

    REST, not `gh pr list --json`: the latter is GraphQL-backed and is refused
    in some environments, where it used to leave every bucket silently empty.
    """
    p = subprocess.run(["gh", "api", path], capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    if p.returncode:
        die("gh api %s failed (exit %d): %s"
            % (path, p.returncode, (p.stderr or "").strip()[:300]))
    try:
        return json.loads(p.stdout)
    except json.JSONDecodeError:
        die("gh api %s returned unparseable output: %s"
            % (path, (p.stdout or "").strip()[:200]))


def gh_paged(path, cap=20):
    """Every page of a REST collection."""
    out, page = [], 1
    joiner = "&" if "?" in path else "?"
    while page <= cap:
        rows = gh_api("%s%sper_page=100&page=%d" % (path, joiner, page))
        if not isinstance(rows, list):
            die("expected a list from %s" % path)
        out.extend(rows)
        if len(rows) < 100:
            return out
        page += 1
    die("more than %d pages from %s" % (cap, path))


def contests_a_cell(base, ref, files):
    """True when a branch could actually collide with another on the same page.

    The cluster rule exists for exactly one failure mode: two branches asserting
    different values for a shared README cell, so that whichever lands second
    reasserts its own and silently reverts the first. A branch that adds no
    bound-table row, defines no reference key, and does not touch README.md
    cannot cause that, however many other branches touch the same page.

    #523 was such a branch -- two prose bullets under "Additional comments" --
    and it sat in CLUSTER behind a held branch for three days, waiting for a
    consolidation that would have had nothing to consolidate. Sharing a page is
    not the thing that makes a merge unsafe; contesting a cell is.
    """
    if "README.md" in files:
        return True
    diff = sh(["git", "diff", "--unified=0", base, ref, "--"] + [
        f for f in files if f.startswith("constants/")])
    # A row edit contests the cell only if the Bound or Reference cell moves.
    # Editing only the Comments column -- which is what recording a replay does --
    # cannot reassert a value or collide on a key, so it is not a cluster. #540
    # edited 31 rows across 20 pages that way and was reported as a cluster member
    # on every one of them; #561 was bucketed with #558 on 89a for the same reason.
    rows = {"+": {}, "-": {}}
    for line in diff.split("\n"):
        if line[:3] in ("+++", "---") or not line or line[0] not in "+-":
            continue
        if KEYDEF.match(line):
            return True            # a reference key definition
        body = line[1:]
        if not body.lstrip().startswith("|"):
            continue
        cells = body.split("|")
        if len(cells) < 3:
            return True            # malformed; assume the worst
        key = (cells[1].strip(), cells[2].strip())   # Bound and Reference
        rows[line[0]][key] = rows[line[0]].get(key, 0) + 1
    # a Bound/Reference pair that appears on one side only is an added, removed or
    # altered bound; one that appears on both sides is a comment-only edit
    if rows["+"] != rows["-"]:
        return True
    return False


def conflicts_with_head(ref):
    """True when merging ref into HEAD conflicts. Decided locally.

    GitHub computes `mergeable` lazily and reports null until it has, so a
    branch can appear freshly mergeable from one pass to the next with nothing
    about it changed. git merge-tree answers the same question deterministically
    and without touching the working tree.
    """
    p = subprocess.run(["git", "merge-tree", "--write-tree", "HEAD", ref],
                       capture_output=True, text=True,
                       encoding="utf-8", errors="replace")
    return p.returncode != 0


# ---------------------------------------------------------------- the README

def readme_cells(root):
    """{page-id: (lower_cell, upper_cell)} from the README table."""
    cells = {}
    path = os.path.join(root, "README.md")
    for line in open(path, encoding="utf-8"):
        m = ROW.match(line)
        if not m:
            continue
        parts = line.split("|")
        if len(parts) < 6:
            continue
        href = m.group(2)
        page = href.rsplit("/", 1)[-1].replace(".html", "")
        cells[page] = (parts[3].strip(), parts[4].strip())
    return cells


def plain(cell):
    """The decimals in a cell, as floats, or [] when it is a closed form."""
    return [float(x) for x in NUM.findall(cell)]


HELD = re.compile(r"\*\*#(\d+)\*\*")


def held_numbers(root):
    """Pull requests the maintainer has parked, from MAINTENANCE.md.

    A decision to hold something must outlive the pass that made it: GitHub
    recomputes mergeability, so a branch held for a missing source can look
    freshly mergeable a day later. Anything bold-referenced as **#N** in the
    deferred queue is reported as HELD and never as MERGEABLE.
    """
    path = os.path.join(root, "MAINTENANCE.md")
    if not os.path.exists(path):
        return set()
    text = open(path, encoding="utf-8").read()
    i = text.find("## Deferred queue")
    if i < 0:
        return set()
    j = text.find("\n## ", i + 4)
    return {int(n) for n in HELD.findall(text[i:j if j > 0 else len(text)])}


# ----------------------------------------------------------- superseded check

def keys_added(base, ref, path):
    # A reference entry that the branch merely edits shows up on both a '-'
    # and a '+' line.  Only a key with no '-' line is new; counting edited
    # entries as added made a branch that amends an existing reference (#479,
    # which added a Palomar link to [Kir2026]) look already superseded.
    plus, minus = set(), set()
    for line in sh(["git", "diff", base, ref, "--", path]).split("\n"):
        m = KEYDEF.match(line)
        if m:
            (plus if m.group(1) == "+" else minus).add(m.group(2) or m.group(3))
    out = plus - minus
    return out


def landed(root, pages, base, ref):
    """For each page: 'landed', 'pending', or 'no-keys'."""
    verdict = {}
    for path in pages:
        keys = keys_added(base, ref, path)
        full = os.path.join(root, path)
        if not keys:
            verdict[path] = ("no-keys", [])
        elif not os.path.exists(full):
            verdict[path] = ("page-absent", sorted(keys))
        else:
            cur = open(full, encoding="utf-8").read()
            missing = sorted(k for k in keys if ("[%s]" % k) not in cur)
            verdict[path] = ("landed" if not missing else "pending", missing)
    return verdict


# ------------------------------------------------------------- claim checking

def added_bound_values(base, ref, pages):
    """The decimals in the Bound cell of every bound row this branch adds.

    The direction check used to read the title, which is prose and may name any
    quantity at all. #548 was titled

        93a: improved lower bound A_+(1) > 0.5503 (C_93 > 0.30283009*)

    and the check compared 0.5503 -- which is A_+(1), not the constant -- against
    the C_93 cell, and reported CROSSES on a row that crosses nothing: the page
    defines C_93 = A_+(1)^2, and 0.5503^2 = 0.30283009 sits correctly between the
    cell's two halves. Reading the Bound cell of the rows actually added gets the
    claim about the constant instead of whatever the title happens to mention.

    Returns an empty list when no bound row is added, in which case the caller says
    nothing: silence is the right failure here, not a guess.
    """
    out = []
    for page in pages:
        diff = sh(["git", "diff", base, ref, "--", page])
        for line in diff.split("\n"):
            if not line.startswith("+|") or line.startswith("+++"):
                continue
            cells = line[1:].split("|")
            if len(cells) < 3:
                continue
            bound = cells[1]
            if bound.strip().lower() in ("bound", "") or set(bound.strip()) <= set("- :"):
                continue
            out.extend(float(x) for x in NUM.findall(bound))
    return out

def claim_check(title, cells, pages, vals):
    """Compare decimals in the title against the page's current cell.

    Returns a list of human-readable notes. Deliberately conservative: it only
    speaks when it can read both the claim and the cell as plain decimals.
    """
    notes = []
    if not vals or len(pages) != 1:
        return notes
    page = pages[0][len("constants/"):-len(".md")]
    cell = cells.get(page) or cells.get(page.rstrip("ab cdef")) or None
    if cell is None:
        for k in cells:
            if page.startswith(k) or k.startswith(page[:-1]):
                cell = cells[k]
                break
    if cell is None:
        return notes
    lo, up = plain(cell[0]), plain(cell[1])
    t = title.lower()
    side = ("lower" if "lower" in t else "upper" if "upper" in t else None)
    for v in vals:
        if side == "upper" and up and v >= max(up):
            notes.append("claimed upper %g is not below the cell's %g" % (v, max(up)))
        if side == "lower" and lo and v <= min(lo):
            notes.append("claimed lower %g is not above the cell's %g" % (v, min(lo)))
        if side == "lower" and up and v > max(up):
            notes.append("CROSSES: claimed lower %g exceeds the upper cell %g" % (v, max(up)))
        if side == "upper" and lo and v < min(lo):
            notes.append("CROSSES: claimed upper %g is below the lower cell %g" % (v, min(lo)))
    return notes


# ------------------------------------------------------------------- the pass

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", metavar="FILE")
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--no-comments", action="store_true",
                    help="skip the comment scan (faster, loses replay signals)")
    ap.add_argument("--root", default=os.path.join(os.path.dirname(
        os.path.abspath(__file__)), ".."))
    a = ap.parse_args(argv)
    root = a.root

    raw = gh_paged("repos/%s/pulls?state=open" % a.repo)
    prs = [{"number": r["number"], "title": r.get("title") or "",
            "author": {"login": (r.get("user") or {}).get("login", "")},
            "createdAt": r.get("created_at") or "", "updatedAt": r.get("updated_at") or "",
            "isDraft": bool(r.get("draft")), "mergeable": None, "files": None}
           for r in raw]
    if not prs:
        print("no open pull requests")
    cells = readme_cells(root)
    held = held_numbers(root)

    # one bulk pass over recent comments, cheaper than per-PR calls
    replays, objections = collections.defaultdict(set), collections.defaultdict(set)
    asked = {}
    if not a.no_comments:
        for page in range(1, 9):
            rows = gh_api("repos/%s/issues/comments"
                          "?sort=created&direction=desc&per_page=100&page=%d"
                          % (a.repo, page))
            if not rows:
                break
            for c in rows:
                try:
                    n = int(c["issue_url"].rsplit("/", 1)[-1])
                except (KeyError, ValueError):
                    continue
                body, who = c.get("body") or "", (c.get("user") or {}).get("login", "")
                # The maintainer is never counted as a third-party replayer. A
                # maintainer signoff is one of the four grounds in its own right
                # and is recorded deliberately, never inferred from prose -- and
                # the maintainer writes about replays constantly, so every such
                # comment would otherwise show up as evidence of one.
                if who == OWNER:
                    pass
                elif REPLAY.search(body) and not REPLAY_ASK.search(body):
                    replays[n].add(who)
                if OBJECT.search(body):
                    objections[n].add(who)
                if ASKED.search(body):
                    when = (c.get("created_at") or "")[:10]
                    if n not in asked or when > asked[n][0]:
                        asked[n] = (when, who)

    by_page = collections.defaultdict(list)
    for p in prs:
        n, ref = p["number"], "triage/pr%d" % p["number"]
        sh(["git", "fetch", "-q", "origin", "pull/%d/head:%s" % (n, ref), "-f"])
        p["_ref"] = ref
        p["_base"] = sh(["git", "merge-base", "HEAD", ref]).strip()
        if not p["_base"]:
            die("no merge base for #%d; the branch fetch is failing" % n)
        p["_files"] = sh(["git", "diff", "--name-only", p["_base"], ref]).split()
        p["_pages"] = sorted(f for f in p["_files"] if f.startswith("constants/"))
        p["mergeable"] = "CONFLICTING" if conflicts_with_head(ref) else "MERGEABLE"
        p["_contests"] = contests_a_cell(p["_base"], ref, p["_files"])
        if p["_contests"]:
            for g in p["_pages"]:
                by_page[g].append(n)

    out = []
    for p in prs:
        n, ref, base = p["number"], p["_ref"], p["_base"]
        verdict = landed(root, p["_pages"], base, ref)

        author = (p.get("author") or {}).get("login", "")
        others = sorted(replays.get(n, set()) - {author})
        flags = sorted(objections.get(n, set()) - {author})
        notes = claim_check(p["title"], cells, p["_pages"],
                            added_bound_values(base, ref, p["_pages"]))
        if p["_contests"]:
            cluster = max((len(by_page[g]) for g in p["_pages"]), default=1)
        else:
            cluster = 1
            others_here = sorted(set(sum((by_page[g] for g in p["_pages"]), [])))
            if others_here:
                notes = notes + [
                    "shares %s with %s, but adds no bound row, no reference key "
                    "and no README change, so it cannot contest a cell"
                    % (",".join(g[len("constants/"):-len(".md")]
                                for g in p["_pages"]),
                       " ".join("#%d" % x for x in others_here))]

        # HELD outranks SUPERSEDED. A park is an explicit maintainer decision, and
        # "its reference keys are already on the page" must not override it. When a
        # pass records a parked branch's evidence without granting its request --
        # as happened to #531, whose [WM2026] key was landed while the marker removal
        # it asked for stayed parked -- the keys land and the decision does not.
        # Reported the other way round, the next pass is told to close a branch the
        # maintainer deliberately left open.
        if n in held:
            kind = "HELD"
        elif p["_pages"] and verdict and all(
                v[0] in ("landed", "no-keys") for v in verdict.values()) and \
                any(v[0] == "landed" for v in verdict.values()):
            kind = "SUPERSEDED"
        elif p["isDraft"] or flags or any("CROSSES" in x for x in notes):
            kind = "HOLD"
        elif cluster > 1:
            # a cluster member's conflict is expected and beside the point: the
            # consolidation supersedes it, so do not report it as a separate hold
            kind = "CLUSTER"
        elif p["mergeable"] == "CONFLICTING":
            kind = "HOLD"
        else:
            kind = "MERGEABLE"

        out.append({
            "number": n, "title": p["title"], "author": author,
            "created": p["createdAt"][:10], "updated": p["updatedAt"][:10],
            "pages": [g[len("constants/"):-len(".md")] for g in p["_pages"]],
            "cluster": cluster, "draft": p["isDraft"],
            "mergeable": p["mergeable"], "kind": kind,
            "landed": {k[len("constants/"):-len(".md")]: v[0] for k, v in verdict.items()},
            "replay_mentioned_by": others, "flagged_by": flags, "claim_notes": notes,
        })
        sh(["git", "update-ref", "-d", "refs/heads/" + ref])

    order = {"SUPERSEDED": 0, "MERGEABLE": 1, "CLUSTER": 2, "HOLD": 3, "HELD": 4}
    out.sort(key=lambda r: (order[r["kind"]], r["number"]))

    for kind in ("SUPERSEDED", "MERGEABLE", "CLUSTER", "HOLD", "HELD"):
        rows = [r for r in out if r["kind"] == kind]
        print("=" * 78)
        print("%s  (%d)" % (kind, len(rows)))
        print("=" * 78)
        for r in rows:
            print("  #%-4d %-16s %-12s %s" % (
                r["number"], r["author"][:16], ",".join(r["pages"])[:12],
                r["title"][:58]))
            if r["cluster"] > 1:
                print("        cluster of %d on %s" % (r["cluster"], ",".join(r["pages"])))
            if r["replay_mentioned_by"]:
                print("        a comment mentions a replay: %s"
                      % ", ".join(r["replay_mentioned_by"]))
                print("        ^ NOT evidence of one. Read the thread before "
                      "acting on it.")
            if r["flagged_by"]:
                print("        FLAGGED by: %s" % ", ".join(r["flagged_by"]))
            for x in r["claim_notes"]:
                print("        claim: %s" % x)
            if r["kind"] == "HELD":
                print("        parked in MAINTENANCE.md; do not merge without reading it")
            if r["kind"] == "SUPERSEDED":
                print("        keys already on: %s" % ", ".join(
                    k for k, v in r["landed"].items() if v == "landed"))
        if not rows:
            print("  (none)")

    clusters = {g[len("constants/"):-len(".md")]: sorted(v)
                for g, v in by_page.items() if len(v) > 1}
    if clusters:
        print()
        print("=" * 78)
        print("CLUSTERS  (%d)" % len(clusters))
        print("=" * 78)
        for g in sorted(clusters, key=lambda k: -len(clusters[k])):
            mem = clusters[g]
            print("  %-8s (%d): %s" % (g, len(mem),
                                       " ".join("#%d" % x for x in mem)))
            have = sorted((asked[x][0], x) for x in mem if x in asked)
            missing = [x for x in mem if x not in asked]
            if have:
                print("           consolidation requested: %s" % ", ".join(
                    "#%d on %s" % (x, d) for d, x in have))
            if missing and have:
                print("           NOT yet asked: %s  <- ask only these"
                      % " ".join("#%d" % x for x in missing))
            elif not have:
                print("           no consolidation request yet  <- ask once")

    if a.json:
        json.dump({"prs": out, "clusters": clusters,
                   "consolidation_requested": {str(k): v for k, v in asked.items()}}, open(a.json, "w", encoding="utf-8"),
                  indent=1)
        print("\nwrote %s" % a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
