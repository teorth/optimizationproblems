#!/usr/bin/env python3
r"""Triage the open pull requests, and say which need a human.

Written for a recurring maintenance pass. It makes no changes: it reads the
repository and the GitHub API and prints a report, optionally as JSON.

For every open pull request it works out:

  * which constant pages it touches, and how many other open branches touch them
    (a "cluster" cannot be merged one branch at a time -- see CONTRIBUTING's
    section on submitting against a page that already has an open pull request);
  * which open branches already carry the other submissions' rows, so the
    maintainer can review them before asking for a consolidation;
  * whether the reference keys it adds are *already* on those pages, which means
    a consolidation has carried its content and the branch is superseded;
  * whether anyone other than its author has posted a replay in its thread,
    which is what CONTRIBUTING requires before an asterisk can come off;
  * whether it deletes a bound row rather than appending beside it, which the
    gate cannot see because the result is a well-formed page (#1273);
  * whether anyone has posted something that reads like an objection;
  * the numeric claims in its title, checked against the page's current README
    cell for direction (does it improve the half it targets?) and for crossing
    (does it pass the bound on the other side?).

Then it sorts them:

  MERGEABLE   alone on its page, no conflict, not a draft -- mechanical
  SUPERSEDED  its keys are already on the page; close it
  CLUSTER     shares a page with other open branches; needs a consolidation
  HOLD        draft, conflicting, flagged, deletes a bound row, or a claim that fails a check

Usage:
  python3 scripts/triage.py [--json FILE] [--repo OWNER/NAME] [--no-comments]
                            [--stale-report FILE] [--allow-behind]

Refuses to run in a shallow clone or when HEAD is behind origin/main: every
bucket is computed against the local tree, so truncated or stale history does
not degrade the report, it invents one.

Requires `gh` on PATH and authenticated. Pure standard library otherwise.
"""
import argparse
import collections
import datetime
from decimal import Decimal
import json
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bounds  # noqa: E402
from check_pages import bound_order, progress_order  # noqa: E402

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
# The word boundary has to be a real one. This line held a literal 0x08 byte
# in its place for days, so "#453" matched only "#453 followed by a backspace"
# -- and a request that cited the issue number read back as never asked, and
# was re-posted every 48 hours. test_asked_pattern pins it.
# The pattern was phrase-literal until 19 Dec, and the maintainer's requests of
# that morning -- "this is a consolidation request", "Consolidation request --",
# "a consolidation is being asked for" -- used neither stock phrase, so every
# open cluster read back as never asked. Only the maintainer's comments are
# read (fold_comment), so the false-positive risk is the maintainer *denying*
# a request, which the lookbehinds exclude. test_asked_pattern pins both sides.
ASKED = re.compile(
    r"one consolidated branch|#453\b"
    r"|(?<!\bno )(?<!\bnot a )(?<!\bnot the )consolidation request"
    r"|consolidation (?:is|was) (?:being )?(?:asked|requested)"
    r"|ask(?:ed|ing)? for (?:a |one )?consolidation", re.I)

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


def fold_comment(n, who, body, when, replays, objections, asked, owner=None):
    """Fold one issue comment into the three per-branch signals it can carry.

    These three rules are the only places where prose sets state that the pass
    then acts on, so they are here, out of the fetch loop, where a test can
    reach them.

    A replay is credited to anybody *except* the maintainer. A maintainer
    signoff is one of the four grounds for clearing an asterisk in its own
    right and is recorded deliberately, never inferred from prose -- and the
    maintainer writes about replays constantly, so every such comment would
    otherwise read as evidence of one.

    An objection counts from anybody, the maintainer included. Reading the
    thread for objections is the whole point of reading the thread.

    Asking is the opposite of both: only the maintainer can have asked, because
    the request comes from the pass. Counting it from anybody meant the flag
    that *suppresses* a consolidation request could be set by the very person
    it would be sent to -- write "#453" on your own branch and the cluster
    reads as already asked. Nothing has abused it; it is prose setting state,
    which is the shape the threat model is about. When this was tightened, 94
    of the 116 ASKED-matching comments in the repository were the maintainer's
    and the other 22 were incidental mentions of the issue number, all on
    closed branches, so no open cluster changed state.
    """
    owner = OWNER if owner is None else owner
    if who != owner and REPLAY.search(body) and not REPLAY_ASK.search(body):
        replays[n].add(who)
    if OBJECT.search(body):
        objections[n].add(who)
    if who == owner and ASKED.search(body):
        if n not in asked or when > asked[n][0]:
            asked[n] = (when, who)


def post_merge_comments(comments, merged_at, owner=None):
    """Comments posted on a merged pull request after it was merged.

    A replay, a dispute or an erratum often arrives after the merge (#1197 on
    4a, the AI-run checks on #1484 and #1497), and the open-PR buckets never
    look there. `comments` is [(number, login, body, created_iso)] for closed
    threads; `merged_at` maps a number to its merge time, or None if the
    thread is an issue or a PR closed unmerged. The maintainer's own comments
    are skipped. Returns {number: [(created, login, first line, signals)]}.
    """
    owner = OWNER if owner is None else owner
    out = collections.defaultdict(list)
    for n, who, body, when in comments:
        m = merged_at.get(n)
        if not m or who == owner or when <= m:
            continue
        signals = [name for name, rx in (("replay", REPLAY), ("objection", OBJECT)) if rx.search(body)]
        first = next((l.strip() for l in body.splitlines() if l.strip()), "")
        out[n].append((when, who, first[:110], signals))
    return out


def open_issues(issues, comments=(), owner=None):
    """Open non-PR issues that may carry a replay, dispute, or question.

    Contributors sometimes post an independent replay or an error report as an
    issue rather than on a merged PR thread (#1498 on 110a/110b, #654 on 100a,
    #348, #349, #352 and #353). `COMMENTS AFTER MERGE` only looks at merged pull
    requests, so those sit unseen until someone checks the issues tab by hand.

    `issues` is the raw list from `repos/<repo>/issues?state=open` (entries
    with a `pull_request` key are skipped). Bot-authored issues (such as the
    automated `Maintenance report` on #511) are skipped. Maintainer-authored
    issues are skipped unless someone else has posted a non-bot comment on
    them, and only non-owner non-bot text is scanned for signals. `comments`
    is the same `[(number, login, body, created_iso)]` sequence passed to
    `post_merge_comments` (the latest 800 repository comments, 8 pages of 100),
    so older replies on maintainer-authored issues fall outside that window.
    Returns `[(number, when, author, title, signals)]` sorted by issue number.
    """
    owner = OWNER if owner is None else owner
    by_num = collections.defaultdict(list)
    for n, who, body, when in comments:
        if who == owner or who.endswith("[bot]"):
            continue
        by_num[n].append((when, who, body))
    out = []
    for r in issues:
        if "pull_request" in r:
            continue
        user = r.get("user") or {}
        who = user.get("login", "")
        if user.get("type") == "Bot" or who.endswith("[bot]"):
            continue
        n = r["number"]
        title = (r.get("title") or "").strip()
        body = r.get("body") or ""
        extra = by_num.get(n, [])
        if who == owner and not extra:
            continue
        texts = ([] if who == owner else [title + "\n" + body]) + [b for _, _, b in extra]
        signals = [name for name, rx in (("replay", REPLAY), ("objection", OBJECT))
                   if any(rx.search(t) for t in texts)]
        when = max([r.get("created_at") or ""] + [w for w, _, _ in extra])
        out.append((n, when, who, title, signals))
    out.sort(key=lambda row: row[0])
    return out


def die(msg):
    """Stop with a non-zero exit. Never report an empty queue we cannot see."""
    sys.stderr.write("triage.py: %s\n" % msg)
    sys.exit(2)


def behind_origin(remote="origin", branch="main", cwd=None, fetch=True):
    """How many commits HEAD is behind the remote branch, or None if unknown.

    Fetches first by default, because the question is about the remote as it is
    now rather than as it was at the last pull.
    """
    if fetch:
        p = subprocess.run(["git", "fetch", "-q", remote, branch],
                           capture_output=True, cwd=cwd)
        if p.returncode:
            # Say so rather than quietly measuring against the last fetch, which
            # would under-report exactly when the network is the problem.
            print("note: `git fetch %s %s` failed, so the comparison below is "
                  "against the last fetch, not against the remote as it is now"
                  % (remote, branch))
    ref = "%s/%s" % (remote, branch)
    if subprocess.run(["git", "rev-parse", "--verify", "--quiet", ref],
                      capture_output=True, cwd=cwd).returncode:
        return None
    counts = subprocess.run(["git", "rev-list", "--left-right", "--count",
                            "%s...HEAD" % ref], capture_output=True, text=True,
                            cwd=cwd).stdout.split()
    if len(counts) != 2:
        return None
    return int(counts[0])


def require_current_clone(allow_behind=False):
    """Refuse to triage against a clone that is behind origin/main.

    Every bucket here is computed by comparing a branch against the local tree:
    the merge base comes from `git merge-base HEAD <ref>`, and the page, README
    and marker comparisons all read blobs out of the local history. A clone that
    is behind poisons all of it at once, and not subtly.

    On 19 Dec the clone was 5 commits behind. Each of the 13 branches opened
    since had been cut from the real `main`, so `merge-base HEAD <ref>` returned
    the *stale* HEAD and every branch's diff was credited with those 5 commits'
    content: all 13 reported as one `cluster of 14` touching nine pages none of
    them had touched, each carrying a rule-6 `WRITES OUTSIDE CONTENT` flag. Four
    unrelated authors appearing to edit the same nine pages is what gave it away;
    `gh pr view --files` showed three files each. After a fast-forward the same
    command reported `MERGEABLE 11` and seven real cluster slots.

    It fails closed, which is why nothing was mismerged -- but a pass that trusts
    the buckets then does no work at all and reports a cluster storm that does not
    exist. Better to say so and stop.
    """
    n = behind_origin()
    if n is None:
        print("note: could not resolve origin/main, so the clone's currency is "
              "unchecked; buckets are only as fresh as the local history")
        return
    if n and not allow_behind:
        die("HEAD is %d commit%s behind origin/main, so every bucket would be "
            "computed against a stale tree (on 19 Dec this invented a cluster of "
            "14 across nine pages). Run `git pull --ff-only origin main` first, "
            "or pass --allow-behind if you really mean to triage an old tree."
            % (n, "" if n == 1 else "s"))
    if n:
        print("warning: HEAD is %d commit(s) behind origin/main and --allow-behind "
              "was given; buckets below may be fiction" % n)


def require_full_history(cwd=None):
    """Refuse to triage in a shallow clone, where a merge base can be wrong.

    `git merge-base` in a shallow clone does not always fail. It can return an
    older commit reachable through a merged side branch, and the diff from there
    credits the branch with everything that landed on `main` in between. In a
    `--depth 50` clone of `0a990b5`, #803 gets a merge base of 11 Dec (`fe73372`)
    instead of 14 Dec (`13dfdb3`): 85 changed files instead of 3, and phantom
    two-member clusters with unrelated branches. Fast-forwarding does not help.
    """
    p = subprocess.run(["git", "rev-parse", "--is-shallow-repository"],
                       capture_output=True, text=True, cwd=cwd)
    if p.returncode == 0 and (p.stdout or "").strip() == "true":
        die("this clone is shallow, so merge bases can be wrong and unrelated "
            "branches can be reported as clusters (#803 on 28 Dec). Run "
            "`git fetch --unshallow origin` first.")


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


SIDE_HDR = re.compile(r"^#+\s+Known\s+(upper|lower)\s+bounds", re.I)
ROW_KEY = re.compile(r"/constants/([0-9]+[a-z])\.html")


def _page_rows(text):
    """({side: {(Bound, Reference): count}}, {reference keys defined}).

    Read from the file rather than from a diff. Comparing the two versions'
    row multisets per side says exactly which half a branch moves, which a
    unified diff cannot, and it is immune to reordering and to context lines.
    """
    side = None
    rows = {"upper": {}, "lower": {}}
    keys = set()
    for line in bounds.with_outer_pipes(text).split("\n"):
        st = line.strip()
        m = SIDE_HDR.match(st)
        if m:
            side = m.group(1).lower()
            continue
        if st.startswith("#"):
            side = None                      # any other heading ends the table
        k = KEYDEF.match("+" + st)
        if k:
            keys.add(k.group(2) or k.group(3))
            continue
        if side and st.startswith("|"):
            cells = st.split("|")
            if len(cells) < 3:
                continue
            bound = cells[1].strip()
            if not bound or bound == "Bound" or set(bound) <= set("-: "):
                continue                     # header or separator row
            key = (bound, cells[2].strip())
            rows[side][key] = rows[side].get(key, 0) + 1
    return rows, keys


def _readme_halves(diff):
    """{(constant, side)} for each README row half whose text actually changes."""
    plus, minus = {}, {}
    for line in diff.split("\n"):
        if not line or line[0] not in "+-" or line[:3] in ("+++", "---"):
            continue
        body = line[1:]
        if not body.lstrip().startswith("|"):
            continue
        m = ROW_KEY.search(body)
        if not m:
            continue
        cells = body.split("|")
        if len(cells) < 6:
            continue
        (plus if line[0] == "+" else minus)[m.group(1)] = (
            cells[3].strip(), cells[4].strip())
    out = set()
    for cid in set(plus) | set(minus):
        a, b = minus.get(cid), plus.get(cid)
        if a is None or b is None:
            out |= {(cid, "lower"), (cid, "upper")}    # row added or removed whole
            continue
        if a[0] != b[0]:
            out.add((cid, "lower"))
        if a[1] != b[1]:
            out.add((cid, "upper"))
    return out


def _consolidation_rows(before, after):
    """Require the full new counts as in landed() (#764). Refuse deletions.

    A consolidation may carry a marker request (#1170 carries #1144). Only
    accept the same cell and reference with the trailing marker removed.
    Keep the unmarked row distinct in comparisons. The hold still applies.
    """
    old, new = map(collections.Counter, (before, after))
    gains = new - old
    cleared = collections.Counter()
    for (value, ref), count in (old - new).items():
        plain = re.sub(r"(?:\^\{\\?\*\}|\^?\\?\*)(?=\$?$)", "", value)
        if plain == value:
            return None
        cleared[plain, ref] += count
    if cleared - gains:
        return None
    return collections.Counter({row: new[row] for row in gains})


def contested_slots(base, ref, files, added=None):
    """The specific halves and keys this branch could collide with another on.

    Returns (bound_slots, key_slots):
        bound_slots  {(constant, "upper"|"lower")}
        key_slots    {(constant, KEY)}

    If supplied, fill added with required counts for new (Bound, Reference)
    rows per half while we have both versions of the page in memory.

    The cluster rule exists for one failure mode: two branches asserting
    different values for the same README cell, so whichever lands second
    reasserts its own and reverts the first. *Which half* therefore matters.
    On 93a, #576 added a lower bound and #580 an upper one; they were reported
    as a race and neither contested anything the other touched. Of the five
    clusters reported on 7 Dec, none was a genuine two-contributor race.

    A reference key is page-level, not half-level, because the collision it
    causes is E6 -- one key defined twice -- so keys are returned separately
    and collide only with the same key on the same page. That is the 1b case,
    where #594 and #598 both defined [Sam2026i].

    Both sets empty means the branch cannot collide with anything: prose,
    comments, credits, a replay recorded in a Comments cell. #523 was such a
    branch and sat in CLUSTER for three days waiting for a consolidation that
    would have had nothing to consolidate; #540 edited 31 rows across 20 pages
    that way and was reported as a cluster member on every one.
    """
    bound, keys = set(), set()
    if "README.md" in files:
        bound |= _readme_halves(sh(["git", "diff", base, ref, "--", "README.md"]))
    for f in files:
        if not (f.startswith("constants/") and f.endswith(".md")):
            continue
        cid = f[len("constants/"):-len(".md")]
        before, bkeys = _page_rows(sh(["git", "show", "%s:%s" % (base, f)]))
        after, akeys = _page_rows(sh(["git", "show", "%s:%s" % (ref, f)]))
        for side in ("upper", "lower"):
            if before[side] == after[side]:
                continue
            bound.add((cid, side))
            if added is not None:
                rows = _consolidation_rows(before[side], after[side])
                if rows:
                    added[cid, side] = rows
        keys |= set((cid, k) for k in akeys - bkeys)
    return bound, keys


def slot_label(slot):
    """'93a upper' for a bound half, '1b [Sam2026i]' for a reference key."""
    cid, what = slot
    return "%s %s" % (cid, what if what in ("upper", "lower") else "[%s]" % what)



def partition_races(slots_by_pr, login):
    """Split branches contesting the same slot into genuine races and stacks.

    Returns (races, contested_by, stack_of):
        races        {slot: [pr, ...]}      two or more branches, two or more authors
        contested_by {pr: {slot, ...}}      the slots each branch races on
        stack_of     {pr: ([prs], [slots])} same-author groups, which are not races

    A race needs two different authors. Two branches by one person are a
    stack: they merge in the order their author chose, so asking somebody to
    consolidate with themselves is noise they cannot opt out of. Where a
    stacked pair and a third party all contest one slot, every one of them is
    in the race -- the stack does not shield it.
    """
    by_slot = collections.defaultdict(list)
    for pr, slots in slots_by_pr.items():
        for s in slots:
            by_slot[s].append(pr)
    races, stacks = {}, collections.defaultdict(set)
    for s, members in by_slot.items():
        if len(members) < 2:
            continue
        if len(set(login.get(m, "") for m in members)) < 2:
            stacks[frozenset(members)].add(s)
            continue
        races[s] = sorted(members)
    contested_by = collections.defaultdict(set)
    for s, members in races.items():
        for m in members:
            contested_by[m].add(s)
    stack_of = {}
    for group, slots in stacks.items():
        for m in group:
            stack_of[m] = (sorted(group), sorted(slots))
    return races, contested_by, stack_of


def _credited_rows(rows, keys):
    """#1173 credits two independent proofs in one row at the same bound.

    Split only explicit independent credits with both keys defined. Keep
    each citation intact so an equal number alone never matches a proof.
    """
    citations = {'<a href="#%s">[%s]</a>' % (k, k): k for k in keys}
    citations.update({"[%s]" % k: k for k in keys})
    out = collections.Counter()
    for (value, ref), count in rows.items():
        parts = ref.split(", independently ")
        if len(parts) == 2 and len({citations[p] for p in parts if p in citations}) == 2:
            for part in parts:
                out[value, part] += count
        else:
            out[value, ref] += count
    return out


def consolidations(prs, races, separate):
    """Find branches to review before asking a cluster to consolidate.

    This is advice only. Open branches cannot establish that anything has
    landed on main. Compare exact row counts on the contested half, including
    the marker and Reference cell (the two 53a proofs have the same Bound).
    Each entry lists the candidate number and any missing branches. Only
    decisions set aside for the maintainer may be missing (#1129 vs #688).
    """
    by_number = {p["number"]: p for p in prs}
    found = {}
    for slot, members in sorted(races.items()):
        cid, side = slot
        if side not in ("upper", "lower"):
            continue
        keys = {n: {k for page, k in by_number[n]["_key_slots"] if page == cid}
                for n in members}
        rows = {n: _credited_rows(by_number[n]["_added"].get(slot, {}), keys[n])
                for n in members}
        matches = []
        for n in members:
            if not rows[n]:
                continue
            carried = {m for m in members if rows[m] and not (rows[m] - rows[n])
                       and keys[m] <= keys[n]}
            missing = set(members) - carried
            # Duplicating a row is not evidence of a consolidation.
            if missing - separate or not any(len(rows[m]) < len(rows[n]) for m in carried):
                continue
            matches.append({"number": n, "missing": sorted(missing)})
        if not matches:
            continue
        complete = [m for m in matches if not m["missing"]]
        chosen = complete or matches
        found[slot_label(slot)] = chosen

        # Avoid a second request on a nested key only when all its branches
        # added the same row citing that key. A key collision alone proves nothing.
        for match in chosen:
            n = match["number"]
            carried = set(members) - set(match["missing"])
            for key in sorted(keys[n] - {"lower", "upper"}):
                peers = races.get((cid, key))
                if not peers or not carried.issuperset(peers):
                    continue
                common = set.intersection(*(set(rows[m]) for m in peers))
                if any("[%s]" % key in ref for _, ref in common):
                    nested = found.setdefault(slot_label((cid, key)), [])
                    item = {"number": n, "missing": []}
                    if item not in nested:
                        nested.append(item)
    return found


def added_lines(base, ref):
    """Non-blank lines a branch adds to constants/ and progress.md, stripped."""
    diff = sh(["git", "diff", base, ref, "--", CONTENT_DIR, "progress.md"])
    return {l[1:].strip() for l in diff.splitlines()
            if l.startswith("+") and not l.startswith("+++") and l[1:].strip()}


def carried_verbatim(lines, member_lines):
    """The member's added lines that the consolidation does not carry verbatim."""
    return sorted(member_lines - lines)


def races_by_label(races):
    """{slot label: sorted members}, the form the CLUSTERS section prints."""
    return {slot_label(s_): sorted(v) for s_, v in races.items()}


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
    """Parsed numeric values in a README cell (as Decimals), skipping unparsed closed forms."""
    (_, cert_val, _), (_, star_val, _) = bounds.parse_readme_cell_halves(cell)
    return [v for v in (cert_val, star_val) if v is not None]


def _fmt_num(v):
    """Format a Decimal (or float) without float overflow or hiding high-precision diffs."""
    if isinstance(v, Decimal):
        if v == 0:
            return "0"
        nv = v.normalize()
        if -5 <= nv.adjusted() <= 12 and len(nv.as_tuple().digits) <= 22:
            fixed = format(nv, "f")
            return fixed.rstrip("0").rstrip(".") if "." in fixed else fixed
        return format(nv, ".16g")
    return "%g" % v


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


def _added_bounds(before_text, after_text):
    """The Bound cells present in after_text's bound tables and not before."""
    before, _ = _page_rows(before_text)
    after, _ = _page_rows(after_text)
    out = set()
    for side in ("upper", "lower"):
        for row, count in after[side].items():
            if count > before[side].get(row, 0):
                out.add(row[0])
    return out


def _bound_counts(rows_by_side):
    """{(side, Bound cell): count}, dropping Reference and Comments."""
    out = {}
    for side in ("upper", "lower"):
        for row, count in rows_by_side[side].items():
            key = (side, row[0])
            out[key] = out.get(key, 0) + count
    return out


def _added_bound_counts(before_text, after_text):
    """Required totals for (side, Bound cell) pairs whose count increased.

    Compare like with like in landed(): main's total must reach the branch's
    total. In #764 a single copy already on main satisfied a delta of one.
    """
    before = _bound_counts(_page_rows(before_text)[0])
    after = _bound_counts(_page_rows(after_text)[0])
    return {k: n for k, n in after.items() if n > before.get(k, 0)}


def added_rows(base, ref, path):
    """Counts main must reach for the rows this branch adds to path."""
    return _added_bound_counts(sh(["git", "show", "%s:%s" % (base, path)]),
                               sh(["git", "show", "%s:%s" % (ref, path)]))


def landed(root, pages, base, ref):
    """For each page: 'landed', 'pending', or 'no-keys'.

    A branch's content has landed only when its added *rows* are on the page,
    not merely its reference keys. Key presence alone is not enough, because
    two branches can define the same key for different results: #594 and #598
    both defined [Sam2026i] on 1b, one for a lower bound and one for an upper.
    Once #594 merged, #598 read as SUPERSEDED on "its keys are already on the
    page" -- and a pass is told to CLOSE a superseded branch, which would have
    discarded an upper bound that had never landed.

    Bound cells are compared exactly, per side, by count. Reference and
    Comments are ignored, so a consolidation may reword them and the row still
    counts as carried -- but an exact comparison is essential rather than a
    substring one. A substring test was used until 12 December and @willk30
    found in #678 that it breaks on the one case it matters most: a branch that
    only removes an asterisk turns "$9.3405$*" into "$9.3405$", which IS a
    substring of the still-asterisked cell on main, so the branch read as
    SUPERSEDED and a pass would have closed an asterisk-removal request with
    its request ungranted.

    When this test is wrong it errs towards 'pending', which leaves a branch
    open for a human; the opposite error closes somebody's work.
    """
    verdict = {}
    for path in pages:
        keys = keys_added(base, ref, path)
        rows = added_rows(base, ref, path)
        full = os.path.join(root, path)
        if not keys and not rows:
            verdict[path] = ("no-keys", [])
        elif not os.path.exists(full):
            verdict[path] = ("page-absent", sorted(keys))
        else:
            cur = open(full, encoding="utf-8").read()
            missing = sorted(k for k in keys if ("[%s]" % k) not in cur)
            have = _bound_counts(_page_rows(cur)[0])
            missing += sorted("%s row %s" % (side, bound[:40])
                              for (side, bound), need in rows.items()
                              if have.get((side, bound), 0) < need)
            verdict[path] = ("landed" if not missing else "pending", missing)
    return verdict


# ------------------------------------------------------------- claim checking

def _added_bound_entries(before_text, after_text):
    """(side, Decimal) for genuinely new bound rows added between before_text and after_text."""
    before_rows, _ = _page_rows(before_text)
    after_rows, _ = _page_rows(after_text)
    entries = []
    for side in ("upper", "lower"):
        removed_vals = set()
        for (old_bound, old_ref), old_count in before_rows[side].items():
            if old_count > after_rows[side].get((old_bound, old_ref), 0):
                ov = bounds.parse_bound_value(old_bound)
                if ov is not None:
                    removed_vals.add(ov)
        for (bound, ref_col), count in after_rows[side].items():
            if count <= before_rows[side].get((bound, ref_col), 0):
                continue
            val = bounds.parse_bound_value(bound)
            if val is None or val in removed_vals:
                continue
            entries.append((side, val))
    return entries


def added_bound_values(base, ref, pages):
    """The (side, Decimal) values in the Bound cell of every new bound row added.

    Parses scale factors (e.g. 10^{-9}, 2^{-20}, 2^{112}) via bounds so
    scientific and binary-scaled bounds keep their true magnitude, and ignores
    non-bound tables, comments-only edits, and pure marker removals.

    Returns an empty list when no new bound value is added.
    """
    out = []
    for page in pages:
        out.extend(_added_bound_entries(
            sh(["git", "show", "%s:%s" % (base, page)]),
            sh(["git", "show", "%s:%s" % (ref, page)]),
        ))
    return out



# Two categories the unattended pass may never act on by itself. Both were
# bucketed MERGEABLE on 16 Dec 2026 -- #945, which removes the asterisk from a
# claim that would settle Zolotarev's conjecture, and #941, which edits
# scripts/ -- because nothing here looked for either. Neither was merged, but
# only because a human read the queue; the bucket gave no warning. They are
# checked before every other verdict, so that neither a SUPERSEDED reading nor
# a quiet MERGEABLE can bury them.

CONTENT_FILES = ("README.md", "progress.md")
CONTENT_DIR = "constants/"


def writes_outside_content(files):
    """Paths a branch touches that are not a constant page, README or progress.

    Threat-model rule 6: the unattended pass may not merge anything under
    scripts/, and more generally may not change the machinery that decides
    whether its own content is correct. A branch that edits the gate and a
    page at once is still the gate.
    """
    return sorted(f for f in files
                  if not f.startswith(CONTENT_DIR) and f not in CONTENT_FILES)


def _short(val, keep=22):
    """A parsed bound value trimmed to something readable in a queue line."""
    s = str(val)
    if s.startswith("text:"):          # an unparsed cell, keyed by `_page_markers`
        s = s[len("text:"):]
    return s if len(s) <= keep else s[:keep] + "..."


def _page_markers(text):
    """{(side, parsed value): starred} for each bound row on a page.

    Keyed on the value `bounds` parses rather than on the cell text, because
    the marker is written four different ways here -- `0.3385*`, `$x$\\*`,
    `$x^\\*$` and `$x$*` -- and a text key has to get all four right to
    notice one going away. The value is what the row asserts; the marker is
    what we are watching.
    """
    groups = collections.defaultdict(list)
    rows, _ = bounds.bound_table_sections(text)
    for side in ("upper", "lower"):
        for _ln, cell, _comments in rows[side]:
            val = bounds.parse_bound_value(cell)
            if val is None and bounds.is_infinity_bound(cell):
                continue                  # "no finite bound is known" asserts nothing
            # A cell the parser cannot read -- an elided enclosure such as
            # 83a's `$0.30366300289873265859\!\ldots\!1759221$*`, or prose --
            # still has a side and a marker. Skipping it made the guard blind
            # to exactly the rows where a removal is hardest to see: #1321
            # cleared both of 83a's 221-digit markers and read MERGEABLE on
            # 20 Dec. Key such a row on its text with every marker taken out,
            # so the same row before and after lands in the same slot.
            key = str(val) if val is not None else "text:" + _marker_free(cell)
            groups[(side, key)].append(cell)
    out = {}
    for (side, key), cells in groups.items():
        texts = {_marker_free(c) for c in cells}
        if len(texts) == 1:
            out[(side, key)] = any(bounds.is_row_starred(c) for c in cells) and \
                all(bounds.is_row_starred(c) for c in cells)
            continue
        # Two different rows parse to one value: the parse keeps about 80
        # digits, and on 21c, 83a, 89c and 108a successive rows extend the
        # same digits. One slot for both let the asterisked row overwrite a
        # new unmarked one, and #1762 read MERGEABLE on 1 Jan. Give each row
        # of such a group its own slot, keyed on its marker-free text.
        for c in cells:
            out[(side, "text:" + _marker_free(c))] = bounds.is_row_starred(c)
    return out


def _marker_free(cell):
    """A bound cell with every asterisk form removed and whitespace collapsed.

    Removes `*`, `\\*`, `^*` and `^\\*` wherever they occur. Both sides of a
    comparison go through the same function, so an inline `\\theta^*` that is
    not a marker is stripped from both and cannot cause a false report.
    """
    return " ".join(re.sub(r"\^?\\?\*", "", cell).split())


def marker_removals(base, ref, pages):
    """Rows whose asterisk this branch takes off, and README halves likewise.

    Rule 3 is absolute: never remove an asterisk unattended. A removal is the
    one edit that changes what the repository *asserts* rather than what it
    records, so it is reported whatever the evidence behind it looks like.
    """
    out = []
    for page in pages:
        before = _page_markers(sh(["git", "show", "%s:%s" % (base, page)], check=False) or "")
        after = _page_markers(sh(["git", "show", "%s:%s" % (ref, page)], check=False) or "")
        cid = page[len(CONTENT_DIR):-len(".md")]
        for slot, was in sorted(before.items()):
            if was and after.get(slot) is False:
                side, val = slot
                out.append("clears the marker on the %s %s row %s"
                           % (cid, side, _short(val)))
        # Adding a row with no marker asserts exactly what clearing one
        # asserts -- that somebody has checked this -- so it is held on the
        # same ground. #939 did this on 16 Dec and read MERGEABLE.
        for slot, now in sorted(after.items()):
            if now is False and slot not in before:
                side, val = slot
                out.append("records an unmarked %s row %s on %s"
                           % (side, _short(val), cid))
    return out

def removed_bound_rows(base, ref, pages):
    """Bound rows a branch deletes instead of appending beside.

    The tables here are histories, which is why CONTRIBUTING says to append and
    never overwrite a superseded bound. #1273 broke that in the way that is
    easiest to miss: same author, same reference key, the author's own preprint
    reaching v2. It rewrote its `141/44` row into `16/5` and repointed the
    reference at a different Zenodo record -- and nothing in the gate could see
    it, because the result is a perfectly well-formed page. Its own progress
    entry said "previously 141/44*", referring to a row the same diff deleted;
    that contradiction was the only tell, and only a reader noticed it.

    A row that was merely reformatted is not reported. It counts as surviving
    when some row still on that side denotes the same numbers, so fixing the
    `\\*` escaping or adding a second citation to the Reference cell stays quiet
    while a changed value does not.

    A Bound cell holding prose where a value belongs is the one exception, and
    it is handled by `filled_bound_rows` below rather than here: writing the
    digits into it under the same reference adds a readable value and takes
    nothing away. See `_fill_in_target`.
    """
    out = []
    for page in pages:
        out += _removed_rows(
            sh(["git", "show", "%s:%s" % (base, page)], check=False) or "",
            sh(["git", "show", "%s:%s" % (ref, page)], check=False) or "",
            page[len(CONTENT_DIR):-len(".md")])
    return out


def filled_bound_rows(base, ref, pages):
    """Prose Bound cells a branch writes an actual value into.

    Reported, not held. The row keeps its reference and its claim and gains a
    readable number, which is what `bounds.py` and so the whole gate need in
    order to compare it with anything. Worth printing because the cell did
    change and the digits are checked out of band, not here.
    """
    out = []
    for page in pages:
        out += _filled_rows(
            sh(["git", "show", "%s:%s" % (base, page)], check=False) or "",
            sh(["git", "show", "%s:%s" % (ref, page)], check=False) or "",
            page[len(CONTENT_DIR):-len(".md")])
    return out


def _removed_rows(before_text, after_text, cid):
    """The text half of removed_bound_rows(), so it can be tested without git."""
    out = []
    before, _ = _page_rows(before_text)
    after, _ = _page_rows(after_text)
    for side in ("upper", "lower"):
        gone = {k: n - after[side].get(k, 0) for k, n in before[side].items()
                if n - after[side].get(k, 0) > 0}
        if not gone:
            continue
        survivors = [bounds.cell_values(b) for b, _k in after[side]]
        for bound, key in sorted(gone):
            vals = bounds.cell_values(bound)
            if vals and any(vals == s for s in survivors):
                continue
            if _fill_in_target(bound, key, side, after) is not None:
                continue
            out.append("removes the %s %s row %s cited to %s"
                       % (cid, side, _short(bound, 34), _ref_keys(key)))
    return out


def _fill_in_target(bound, ref, side, after):
    """The row that writes a value into a prose Bound cell, or None.

    A Bound cell that states no readable bound -- "100-digit certified
    enclosure (see comments)" -- is prose standing in for a value. Replacing
    it with the digits under the same reference removes nothing from the
    history: the same claim, from the same source, becomes machine-readable
    and so comparable, which is the whole point of the column. #1290, #1291
    and #1292 are each exactly this.

    The test is on the cell the branch *deletes*. #1273 deleted a cell that
    did state a value ($\\frac{141}{44}$, which parses) and replaced it with a
    different one, so it is still reported. Prose in, digits out, same key, is
    the only shape that passes here.

    This does not check that the digits are the right ones, or that they agree
    with the row's own source -- nothing in this file can. It says the edit is
    a fill-in rather than a deletion; W13 still sees the value afterwards, and
    whether the digits are correct is read out of band.
    """
    if bounds.parse_bound_value(bound) is not None:
        return None                       # it stated a value: a real overwrite
    want = _ref_keys(ref)
    if want == "(no reference)":
        return None                       # nothing anchors it to a successor
    for b, r in after[side]:
        if _ref_keys(r) == want and bounds.parse_bound_value(b) is not None:
            return b
    return None


def _filled_rows(before_text, after_text, cid):
    """Prose Bound cells this branch writes a value into. The text half."""
    out = []
    before, _ = _page_rows(before_text)
    after, _ = _page_rows(after_text)
    for side in ("upper", "lower"):
        gone = {k: n - after[side].get(k, 0) for k, n in before[side].items()
                if n - after[side].get(k, 0) > 0}
        for bound, key in sorted(gone):
            filled = _fill_in_target(bound, key, side, after)
            if filled is None:
                continue
            out.append("writes a value into the %s %s prose cell %s "
                       "cited to %s, now %s"
                       % (cid, side, _short(bound, 30), _ref_keys(key),
                          _short(filled, 30)))
    return out


def _ref_keys(cell):
    """The [Key] names in a Reference cell, without the anchor markup around them."""
    keys = re.findall(r"\[([^\]]+)\]", re.sub(r"<[^>]*>", "", cell or ""))
    return ", ".join("[%s]" % k for k in keys) if keys else "(no reference)"


def claim_check(title, cells, pages, vals):
    """Compare added bound values against the page's exact current README cell.

    Returns a list of human-readable notes. Deliberately conservative: only
    speaks when the exact constant page exists in the README table and both the
    claim and the cell parse cleanly. Never falls back to a sibling page.
    """
    notes = []
    if not vals or len(pages) != 1:
        return notes
    page = pages[0][len("constants/"):-len(".md")]
    cell = cells.get(page)
    if cell is None:
        return notes
    lo, up = plain(cell[0]), plain(cell[1])
    t = title.lower()
    title_side = ("lower" if "lower" in t else "upper" if "upper" in t else None)
    for item in vals:
        if isinstance(item, tuple) and len(item) == 2:
            side, raw_v = item
        else:
            side, raw_v = title_side, item
        v = raw_v if isinstance(raw_v, Decimal) else Decimal(str(raw_v))
        if side == "upper" and up and v >= max(up):
            notes.append("claimed upper %s is not below the cell's %s" % (_fmt_num(v), _fmt_num(max(up))))
        if side == "lower" and lo and v <= min(lo):
            notes.append("claimed lower %s is not above the cell's %s" % (_fmt_num(v), _fmt_num(min(lo))))
        if side == "lower" and up and v > max(up):
            notes.append("CROSSES: claimed lower %s exceeds the upper cell %s" % (_fmt_num(v), _fmt_num(max(up))))
        if side == "upper" and lo and v < min(lo):
            notes.append("CROSSES: claimed upper %s is below the lower cell %s" % (_fmt_num(v), _fmt_num(min(lo))))
    return notes


def _progress_entries(readme_text):
    """Counter of bullet lines under '## Recent progress'.

    The list moved from README.md to progress.md on 14 Dec 2026. This reads
    whichever text it is given, so a branch cut before the move still parses.
    """
    counts = collections.Counter()
    in_progress = False
    for line in readme_text.split("\n"):
        st = line.strip()
        if st.startswith("## "):
            if st.startswith("## Recent progress"):
                in_progress = True
                continue
            if in_progress:
                break
        elif in_progress and st.startswith("- "):
            counts[st] += 1
    return counts


def _missing_progress_note(before_texts, after_texts, readme_diff):
    """Flag branches that change a README bound cell without adding a Recent progress entry.

    Since 14 Dec 2026 the entry may be in progress.md or, on a branch cut
    before the move, still in README.md. Both are counted, so neither a new
    branch nor a stale one is told to add an entry it has already added.
    """
    if isinstance(before_texts, str) or isinstance(after_texts, str):
        # A bare string is iterable, so zip() would pair it character by
        # character and silently count nothing. Refuse rather than mislead.
        raise TypeError("pass one text per file, not a single string")
    if not _readme_halves(readme_diff):
        return None
    added = 0
    for before, after in zip(before_texts, after_texts):
        before_c = _progress_entries(before)
        after_c = _progress_entries(after)
        added += sum(max(0, after_c[line] - before_c[line]) for line in after_c)
    if added == 0:
        return "README bound cell changed without adding a Recent progress entry"
    return None


def stale_report(prs):
    """Preview each fetched branch before the pass deletes its local ref."""
    if not prs:
        return "No open pull requests to check.\n"
    checker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_stale.py")
    lines = []
    findings, incomplete = [], []
    for p in prs:
        cmd = [sys.executable, checker, "HEAD", "refs/heads/" + p["_ref"]]
        try:
            result = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    encoding="utf-8", errors="replace")
            rc, output = result.returncode, result.stdout
        except OSError as exc:
            rc, output = 2, str(exc)
        if rc == 0:
            continue
        label = f"#{p['number']}"
        (findings if rc == 1 else incomplete).append(label)
        lines.extend([f"{label} (exit {rc})", output.rstrip(), ""])
    # The issue includes only the tail of the report. Keep coverage visible.
    if findings:
        lines.append("Review " + ", ".join(findings))
    if incomplete:
        lines.append("Incomplete for " + ", ".join(incomplete))
    lines.append(f"Checked {len(prs) - len(incomplete)} of {len(prs)} open pull requests. "
                 f"{len(findings)} with findings, {len(incomplete)} incomplete.")
    return "\n".join(lines) + "\n"


# ------------------------------------------------------------------- the pass

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", metavar="FILE")
    ap.add_argument("--stale-report", metavar="FILE",
                    help="write advisory stale-edit previews before removing the PR refs")
    ap.add_argument("--repo", default=REPO)
    ap.add_argument("--no-comments", action="store_true",
                    help="skip the comment scan (faster, loses replay signals)")
    ap.add_argument("--root", default=os.path.join(os.path.dirname(
        os.path.abspath(__file__)), ".."))
    ap.add_argument("--merged-days", type=int, default=7,
                    help="report comments on PRs merged in this many days (0 to skip)")
    ap.add_argument("--allow-behind", action="store_true",
                    help="triage even if HEAD is behind origin/main (buckets will be stale)")
    a = ap.parse_args(argv)
    root = a.root

    require_full_history()
    require_current_clone(a.allow_behind)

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
    # A parked PR or a marker change like #1144 needs a separate decision.
    # A comment flag alone must never exclude a competitor from the test.
    separate = held.copy()

    # one bulk pass over recent comments, cheaper than per-PR calls
    replays, objections = collections.defaultdict(set), collections.defaultdict(set)
    asked = {}
    open_numbers = {p["number"] for p in prs}
    closed_comments = []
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
                fold_comment(n, (c.get("user") or {}).get("login", ""),
                             c.get("body") or "", (c.get("created_at") or "")[:10],
                             replays, objections, asked)
                if n not in open_numbers:
                    closed_comments.append((n, (c.get("user") or {}).get("login", ""),
                                            c.get("body") or "", c.get("created_at") or ""))

    by_page = collections.defaultdict(list)
    for p in prs:
        n, ref = p["number"], "triage/pr%d" % p["number"]
        # A failed fetch can leave an older local ref with a valid merge base.
        fetch = ["git", "fetch", "-q", "origin", "pull/%d/head:%s" % (n, ref), "-f"]
        if subprocess.run(fetch).returncode:
            die("could not fetch #%d" % n)
        p["_ref"] = ref
        p["_base"] = sh(["git", "merge-base", "HEAD", ref]).strip()
        if not p["_base"]:
            die("no merge base for #%d; the branch fetch is failing" % n)
        p["_files"] = sh(["git", "diff", "--name-only", p["_base"], ref]).split()
        p["_lines"] = added_lines(p["_base"], ref)
        p["_pages"] = sorted(f for f in p["_files"] if f.startswith("constants/"))
        p["mergeable"] = "CONFLICTING" if conflicts_with_head(ref) else "MERGEABLE"
        p["_added"] = {}
        p["_bound_slots"], p["_key_slots"] = contested_slots(
            p["_base"], ref, p["_files"], p["_added"])
        p["_slots"] = p["_bound_slots"] | p["_key_slots"]
        p["_contests"] = bool(p["_slots"])
        for g in p["_pages"]:
            by_page[g].append(n)

    if a.stale_report:
        with open(a.stale_report, "w", encoding="utf-8") as report:
            report.write(stale_report(prs))

    races, contested_by, stack_of = partition_races(
        dict((p["number"], p["_slots"]) for p in prs),
        dict((p["number"], (p.get("author") or {}).get("login", "")) for p in prs))

    out = []
    for p in prs:
        n, ref, base = p["number"], p["_ref"], p["_base"]
        verdict = landed(root, p["_pages"], base, ref)

        author = (p.get("author") or {}).get("login", "")
        others = sorted(replays.get(n, set()) - {author})
        flags = sorted(objections.get(n, set()) - {author})
        marker_notes = marker_removals(base, ref, p["_pages"])
        values = added_bound_values(base, ref, p["_pages"])
        if marker_notes and not values and not p["_key_slots"]:
            separate.add(n)
        outside = writes_outside_content(p["_files"])
        removed = removed_bound_rows(base, ref, p["_pages"])
        filled = filled_bound_rows(base, ref, p["_pages"])
        notes = claim_check(p["title"], cells, p["_pages"], values)
        notes = notes + ["MARKER: " + x + " -- rule 3, the maintainer decides"
                         for x in marker_notes]
        notes = notes + ["REMOVES A BOUND ROW: " + x
                         + " -- the tables are histories, so append beside it"
                         for x in removed]
        notes = notes + ["FILLS IN A BOUND CELL: " + x
                         + " -- not a deletion; check the digits out of band"
                         for x in filled]
        if outside:
            notes = notes + ["WRITES OUTSIDE CONTENT: " + ", ".join(outside)
                             + " -- rule 6, the pass may not merge this"]
        if "README.md" in p["_files"]:
            prog_note = _missing_progress_note(
                [sh(["git", "show", "%s:%s" % (base, f)], check=False)
                 for f in ("README.md", "progress.md")],
                [sh(["git", "show", "%s:%s" % (ref, f)], check=False)
                 for f in ("README.md", "progress.md")],
                sh(["git", "diff", base, ref, "--", "README.md"]),
            )
            if prog_note:
                notes = notes + [prog_note]
        if contested_by.get(n):
            cluster = max(len(races[s]) for s in contested_by[n])
        else:
            cluster = 1
            if n in stack_of:
                group, slots = stack_of[n]
                notes = notes + [
                    "stack, not a race: %s by the same author (%s) on %s; "
                    "merge in the author's declared order, do not ask for a "
                    "consolidation" % (
                        " ".join("#%d" % x for x in group), author,
                        ", ".join(slot_label(s) for s in slots))]
            others_here = sorted(set(sum((by_page[g] for g in p["_pages"]), []))
                                  - {n})
            if others_here and not p["_contests"]:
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
        elif marker_notes or outside:
            # Rules 3 and 6 are categorical, so these outrank even
            # SUPERSEDED: #531 showed what happens when a branch's keys
            # land while the marker removal it asked for is read as
            # already handled.
            kind = "HOLD"
        elif p["_pages"] and verdict and all(
                v[0] in ("landed", "no-keys") for v in verdict.values()) and \
                any(v[0] == "landed" for v in verdict.values()):
            kind = "SUPERSEDED"
        elif p["isDraft"] or flags or removed or any("CROSSES" in x for x in notes):
            # A deleted bound row outranks the cluster bucket: a consolidation
            # does not make overwriting someone's row the right thing to do.
            kind = "HOLD"
        elif cluster > 1:
            # a cluster member's conflict is expected and beside the point: the
            # consolidation supersedes it, so do not report it as a separate hold
            kind = "CLUSTER"
        elif p["mergeable"] == "CONFLICTING":
            kind = "HOLD"
        else:
            kind = "MERGEABLE"

        # Historical tables can be chronological. Only advise on reversals
        # introduced by this branch, after deciding its bucket.
        for page in p["_pages"]:
            before = sh(["git", "show", "%s:%s" % (base, page)])
            after = sh(["git", "show", "%s:%s" % (ref, page)])
            for code, where, message in bound_order(after, page, before):
                notes.append(f"{code} {where}: {message}")
        # The same for progress.md: an entry the branch adds out of date order.
        if "progress.md" in p["_files"]:
            before = sh(["git", "show", "%s:progress.md" % base]) or ""
            after = sh(["git", "show", "%s:progress.md" % ref]) or ""
            if before != after:
                for code, where, message in progress_order(after.split("\n"), "progress.md",
                                                           before.split("\n")):
                    notes.append(f"{code} {where}: {message}")

        out.append({
            "number": n, "title": p["title"], "author": author,
            "created": p["createdAt"][:10], "updated": p["updatedAt"][:10],
            "pages": [g[len("constants/"):-len(".md")] for g in p["_pages"]],
            "cluster": cluster, "draft": p["isDraft"],
            "mergeable": p["mergeable"], "kind": kind,
            "landed": {k[len("constants/"):-len(".md")]: v[0] for k, v in verdict.items()},
            "replay_mentioned_by": others, "flagged_by": flags, "claim_notes": notes,
            "removed_rows": removed,
            "filled_rows": filled,
        })
        sh(["git", "update-ref", "-d", "refs/heads/" + ref])

    order = {"SUPERSEDED": 0, "MERGEABLE": 1, "CLUSTER": 2, "HOLD": 3, "HELD": 4}
    out.sort(key=lambda r: (order[r["kind"]], r["number"]))

    late = {}
    if a.merged_days and closed_comments:
        merged = gh_api("repos/%s/pulls?state=closed&sort=updated&direction=desc&per_page=100" % a.repo)
        cutoff = (datetime.datetime.now(datetime.timezone.utc)
                  - datetime.timedelta(days=a.merged_days)).strftime("%Y-%m-%dT%H:%M:%SZ")
        merged_at = {r["number"]: r["merged_at"] for r in merged
                     if r.get("merged_at") and r["merged_at"] >= cutoff}
        late = post_merge_comments(closed_comments, merged_at)

    issues = []
    if not a.no_comments:
        raw_issues = gh_paged("repos/%s/issues?state=open" % a.repo)
        issues = open_issues(raw_issues, closed_comments)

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

    if late:
        print("=" * 78)
        print("COMMENTS AFTER MERGE  (%d PRs, merged in the last %d days)" % (len(late), a.merged_days))
        print("=" * 78)
        print("  Read each thread: a replay, dispute or erratum may need a page note.")
        for n in sorted(late):
            for when, who, first, signals in sorted(late[n]):
                print("  #%-4d %s %-16s %s%s" % (n, when[:10], who[:16], first[:70],
                                               "  [%s]" % ",".join(signals) if signals else ""))

    if issues:
        print("=" * 78)
        print("OPEN ISSUES  (%d)" % len(issues))
        print("=" * 78)
        print("  Read each issue: a replay, dispute or question may sit outside PR threads.")
        for n, when, who, title, signals in issues:
            print("  #%-4d %s %-16s %s%s" % (n, when[:10], who[:16], title[:70],
                                           "  [%s]" % ",".join(signals) if signals else ""))

    clusters = {slot_label(s_): sorted(v) for s_, v in races.items()}
    candidates = consolidations(prs, races, separate)
    # A row match says a consolidation exists; a line match says it carries
    # every member's rows, references, credit and notes verbatim. Four
    # consolidations in five days (13a/#1607, 113/#1691, 22g/#1715, and
    # 104a/106a/109b on 1 Jan) sat in CLUSTER because only the first was known.
    by_number = {p["number"]: p for p in prs}
    ready = {}
    for g, matches in candidates.items():
        for match in matches:
            n = match["number"]
            if match["missing"] or n in ready:
                continue
            members = [m for m in races_by_label(races).get(g, []) if m != n]
            gaps = {m: carried_verbatim(by_number[n].get("_lines", set()),
                                        by_number[m].get("_lines", set())) for m in members}
            ready[n] = {"carries": sorted(members),
                        "not_verbatim": {str(m): v[:3] for m, v in gaps.items() if v}}
    if ready:
        print()
        print("=" * 78)
        print("CONSOLIDATIONS CARRYING THEIR CLUSTER  (%d)" % len(ready))
        print("=" * 78)
        print("  Lines compared over constants/ and progress.md. Verbatim means every added")
        print("  line of each member is in the consolidation; still read README and holds.")
        for n in sorted(ready):
            r = ready[n]
            verdict = "verbatim" if not r["not_verbatim"] else "NOT verbatim for " + \
                " ".join("#" + m for m in r["not_verbatim"])
            print("  #%-4d carries %s: %s" % (n, " ".join("#%d" % m for m in r["carries"]), verdict))
            for m, v in r["not_verbatim"].items():
                for line in v:
                    print("        #%s line not carried: %s" % (m, line[:100]))
    if clusters:
        kinds = {r["number"]: r["kind"] for r in out}
        print()
        print("=" * 78)
        print("CLUSTERS  (%d)" % len(clusters))
        print("=" * 78)
        if candidates:
            print("  Possible consolidations match rows only. Check credit, README and holds.")
        for g in sorted(clusters, key=lambda k: (-len(clusters[k]), k)):
            mem = clusters[g]
            print("  %-16s (%d): %s" % (g, len(mem),
                                        " ".join("#%d" % x for x in mem)))
            have = sorted((asked[x][0], x) for x in mem if x in asked)
            missing = [x for x in mem if x not in asked]
            if have:
                print("           consolidation requested: %s" % ", ".join(
                    "#%d on %s" % (x, d) for d, x in have))
            if g in candidates:
                for match in candidates[g]:
                    n = match["number"]
                    status = "" if kinds[n] == "CLUSTER" else " (%s)" % kinds[n]
                    rest = " ".join("#%d" % x for x in match["missing"])
                    print("           possible consolidation: #%d%s%s" % (
                        n, status, "   not covered: " + rest if rest else ""))
                continue
            if missing and have:
                print("           NOT yet asked: %s  <- ask only these"
                      % " ".join("#%d" % x for x in missing))
            elif not have:
                print("           no consolidation request yet  <- ask once")

    if a.json:
        json.dump({"prs": out, "clusters": clusters, "consolidations": candidates,
                   "consolidations_ready": {str(k): v for k, v in ready.items()},
                   "comments_after_merge": {str(k): v for k, v in late.items()},
                   "open_issues": issues,
                   "consolidation_requested": {str(k): v for k, v in asked.items()}}, open(a.json, "w", encoding="utf-8"),
                  indent=1)
        print("\nwrote %s" % a.json)
    return 0


if __name__ == "__main__":
    sys.exit(main())
