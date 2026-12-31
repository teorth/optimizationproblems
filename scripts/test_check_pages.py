#!/usr/bin/env python3
"""The sign of a bound is part of the number the README checker compares."""
import contextlib
import io
import os
import sys
import tempfile

from decimal import Decimal, localcontext

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bounds  # noqa: E402  (the parsing layer: what a cell says)
import check_pages  # noqa: E402  (the gate: whether it is wrong)


def _tbl(rows, side="upper"):
    body = "\n".join(f"| {r} |" for r in rows)
    return f"# Ex\n\n## Known {side} bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n{body}\n"


def test_bound_order_directions_and_ties():
    page = _tbl(["$0.8366$* | [A] |", "$0.83645$* | [B] |"], "lower")
    page += _tbl(["$1/3$ | [C] |", r"$\frac{1}{3}$* | [D] |", "0.35 | [E] |"])
    upper, lower = check_pages.bound_order(page, "page.md")
    assert lower[:2] == ("W13", "page.md:8") and "lower" in lower[2] and "line 7" in lower[2]
    assert upper[:2] == ("W13", "page.md:17") and "upper" in upper[2] and "line 16" in upper[2]


def test_bound_order_skips_unusable_rows_and_resets_at_table_boundaries():
    page = _tbl(["2 | A |", "9 | B | withdrawn", "8 | C | conditional on RH",
                 r"$\pi$ | D |", "1 | E |"])
    page += _tbl(["4 | F |", "3 | G |"])
    assert not check_pages.bound_order(page, "page.md")
    # The unknown middle value cannot fix a reversal between known endpoints.
    assert len(check_pages.bound_order(page.replace("1 | E", "3 | E"), "page.md")) == 1


def test_bound_order_preserves_small_differences_and_allows_printed_rounding():
    a = "3.258840740007218172580904627979"
    b = "3.258840740007218172580904627978"
    page = _tbl([a + " | A |", b + " | B |"], "lower")
    assert len(check_pages.bound_order(page, "page.md")) == 1
    rounded = _tbl([r"$0.333\ldots$ | A |", "$1/3$ | B |"])
    assert not check_pages.bound_order(rounded, "page.md")


def test_bound_order_reports_only_new_reversals_by_count():
    before = _tbl(["2 | A |", "3 | B |", "2 | C |"])
    after = "\n" + before.replace("A", "X")
    assert not check_pages.bound_order(after, "page.md", before)
    # A second copy of the same inversion is new even when the old one moved.
    after += "| 3 | D | |\n"
    assert [w[1] for w in check_pages.bound_order(after, "page.md", before)] == ["page.md:11"]


def test_bound_order_handles_tables_without_outer_pipes():
    page = "## Known upper bounds\nBound | Reference | Comments\n--- | --- | ---\n"
    page += "$32.7432$ | [A] | text\n$32.7437$ | [B] | text\n"
    assert check_pages.bound_order(page, "22c.md")[0][:2] == ("W13", "22c.md:5")


def test_bound_rows_without_outer_pipes_are_read():
    piped = ("## Known upper bounds\n\nHere $|x|$ and $|y|$ are prose.\n\n"
             "| Bound | Reference | Comments |\n| --- | --- | --- |\n"
             "| $32.76$ | [A] | text |\n| $32.5$* | [B] | text |\n")
    bare = "\n".join(line.strip("| ") for line in piped.split("\n"))
    assert bounds.bound_table_sections(bare) == bounds.bound_table_sections(piped)
    cells = ["name", "31.32", "32.76"]
    assert [w[0] for w in check_pages.missing_from_readme("22c", cells, bare, "README.md:1")] == ["W6"]


def test_opposite_signs_do_not_match():
    assert bounds.number_matches("-1.25", ["1.25"]) is False
    assert bounds.number_matches("1.25", ["-1.25"]) is False
    assert bounds.number_matches("-1.25", ["-1.250"]) is True


def test_readme_sign_error_is_reported():
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, "constants"))
        with open(os.path.join(root, "README.md"), "w", encoding="utf-8") as fh:
            fh.write(
                "| Number | Description | Best lower bound | Best upper bound |\n"
                "| [1a](constants/1a.html) | example | -1.25 | 2.0 |\n"
            )
        with open(os.path.join(root, "constants", "1a.md"), "w", encoding="utf-8") as fh:
            fh.write("# example\n\n1.25\n\n## References\n\n- [A] somewhere\n")
        # Capture by calling main's problem list indirectly: run and read nothing
        # if we import the comparison the way main does.
        page_nums = bounds.NUM.findall(open(os.path.join(root, "constants", "1a.md"), encoding="utf-8").read())
        readme_nums = bounds.NUM.findall("-1.25")
        assert readme_nums == ["-1.25"]
        assert page_nums == ["1.25"]
        assert bounds.number_matches(readme_nums[0], page_nums) is False


def test_parse_bound_value_and_star():
    assert bounds.parse_bound_value("$1/2$") == Decimal("0.5")
    assert bounds.parse_bound_value(r"$> \frac12$") == Decimal("0.5")
    assert bounds.parse_bound_value(r"$\tfrac12$") == Decimal("0.5")
    assert bounds.parse_bound_value(r"$-5.895 \cdot 10 ^ {-9}$") == Decimal("-5.895E-9")
    assert bounds.parse_bound_value(r"$0.6869 * 2^{-20}$") == Decimal("0.6869") * (Decimal(2) ** -20)
    assert bounds.parse_bound_value(r"$9.10 \times 10^{20}$") == Decimal("9.10") * (Decimal(10) ** 20)
    with localcontext() as ctx:
        ctx.prec = 80
        expected_1_12 = Decimal(1) / Decimal(12)
    assert abs(bounds.parse_bound_value(r"$\frac{1}{12} \approx 0.083$") - expected_1_12) < Decimal("1e-70")
    assert bounds.parse_bound_value(r"$<616000$ (hence $\le 615999$)") == Decimal("615999")
    assert bounds.parse_bound_value(r"$\pi/2-\delta$ with $\delta\approx 0.00013$") is None
    assert bounds.parse_bound_value(r"$<\infty$") is None
    assert bounds.is_infinity_bound(r"$<\infty$") is True
    assert bounds.is_infinity_bound(r"$\sum_{k=1}^{\infty}2^{-k-1}k\log_2 k - \log_2\log_2 e \approx 0.76$") is False

    # High-precision decimal preserves >28 significant digits under 80-digit context.
    hi = "3.258840740007218172580904627979"
    assert str(bounds.parse_bound_value(f"$>{hi}$\\*")) == hi

    # RHS ULP ignores LHS exponents; exact values, fractions, and (exact ...) get 0 ULP.
    assert bounds.parse_bound_with_tol(r"$4 e^{-0.14/e} = 3.7992027396\dots$") == (
        Decimal("3.7992027396"), Decimal("1e-10")
    )
    assert bounds.parse_bound_with_tol(r"$\frac{1}{12} \approx 0.083$")[1] == Decimal(0)
    assert bounds.parse_bound_with_tol(
        r"$0.7580758$ (exact $473797394875551/625000000000000$)"
    ) == (Decimal("0.7580758318008816"), Decimal(0))
    assert bounds.parse_bound_with_tol(
        r"$0.7580758319355759$* (exact $7580758319355759/10^{16}$)"
    ) == (Decimal("0.7580758319355759"), Decimal(0))
    assert bounds.parse_bound_with_tol("0.317779...") == (Decimal("0.317779"), Decimal("1e-6"))
    assert bounds.parse_bound_with_tol("$3.791993699438612 < 3.792$*") == (
        Decimal("3.791993699438612"), Decimal("1e-15")
    )
    cert_84a, star_84a = bounds.parse_readme_cell_halves(
        r"$\frac{4}{3}-\varepsilon$ ($\frac{4}{3}-\frac{2^{-2^{664}}}{514560000000}$* explicit)"
    )
    assert cert_84a[0] == r"$\frac{4}{3}-\varepsilon$"
    assert star_84a[0] == r"$\frac{4}{3}-\frac{2^{-2^{664}}}{514560000000}$* explicit"

    # Starred check distinguishes inline mathematical stars from unverified markers.
    assert bounds.is_row_starred(r"$2\theta^\* = 0.6289663519\ldots$") is False
    assert bounds.is_row_starred(r"$3.65$* (unpublished)") is True
    assert bounds.is_row_starred(r"$2.15622552815421296^\*$") is True


def test_is_excluded_row():
    for comment in (
        "**Conditional on the Generalised Riemann Hypothesis.**",
        "GRH-conditional Odlyzko-Serre lower bound.",
        "Assumes GRH.",
        "Assuming the Generalised Riemann Hypothesis.",
        "Under an extra hypothesis, see comments.",
        "Withdrawn in arXiv v2.",
        "Unconditional, and the value carried in the README table. This bound was withdrawn.",
    ):
        assert bounds.is_excluded_row(comment) is True, comment
    for comment in (
        "The bound is not withdrawn and may be recoverable from v2.",
        "Unconditional. The bound is not withdrawn.",
        "Unconditional: lowest zero. Optimal assuming RH.",
        "All 72 lemmas re-proved from conditional-copy proofs.",
        "Zero external hypotheses, disproves the conjecture.",
        # 1a's $1.43*$ row: the withdrawal is of the bound this one replaces.
        "Submitted as v4 (superseding withdrawn 1.40 submission) and marked `*`.",
        "A v3 superseding the withdrawn v2 bound.",
    ):
        assert bounds.is_excluded_row(comment) is False, comment


def test_w8_certified_cell_unbacked():
    # Catches 17a-style unbacked certified cell when the supporting row carries an asterisk.
    page_17a = _tbl([
        r"$4 e^{-0.14/e} = 3.7992027396\dots$ | [GNNW2024] | Certified.",
        r"$3.6960839126\ldots$* | [Gri26] | The bound is not withdrawn.",
    ])
    hits = check_pages.certified_cell_unbacked("17", ["Ex", "", "3.7919936995 (3.6960839126*)"], page_17a, "README.md:49")
    assert len(hits) == 1 and hits[0][0] == "W8"

    # Explicit infinity rows act as noncompetitive endpoints in W8 (17b pattern).
    page_17b = _tbl([r"$<\infty$ | [A] | Finite bound.", "$1$ | [B] | Known upper bound."])
    assert check_pages.certified_cell_unbacked("17b", ["Ex", "", "$1$"], page_17b, "README.md:50") == []
    assert len(check_pages.certified_cell_unbacked("17b", ["Ex", "", "0.9"], page_17b, "README.md:50")) == 1

    # Catches certified cell when table has zero finite unasterisked rows (closed-form 74a), while infinity stays exempt.
    page_74a = _tbl([r"$\frac{1}{\sqrt{10}}$* | [A] | Unverified."])
    assert len(check_pages.certified_cell_unbacked("74", ["Ex", "", r"$\frac{1}{\sqrt{10}}$"], page_74a, "README.md:122")) == 1
    assert check_pages.certified_cell_unbacked("23a", ["Ex", "", r"$\infty$"], page_74a, "README.md:62") == []

    # Symbolic LHS matching accepts backed closed-form approx cells (49 pattern) and catches starred ones.
    page_49 = _tbl([r"$\frac{3}{2^{2/3}} \approx 1.8898815748$ | [NS2017] | Certified."])
    assert check_pages.certified_cell_unbacked("49", ["Ex", "", r"$\frac{3}{2^{2/3}} \approx 1.88988$"], page_49, "README.md:94") == []
    assert len(check_pages.certified_cell_unbacked(
        "49", ["Ex", "", r"$\frac{3}{2^{2/3}} \approx 1.88988$"], page_49.replace("1.8898815748$", "1.8898815748$*"), "README.md:94"
    )) == 1

    # Exact fraction row passes safe rounding and catches wrong-direction rounding (89b, 4b).
    page_frac = _tbl(["$15058298592194934908767847/9131939205947984819238469632 = 0.001648970526$ | [P] | Cleared."])
    assert check_pages.certified_cell_unbacked("89b", ["Ex", "", "0.001648970526"], page_frac, "README.md:141") == []
    assert len(check_pages.certified_cell_unbacked("89b", ["Ex", "", "0.001648970524"], page_frac, "README.md:141")) == 1

    page_4b = _tbl([
        r"$0.7580758$ (exact $473797394875551/625000000000000$) | [A] | Certified.",
        r"$0.7580758319355759$* (exact $7580758319355759/10^{16}$) | [B] | Unverified.",
    ], side="lower")
    assert check_pages.certified_cell_unbacked("4b", ["Ex", "0.7580758", ""], page_4b, "README.md:20") == []
    assert len(check_pages.certified_cell_unbacked("4b", ["Ex", "0.7580758319355759", ""], page_4b, "README.md:20")) == 1

    # Multiplication * inside a parenthetical must not demote outer * (7b), and ASCII "..." RHS participates (82a).
    page_7b = _tbl([
        r"$9.10 \times 10^{20}$ | [A] | Certified.",
        r"$701934971139715373915$* ($< 7.02 * 10^{20}$) | [B] | Unverified.",
    ])
    rows_7b, _ = bounds.scan_page_bounds(page_7b)
    assert rows_7b["upper"][1][0] == Decimal("701934971139715373915") and rows_7b["upper"][1][2] is True
    assert len(check_pages.certified_cell_unbacked("7b", ["Ex", "", "701934971139715373915"], page_7b, "README.md:34")) == 1

    page_82a = _tbl([r"$\frac{1}{2}\log \big(\frac{1+\sqrt{5}}{2}\big)=0.2406059...$ | [A] | Certified.", "$0.24874$ | [B] | Certified."], side="lower")
    assert len(check_pages.certified_cell_unbacked("82a", ["Ex", "0.2498304", ""], page_82a, "README.md:130")) == 1

    # "Bound on ..." table headers (23b, 23c) are checked while auxiliary tables ('S') stay skipped.
    page_23b = (
        "# Ex\n\n## Known upper bounds\n\n| Bound on $\\alpha$ | Reference | Comments |\n| --- | --- | --- |\n| $1/2$ | [Pat2026] | Bound. |\n\n"
        "## Known lower bounds\n\n| Bound on $C_{23c}$ | Reference | Comments |\n| --- | --- | --- |\n| $0$ | Trivial | |\n\n"
        "| S | Matrix | Comments |\n| --- | --- | --- |\n| 999 | [Aux] | Auxiliary table row. |\n"
    )
    rows_23b, _ = bounds.scan_page_bounds(page_23b)
    assert len(rows_23b["lower"]) == 1
    assert check_pages.certified_cell_unbacked("23b", ["Ex", "0", "$1/2$"], page_23b, "README.md:62") == []
    assert len(check_pages.certified_cell_unbacked("23b", ["Ex", "0", "1/4"], page_23b, "README.md:62")) == 1

    # Page-only directional rounding tolerance catches wrong-direction rounding (10b, 5b) and handles ellipses (17).
    page_10b = _tbl(["$1.35584631827168$ | [Can] | Certified."], side="lower")
    assert check_pages.certified_cell_unbacked("10b", ["Ex", "1.35", ""], page_10b, "README.md:38") == []
    assert len(check_pages.certified_cell_unbacked("10b", ["Ex", "1.36", ""], page_10b, "README.md:38")) == 1

    page_5b = _tbl([r"$\frac{4}{7} \approx 0.5714$ | [T] | Exact."])
    assert check_pages.certified_cell_unbacked("5b", ["Ex", "", "0.5715"], page_5b, "README.md:31") == []
    assert len(check_pages.certified_cell_unbacked("5b", ["Ex", "", "0.5714"], page_5b, "README.md:31")) == 1
    assert len(check_pages.certified_cell_unbacked("17", ["Ex", "", "3.7992027395"], page_17a, "README.md:49")) == 1


def test_w6_hybrid_and_closed_form():
    # Hybrid page row "1.19102809 (1.19519192*)" keeps both halves with distinct markers (3a pattern).
    page_3a = _tbl(["$1.19102809$ ($1.19519192$*) | [K2026b] | Lean-formalized."], side="lower")
    assert check_pages.missing_from_readme("3a", ["Ex", "1.19102809 (1.19519192*)", ""], page_3a, "README.md:10") == []
    assert len(check_pages.missing_from_readme("3a", ["Ex", "1.19102809", ""], page_3a, "README.md:10")) == 1

    # Unparsed closed-form starred README half suppresses only the matching closed-form row (11a pattern).
    page_11a = _tbl([r"$\sqrt{\pi/2} \approx 1.25331$* | [Tom2026] | Self-archived preprint."])
    cell_11a = r"$\pi/2 - 0.00013 \approx 1.5707$ ($\sqrt{\pi/2}$*)"
    assert check_pages.missing_from_readme("11a", ["Ex", "", cell_11a], page_11a, "README.md:40") == []
    assert len(check_pages.missing_from_readme(
        "11a", ["Ex", "", cell_11a], page_11a + "| $1.20000$* | [New2026] | Self-archived. |\n", "README.md:40"
    )) == 1
    assert len(check_pages.missing_from_readme(
        "11a", ["Ex", "", cell_11a], page_11a + r"| $\sqrt{\pi/2} - 0.05 \approx 1.20331$* | [New] | |" + "\n", "README.md:40"
    )) == 1

    # ASCII "..." in README cell still participates in W6 and W7 (33a pattern).
    page_33a = _tbl(["$0.327779$ | [A] | Certified."], side="lower")
    assert len(check_pages.missing_from_readme("33", ["Ex", "0.317779...", ""], page_33a, "README.md:57")) == 1
    assert len(check_pages.certified_half_stale("33", ["Ex", "0.317779...", ""], page_33a, "README.md:57")) == 1

    # Left-to-right parsing preserves 1e-15 ULP (17a), and qualified starred halves keep their numeric value (7b).
    page_17a_ltr = _tbl(["$3.791993699438612 < 3.792$* | [A] | Self-archived."])
    assert len(check_pages.missing_from_readme("17", ["Ex", "", "3.7992027396 (3.7919990*)"], page_17a_ltr, "README.md:49")) == 1

    cert_7b, star_7b = bounds.parse_readme_cell_halves(r"$9.10 \times 10^{20}$ ($7.02 \times 10^{20}$* explicit)")
    assert cert_7b[1] == Decimal("9.10E+20") and star_7b[1] == Decimal("7.02E+20")
    page_7b_qual = _tbl([
        r"$9.10 \times 10^{20}$ | [A] | Certified.",
        r"$701934971139715373915$* ($< 7.02 \times 10^{20}$) | [B] | Unverified.",
    ])
    assert check_pages.missing_from_readme("7b", ["Ex", "", r"$9.10 \times 10^{20}$ ($7.02 \times 10^{20}$* explicit)"], page_7b_qual, "README.md:34") == []


def test_w7_certified_half_stale():
    # W7 catches a closed-form lower bound weaker than plain unstarred 2.156224, and integer vs 1/2.
    page_16 = _tbl(["$2.156224$ | [Pat2026] | Rigorous."], side="lower")
    w7_16 = check_pages.certified_half_stale("16", ["Ex", r"$\frac{\beta + \pi}{\pi} \approx 1.82283$ (2.156*)", ""], page_16, "README.md:48")
    assert len(w7_16) == 1 and w7_16[0][0] == "W7"

    page_64 = _tbl(["$0$ | | Trivial.", "$1/2$ | Hardy (1916) |"], side="lower")
    w7_64 = check_pages.certified_half_stale("64", ["Ex", "0", ""], page_64, "README.md:112")
    assert len(w7_64) == 1 and w7_64[0][0] == "W7"


def test_w10_label_letters():
    ids = ["21a", "21b", "21c", "86a"]
    # a bare label on a number that has siblings
    bad = ["| [21](https://x/constants/21a.html) | de Bruijn | 0 | 0.2 |"]
    got = check_pages.label_letters(bad, ids)
    assert len(got) == 1 and got[0][0] == "W10", got
    assert "write [21a]" in got[0][2], got
    # the same row labelled correctly
    ok = ["| [21a](https://x/constants/21a.html) | de Bruijn | 0 | 0.2 |"]
    assert check_pages.label_letters(ok, ids) == [], check_pages.label_letters(ok, ids)
    # a lettered label on a number with only one variant
    bad2 = ["| [86a](https://x/constants/86a.html) | Schur | 1 | 2 |"]
    got2 = check_pages.label_letters(bad2, ids)
    assert len(got2) == 1 and "write [86]" in got2[0][2], got2
    # the singleton labelled bare
    ok2 = ["| [86](https://x/constants/86a.html) | Schur | 1 | 2 |"]
    assert check_pages.label_letters(ok2, ids) == []
    # Recent progress entries are checked too
    prog = ["- [21](https://x/constants/21a.html) **asterisk removed**, 5 Dec 2026: ..."]
    assert len(check_pages.label_letters(prog, ids)) == 1


def test_w10_counts_pages_not_readme_labels():
    # A bare "17" gains a sibling: the old row is wrong, and the new one is right.
    with tempfile.TemporaryDirectory() as root:
        os.makedirs(os.path.join(root, "constants"))
        for name in ("README.md", "progress.md", "constants/17a.md", "constants/17b.md"):
            with open(os.path.join(root, name), "w", encoding="utf-8") as fh:
                if name == "README.md":
                    fh.write("| [17](https://teorth.github.io/optimizationproblems/constants/17a.html) | a | 0 | 1 |\n"
                             "| [17b](https://teorth.github.io/optimizationproblems/constants/17b.html) | b | 0 | 1 |\n")
                elif name != "progress.md":
                    fh.write("## References\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            check_pages.main(root)
    w10 = [line for line in out.getvalue().splitlines() if line.startswith("W10")]
    assert len(w10) == 1 and "README.md:1:" in w10[0] and "write [17a]" in w10[0], w10


def test_w11_reference_after_contribution_notes():
    def run_damage(text):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(text)
            path = tf.name
        try:
            return check_pages.page_damage(path, "constants/ex.md")
        finally:
            os.unlink(path)

    # #627: reference appended under ## Contribution notes
    bad = """\
# C_90

## References

- [M2026] M. Author. *Paper.*

## Contribution notes

Added with AI assistance.
- [DLLY2026] Dai et al. *Covering systems.* arXiv:2611.15110.
"""
    got = [item for item in run_damage(bad) if item[0] == "W11"]
    assert len(got) == 1 and "[DLLY2026]" in got[0][2], got

    # Anchor-style reference outside ## References also caught
    bad_anchor = bad.replace(
        "- [DLLY2026] Dai",
        '- <a id="DLLY2026"></a>**[DLLY2026]** Dai')
    got_anchor = [item for item in run_damage(bad_anchor) if item[0] == "W11"]
    assert len(got_anchor) == 1 and "[DLLY2026]" in got_anchor[0][2], got_anchor

    # Contribution-note label with colon, markdown link, or key already defined in References are ignored
    ok = """\
# C_1b

## References

- <a id="M2026"></a>**[M2026]** M. Author. *Paper.*

## Contribution notes

- [Son2026]: Human-guided research with full provenance.
- [Details](https://example.com) on the run.
- [M2026] row reviewed by human.
"""
    assert [item for item in run_damage(ok) if item[0] == "W11"] == []


def test_repeated_progress_reads_progress_md_and_names_it():
    """E8 followed the list out of README.md on 14 Dec 2026."""
    lines = [
        "## Recent progress",
        "",
        "- [1a](x) **improved**, 1 Dec 2026: a.",
        "- [1b](y) **improved**, 2 Dec 2026: b.",
        "- [1a](x) **improved**, 1 Dec 2026: a.",
    ]
    found = check_pages.repeated_progress(lines, "progress.md")
    assert [f[0] for f in found] == ["E8"], found
    assert found[0][1] == "progress.md:5", found
    assert "progress.md:3" in found[0][2], found
    # and the README is still read, so a stray entry left behind is caught
    assert check_pages.repeated_progress(lines, "README.md")[0][1] == "README.md:5"


def test_repeated_progress_is_silent_without_the_section():
    assert check_pages.repeated_progress(["# Title", "", "- not a progress entry"]) == []


def test_abbreviated_readme_cell_matches_its_page_row():
    """README cells are held to ten significant figures (abbrev_readme.py).

    I2 used to intersect cell and row values exactly, so every abbreviated
    cell reported "compare by eye" forever -- a note that can never clear,
    which teaches maintainers to ignore notes. The window is one ulp wide and
    one-sided, so it accepts a correct abbreviation and nothing else.
    """
    assert check_pages._abbreviates(2.156225529, 2.156225528, "upper")
    assert check_pages._abbreviates(1.779666475, 1.7796664745, "upper")
    assert check_pages._abbreviates(0.3028252795, 0.3028252794949, "upper")
    # Equal values still match.
    assert check_pages._abbreviates(1.5, 1.5, "lower")
    # Rounded the wrong way: this claims a bound nobody proved.
    assert not check_pages._abbreviates(0.230607362, 0.230607361, "lower")
    # Genuinely left behind by a newer row: must still report.
    assert not check_pages._abbreviates(0.2567004688, 0.2463322372, "upper")
    assert not check_pages._abbreviates(6.838, 6.8386, "upper")


def test_w12_reference_column_before_definitions():
    # 22c has no outer pipes. 75a uses double brackets around local links.
    rows = _tbl(["1 | [[A2026](#A2026)], [Missing] | [Other2026] in prose",
                 "2 | [B], [C], [D] |",
                 "3 | [Source](https://example.org) | notes"])
    rows += "$4$ | [Absent] | plain\n"
    refs = ('## References\n- <a id="A2026"></a>**[A2026]** a\n'
            '* [B]. b\n- **[C]**, c\n- [D] d\n')
    out = check_pages.undefined_references({"1a": (rows + refs).splitlines()}, [])
    assert [(code, at) for code, at, _ in out] == [("W12", "constants/1a.md:7"),
                                                   ("W12", "constants/1a.md:10")]
    assert "[Missing]" in out[0][2] and "[Absent]" in out[1][2]


def test_w12_progress_uses_link_target_and_page_local_keys():
    pages = {"31a": ["## References", "- [TirC31a2026] title"],
             "3c": ["## References", "- [Tir2026-31a] elsewhere"]}
    link = "- [31](https://teorth.github.io/optimizationproblems/constants/31a.html)"
    progress = ["## Recent progress", link + " [Tir2026-31a] twice [Tir2026-31a]",
                "- [31a](constants/31a.html) [TirC31a2026]"]
    out = check_pages.undefined_references(pages, progress)
    assert len(out) == 1 and out[0][:2] == ("W12", "progress.md:2")
    assert "[Tir2026-31a]" in out[0][2] and "constants/31a.md" in out[0][2]


def test_w12_skips_ambiguous_or_non_citation_text():
    pages = {"1a": [], "1b": []}
    progress = [r"- [1a](constants/1a.html) $[n]$ $$[x]$$ `[key]` \[word] ![fig](a.png) [repo](u)",
                "- [1a](constants/1a.html) and [1b](constants/1b.html) [Ambiguous]",
                "- [2](constants/2a.html) [UnknownPage]", "- no page [Unassigned]"]
    assert not check_pages.undefined_references(pages, progress)


def test_w12_misplaced_key_cannot_discharge_row():
    lines = (_tbl(["1 | [A2026] | text"], "lower") +
             "## References\n## Contribution notes\n- [A2026] wrong section\n").splitlines()
    got = check_pages.undefined_references({"1a": lines}, [])
    assert len(got) == 1 and got[0][:2] == ("W12", "constants/1a.md:7")


def test_w5_accepts_a_certified_row_that_rounds_to_the_readme_figure():
    page = ("| Bound | Reference | Comments |\n|---|---|---|\n"
            "| $2.15622552815421$ | [A] | cleared |\n"
            "| $2.156225528^\\*$ | [B] | prints the README figure exactly |\n")
    assert check_pages.marker_disagreements("16", ["2.156225528"], page, "README.md:1") == []


def test_w5_still_fires_when_only_an_asterisked_row_carries_the_figure():
    page = ("| Bound | Reference | Comments |\n|---|---|---|\n"
            "| $2.156224$ | [A] | certified, but a different figure |\n"
            "| $2.156225528^\\*$ | [B] | |\n")
    out = check_pages.marker_disagreements("16", ["2.156225528"], page, "README.md:1")
    assert [c for c, _, _ in out] == ["W5"]


def test_w7_short_cell_left_behind_by_a_newer_row():
    # 3a after #1483: the README kept 1.21418, the older [O2026] row, though the
    # newest unasterisked row is 1.214181425...; the cell's own ulp (1e-5) hid it.
    page = _tbl(["$1.21418$ | [O] | old.",
                 r"$> \frac{1214181425095974371}{10^{18}} = 1.214181425095974371$ | [D] | new."], side="lower")
    out = check_pages.certified_half_stale("3a", ["Ex", "1.21418 (1.214181425*)", ""], page, "README.md:22")
    assert [c for c, _, _ in out] == ["W7"]
    # The same short cell is a fair abbreviation when it is not some older row's figure.
    page2 = _tbl([r"$> \frac{1214181425095974371}{10^{18}} = 1.214181425095974371$ | [D] | new."], side="lower")
    assert check_pages.certified_half_stale("3a", ["Ex", "1.21418", ""], page2, "README.md:22") == []
    # A closed form shown short (5/9 as 0.5556) stays quiet.
    page3 = _tbl([r"$\frac{5}{9} \approx 0.5556$ | [A] | |"])
    assert check_pages.certified_half_stale("5b", ["Ex", "", "0.5556"], page3, "README.md:31") == []


def test_w7_fully_asterisked_cell_with_a_certified_row():
    # 21b after #1493: the page row lost its marker, the README cell did not.
    page = _tbl([r"$>0.30527071302430734025933741421668949936919662459971$* | [T] | |",
                 r"$\ge \frac{30527071302430734025933741421668949936919662459971549503767384451189551146161044}{10^{80}}$ | [D] | |"],
                side="lower")
    out = check_pages.certified_half_stale("21b", ["Ex", ">0.3052707130*", ""], page, "README.md:58")
    assert [c for c, _, _ in out] == ["W7"] and "no certified" in out[0][2]
    assert check_pages.certified_half_stale("21b", ["Ex", ">0.3052707130", ""], page, "README.md:58") == []


def test_frac_over_power_of_ten_parses():
    v, u = bounds.parse_bound_with_tol(r"$\ge \frac{12345}{10^{4}}$")
    assert v == Decimal("1.2345") and u == 0
    assert bounds.parse_bound_with_tol(r"\frac{3}{2^5}")[0] == Decimal(3) / 32


def test_w15_progress_order():
    lines = ["## Recent progress", "",
             "- [1a](x) **b:** foo by A, 25 Dec 2026.",
             "- [2a](x) **b:** bar by B, 26 Dec 2026.",
             "- [3a](https://e/2026-12-30) **b:** baz by C, 24 Dec 2026 (previously 1 Jan 2027).",
             "- an undated entry",
             "- [4a](x) **b:** qux by D, 20 Dec 2026."]
    out = check_pages.progress_order(lines)
    assert [w for _, w, _ in out] == ["progress.md:4"]
    # With the merge base, an old reversal is not blamed on the branch.
    assert check_pages.progress_order(lines, before=lines) == []
    assert check_pages.entry_date(lines[4]).isoformat() == "2026-12-24"


def test_orphaned_bound_rows_are_an_error():
    """#1664, #1681 and #1686 (30 Dec) appended a row after a blank line, off its table."""
    head = ["## Known lower bounds", "", "| Bound | Reference | Comments |", "| ----- | --------- | -------- |",
            "| $1$ | [A] | x |"]
    assert check_pages.orphaned_rows(head + ["| $2$ | [B] | y |"], "p.md") == []
    out = check_pages.orphaned_rows(head + ["", "| $2$ | [B] | y |"], "p.md")
    assert [(c, w) for c, w, _ in out] == [("E10", "p.md:7")], out
    # Display math with absolute values is not a table.
    assert check_pages.orphaned_rows(["$$", "|A - A| \\le |A + A|^{C} | x |", "$$"], "p.md") == []


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
    print("ok")
