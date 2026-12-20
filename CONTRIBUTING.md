# Contributing Guidelines

## What constants are appropriate to record here?

There are of course an infinite number of optimization problems one could pose in mathematics.  To avoid proliferation, one should preferably focus on constants that

- have a significant existing mathematical literature, including incremental improvements on bounds;
- are still actively being researched;
- are at least somewhat amenable to computational approaches for either upper or lower bounds; and
- do not depend on additional parameters (such as dimension, or number of objects in a configuration), or have such parameters set to "canonical" or particularly well studied choices for which significant literature exists.

However, exceptions could be made for constants of particular mathematical interest for reasons other than those listed above.  There is no restriction on the field of mathematics from which the constant arises.

If a constant has a large number of variants, I would prefer that a single page be created for a "quintessential" representative of this family of constants (which will most likely be the one with the most existing literature), with brief mention of the variants in the "Additional comments and links" section.  In some cases, if there are two equally important members of the family, it may be appropriate to create two separate entries.

If a constant has been worked out exactly, this site may not be the most appropriate place to record it, unless the accomplishment of this exact value was a recent achievement preceded by a succession of previous upper and lower bounds.  One can consider instead contributing such a constant to the [OEIS](https://oeis.org/) (using the decimal expansion of the constant as the sequence) or to Wikipedia's [list of mathematical constants](https://en.wikipedia.org/wiki/List_of_mathematical_constants).

## How to Contribute

### Adding a New Constant

1. **Fork the repository** and create a new branch for your contribution.
2. **Create a new file** in the `constants/` directory as `Nx.md`, where `N` and `x` are selected as follows:
    - If the constant does not belong to any existing family of constants already recorded in the repository, set `N` to be the smallest positive integer not yet used for any constant in the repository, and `x` to be `a`.  For instance, if the largest existing constant is $C_{19d}$, set `N=20` and use the file `20a.md`; the constant can be referred to as $C_{20}$.
    - If the constant is part of an existing family associated to the number `N`, set `N` to be this number, and `x` to be the first unclaimed letter.  For instance, if the constant is in the `N=3` family, and the existing constants in that family are $C_{3a}$ and $C_{3b}$, set `x=c` and use the file `3c.md`; the constant should be referred to as $C_{3c}$.
    - In the event of a collision due to near-simultaneous updates, I will ask for `Nx` to be updated and the file to be renamed.
3. **Use the template**: Copy the structure from [template.md](template.md).
4. **Fill in sections**:
   - Provide a clear definition of the constant (call it $C_{Nx}$, or $C_N$ if $x=a$, but you can also note other common names for it in the literature).
   - Include the current best known bounds with citations.
   - Incomplete submissions are welcome; just provide as much information as you have.
5. **Submit a pull request**
6. If approved, I will assign it a number and link to it from the main README.  A new constant gets a "Recent progress" entry in [progress.md](progress.md) too, the same as an improved bound; this step went unwritten here until December 2026, so earlier new-constant pull requests often arrived without one.

### Updating Existing Bounds

1. **Fork the repository** and create a new branch.
2. **Edit the relevant constant file**:
   - Update the bounds section with new values, with at least one citation or reference.
3. **Also update the corresponding cell of the table in [README.md](README.md)**, and add a line to the "Recent progress" section of [progress.md](progress.md), **at the top of the list**.  (That list lived in README.md until 14 December 2026, when it had reached 588 entries and 93% of the file; a pull request that still edits the README's copy will conflict, and the entry belongs in progress.md.)  A pull request that improves a bound on a constant page but leaves the README showing the old value is the most common defect in submissions here.
4. **Submit a pull request**

## Recording bounds

- **"Recent progress" runs newest first in [progress.md](progress.md), and new entries go at the top.**  The section is ordered by the date of the contribution itself, so put yours at the top of the list and **give its date in the entry** — "by A. Author, 8 Oct 2026" — because that date is what the order is keyed on.  Where an entry states several dates, the first is taken as the contribution's own and the later ones as replays, registrations or corrections, which is how these entries already read; so write the contribution's date first.  If you are recording an *older* result rather than a new one, place the entry by its date instead of at the top: Couronné's 2022 bound and Li–Yang's 2023 one sit at the bottom of the list, where they belong, although both were added in November 2026.  An entry that states no date at all is dated by the pull request that added it, or by the commit for a direct maintainer edit, which is a worse record than simply saying when the work was done.
- **The bound tables are histories, not just leaderboards.**  Rows are listed in chronological order and superseded rows are kept, including bounds that are inferior to ones already recorded.  Where rows carry no date or share one (classical results, or several bounds from one paper), list the weaker bound first, so that the strongest sits at the bottom of the table as date order normally leaves it.  When several pull requests improve the same constant they will all append to the same table; they are merged in chronological order of the claims, with every row retained and the README cell updated once, to the best value.
- **Record the certified value in the Bound column, and the limit in the Comments column.**  Many constructions produce both a value that a third party can recompute directly — an exact count at a given depth, say — and a larger limiting value obtained by extrapolation or by an asymptotic analysis of the same family.  Both are usually valid bounds, but the recorded value should be the one that can be checked by direct computation; state the limit, and the argument for it, in the comments.  If you submit such a construction, please give both numbers explicitly, and say which is which.
- Give enough data in the Comments column for a reader to reproduce the number without downloading anything: the set, the parameters, the intermediate cardinalities.  Several entries in this repository have been checked, and one found not to reproduce, purely from what was recorded in that column.
- **README cells are held to ten significant figures, rounded away from the true value.**  The index is read at a glance and the constant's page is the record, so a bound given to forty or a hundred digits is shortened in the README only.  The rounding goes *away* from the true value -- an upper bound rounds up, a lower bound rounds down -- so the shortened cell is still true, merely weaker; a decimal written `\approx d` beside a closed form instead rounds to nearest, because the closed form is what is being asserted.  Put the full precision on the page and let `python scripts/abbrev_readme.py --fix` set the cell, rather than rounding by hand: rounding an upper bound *down* publishes a bound nobody proved, and it is an easy slip, since the README's bound columns run lower first, then upper.  If shortening makes an asterisked value equal the certified one, the parenthetical is dropped, the same as for any equal value.

- **The asterisk marks bounds whose verification is currently minimal.**  A bound carries a `*` in the README table, and in its row on the constant page, when a reader cannot realistically check it and nothing else has.  In practice this means a result that is both too large to verify independently by hand *and* available only as a self-archived artifact — a personal repository, a gist, a Zenodo deposit, a preprint server that performs no refereeing or verification of its own.  Either condition alone is usually not enough: a short argument anyone can follow does not need the marker, and neither does a long computation whose proof has been mechanically checked, for instance by a Lean formalization registered with a service that verifies the proof against the stated theorem.  An arXiv preprint from established authors is not asterisked merely for being a preprint.  The marker is about the verification available today, not a judgement on the result.  A result derived *for* this repository carries the marker too, whatever its length: a row that follows from the papers you cite by a step that appears in none of them has been checked by nobody yet, which is the question the marker answers.
- **Removing an asterisk takes a second party.**  Adding the marker is a reviewer's call, but taking it off is a claim that someone other than the submitter has checked the work, so it needs evidence from someone other than whoever is asking.  Any one of these is enough: the paper is refereed and published; the argument is registered with a service that mechanically checks the proof against the stated theorem, such as [Palomar](https://palomar-registry.org); a maintainer signs off; or someone independent confirms the replay in the pull request or issue thread.  A replay carried out by the person requesting the removal is not by itself sufficient, however carefully it is documented — not because such replays are worthless, but because a marker that one party can clear across the whole repository stops distinguishing anything.  Post the replay, and let a second party confirm it.  Taken together the bar is two independent confirmations, of which at most one may be yours, *or* one reputable source — the refereed literature, a registry that checks the proof mechanically against the statement, a formalization — which clears the marker on its own, and goes on clearing it through mechanical restatement: a published theorem rewritten in the page's normalization, or substituted into a published corollary, is recorded unasterisked, because what is relied on is the source and what is left to check is arithmetic.  A confirmation is taken to be a person's.  **Settled 19 Dec 2026: a replay prepared with AI assistance is a candidate for one of the two confirmations, provided a named person directed it and reviewed the result**, and says so as the disclosure policy already asks.  A check that its author describes as automated, run without a person reading the result, is not one; if that is what yours is, say so in the thread.  Being a candidate is not the same as clearing the marker: the replayer still has to be someone other than the submitter, and the marker still comes off by a maintainer's decision.  **Settled 19 Dec 2026: holding another bound on the same page, on either side, does not disqualify a replayer**; say so in the thread so that it is on the record, but it is not a conflict that removes the replay from the count.  **For Palomar the bar is now explicit, settled 19 Dec 2026: a registration whose LLM reviewer returns no substantive comments clears the marker.**  In practice that is `status: registered` with `trust: high`, and a `review` block carrying `warnings: []` — the reviewer's report is recorded only by SHA-256 and is not retrievable, so the empty warnings list and the review outcome are the whole of the machine-readable evidence.  An entry that does carry reviewer warnings is read before acting: **confirmed 19 Dec 2026, non-substantive comments do not block** -- a request about labelling, naming, citation or presentation leaves the registration clearing the marker, while a comment that the reviewer could not follow some step of the proof does not.  What a registration cannot do for you is confirm that the formalized statement is the one this repository means; expect that to be read against the page's own definition before a marker comes off, and write the correspondence into the Comments column where it is not obvious.
- **If your submission is registered, say so in the reference.**  Put the registration identifier and link in the constant page's reference entry — for Palomar, `[PALOMAR-YYYY-MM-DD-NNNNNN vN](https://palomar-registry.org/entry?id=...&version=N)` — rather than only in the pull request description or a later commit message.  The page is what a reviewer reads, and a registration mentioned only in the discussion is easy to miss; one has been.
- **This repository does not host the code or data supporting a claim.**  Verification scripts, certificates, formalizations, datasets and the like must live somewhere else — your own repository, Zenodo, arXiv ancillary files — and be linked from the constant page.  Pull requests here should consist of Markdown changes only.  This keeps the repository small, keeps it a record of bounds rather than an archive of artifacts, and leaves each contributor in control of, and responsible for, their own material.  Prefer a link that carries its own permanence: an archived DOI is better than a bare repository, and a hash or pinned commit recorded in the Comments column is better still.
- **Nor does it host proofs.**  If a row follows from the results you cite by an argument that is in none of them, that argument belongs in your pull request rather than on the page.  Say on the page which results are combined and what the step is, give the bound, and link the pull request from the Comments column, where the thread stays readable and is the natural place for a derivation to be read and argued with.  A constant page is a record of what is known and where it is shown, and a page that also carries derivations grows without limit.  Such a row is also asterisked until the argument has been confirmed or published; see the two bullets above.

## When a constant already has an open pull request

Most constants here now attract several submissions at once, and the usual way a
pull request goes wrong is not the mathematics: it is a branch cut weeks ago that
quietly puts a README cell back to a weaker value.  Every rule below exists
because that has happened.

- **Look before you branch, and say what you found.**  `gh pr list --state open --limit 300 --json number,title,files` shows which open pull requests touch the page you are about to edit; the Files tab of each one does the same by hand.  Name them in your description, even if only to say that none overlap.  A reviewer cannot otherwise tell whether you knew.
- **Prefer one consolidated pull request to a race.**  If two or more branches already target the same cell, the most useful thing you can submit is a single branch, cut from current `main`, carrying *all* of the rows in date order with each contributor's own reference key, wording, asterisk and credit.  You do not need to hold the best bound to do this.  Anyone in the cluster may, and it is worth far more than another competing row.
- **If you stack on another pull request, say so and expect its base to move.**  State which pull request you build on and that yours should merge after it.  Pin the commit you built against, and remember that the other branch may be rebased afterwards: a diff against its *current* head can then appear to delete work you never touched.  One stacked branch here looked, on that comparison, as though it reverted the checker and forty pages, while its actual three-way merge against `main` touched three files.
- **Set the README cell from current `main`, never from your branch's base.**  This is the single most common defect.  The page and the README are edited together, so a branch that was correct when cut will, once merged, reassert *its* value for the shared cell and silently undo whatever landed meanwhile.  Rebase, then read the cell off `main` and re-apply your change to it.  It is not enough for your own number to be right.
- **Append rows; do not replace, reorder or re-mark anyone else's.**  The tables are histories, so nothing should disappear, and a row that held the record for a fortnight still belongs where it falls chronologically rather than at the top.  In particular, do not carry an old asterisk back: markers get removed on evidence, and a stale branch that re-marks a row undoes a decision someone else established.  Two branches merged recently would have re-asterisked rows whose markers had been cleared by independent replay weeks earlier.
- **A branch cut before 14 December 2026 will conflict on the whole progress list.**  The "Recent progress" section moved out of README.md into [progress.md](progress.md) that day.  If your branch adds its entry to the README's old section, git pairs your one new line against all 588 lines that moved, and you get a single conflict block of nearly 600 lines for a one-line addition — the first such branch produced exactly that.  The fix is quick: rebase on current `main`, put your entry at the top of progress.md, and leave the README to the table cell alone.  Nothing is lost either way, and the triage script accepts an entry in either file, so a branch that has not rebased is not told it forgot one.
- **Check the cells you did not mean to touch.**  A stale branch usually carries several README rows, not just yours.  One otherwise-correct submission would also have reverted a neighbouring constant's upper bound to a superseded value and dropped another's asterisked half, purely because those rows sat beside the one it meant to change.
- **Run `python scripts/check_pages.py` before you push.**  `W6` and `W7` exist exactly to catch a cell left weaker than the page it summarises.  Note that they are *warnings*: only an `E` sets a non-zero exit code, so a reverted cell will not fail a scripted check, and it is treated as blocking by a reviewer rather than by the tool.  Read the output, do not just test the exit status.  They also read plain decimals only, so a cell written as a closed form — `$0.7445 \cdot 2^{-14}$` or `$1/\binom{252}{6}$` — is invisible to them and has to be checked by eye.  If your change touches `scripts/`, run `python scripts/test_all.py` as well; it finds every test in `scripts/test_*.py`, needs nothing installed, and must end `0 failed`.
- **Do not reuse a reference key that another open pull request already uses.**  Two branches each adding `[K2026]` to the same page will merge into a page with the key defined twice, which `E6` rejects.  Pick a key that is unambiguous once both have landed.
- **New constants: do not assume the next free number is yours.**  Two branches recently proposed entirely different constants as `91a`.  If a number may be contested, add the page and leave the README row out, saying in the description that you have left the numbering to a maintainer; that is easy to finish on merge, where a renumbering you have already hard-coded is not.
- **If you would rather your rows were not folded into someone else's consolidation, say so on your pull request.**  That is a legitimate position and it is more useful stated than left to be guessed.

## The constant numbering system

Each constant will be assigned a number $N$, indicating the family of constants it belongs to, and a letter $x$ to indicate its assigned label within that family, with $x$ defaulting to "a"; the constant will then be labeled $C_{Nx}$, and stored in the file `Nx.md`.  If a family has only one constant in it, one can abbreviate $C_{Na}$ as $C_N$, but we will keep the filename as `Na.md` rather than `N.md` so that the filename remains stable in the event that new constants in this family are added to the repository.  This is so that external references to these files remain static.


## Rendering

Pages are served by GitHub Pages, which converts this Markdown to HTML with kramdown; the resulting page then loads MathJax 3, configured in `_layouts/default.html`.  Nearly every rendering defect reported here follows from one fact about that pipeline:

- **`$$…$$` is handled by kramdown.**  It recognises the delimiters and passes everything between them through to MathJax verbatim.
- **`$…$` is not.**  kramdown has no notion of single-dollar math, so that text is ordinary Markdown; it is only MathJax, running in the browser afterwards, that turns it into mathematics.

Inline math is therefore parsed as Markdown *first*, and anything Markdown finds meaningful inside it — underscores, asterisks, braces, pipes — is consumed before MathJax ever sees it.  **The escaping rule is thus the opposite in the two contexts:**

| | inline `$…$` | display `$$…$$` |
| --- | --- | --- |
| subscript | `C\_{86}` | `C_{86}` |
| superscript star | `W^\*` | `W^*` |
| set braces | `\\{ x \\}` | `\{ x \}` |
| absolute value | `\lvert x \rvert` | `\lvert x \rvert` or `\|x\|` |

In inline math the backslash is eaten by kramdown and MathJax receives the bare character, which is what you want.  **Do not escape inside `$$…$$`**: there the backslash survives, so `\_` reaches MathJax as a literal underscore instead of a subscript, and `\\{` as a line break followed by a brace.

Two symbols account for most of the breakage:

- **Underscores.**  Two unescaped `_` on one line of inline math pair into an `<em>` span and the math breaks.  A lone `_` with no partner usually survives, which is why plenty of pages get away with `$B_u$` — but escape it anyway.  It always works, and the next edit may supply the partner.
- **Asterisks.**  Exactly the same failure, and easier to miss, because `$C^*$`, `$d^*(G)$` and this repository's own `*` marker for unverified bounds all look harmless.  A lone `$*$` will even pair with the next `*emphasis*` later in the line.

Avoid a bare `|` in inline math as well: inside a table it ends the cell.  Write `\lvert` and `\rvert`.

**Close the dollar you open.**  A bound cell with an odd number of `$` renders as literal text, and the checker will still read a number out of it and compare that number against the README — so the row looks broken on the page while the index quietly treats it as a real bound.  The same goes for a progress entry that loses its `$C\_{…}` prefix: a bare `\ge` outside math renders as the five characters `\ge`.  `scripts/check_pages.py` reports both as `W14`, over every bound cell and every progress entry.  Either delimiter pair works — `$…$` or `\(…\)` — but not one of each.

### Look at the rendered page

Source that reads correctly can still render wrong, so check the output rather than only the diff.  Once a page is live:

```
curl -s https://teorth.github.io/optimizationproblems/constants/86a.html | grep '<em>'
```

An `<em>` or `<strong>` sitting between two `$` on the same line is math that kramdown has eaten.  Before that, the cheap local checks are table arity — constant pages have three columns, so four `|` per row, while the README has four columns and five — and a look at each `$$` block for stray `\_` or `\\{`.

### The README table is rendered twice, and so is the progress list

The README is rendered by kramdown with MathJax on the site, and separately by GitHub's own Markdown renderer on the repository front page.  The same is true of [progress.md](progress.md), which `_config.yml` gives the same layout as a constant page so that the site build loads MathJax for it; its entries are almost entirely inline math, so the escaping rules below apply there in full.  GitHub's inline-math extension will not open a `$` span when a word character immediately precedes the dollar sign, so `degree-$d$` renders as literal `degree-$d$` there while rendering correctly on the site.  Leave a space before the opening `$`, or reword — `Boolean functions of degree $d$` — rather than leaving a hyphen adjacent to it.

## AI use policy

Use of AI to help prepare submissions is permitted, so long as this is noted in the submission text, and that all references and other information provided by the AI are reviewed and verified by the human contributor.  Minor uses of AI, such as spellcheck or autocomplete, do not need to be disclosed.