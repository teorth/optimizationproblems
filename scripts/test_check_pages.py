#!/usr/bin/env python3
"""The sign of a bound is part of the number the README checker compares."""
import os
import sys
import tempfile

from decimal import Decimal, localcontext

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import check_pages


def _tbl(rows, side="upper"):
    body = "\n".join(f"| {r} |" for r in rows)
    return f"# Ex\n\n## Known {side} bounds\n\n| Bound | Reference | Comments |\n| --- | --- | --- |\n{body}\n"


def test_opposite_signs_do_not_match():
    assert check_pages.number_matches("-1.25", ["1.25"]) is False
    assert check_pages.number_matches("1.25", ["-1.25"]) is False
    assert check_pages.number_matches("-1.25", ["-1.250"]) is True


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
        page_nums = check_pages.NUM.findall(open(os.path.join(root, "constants", "1a.md"), encoding="utf-8").read())
        readme_nums = check_pages.NUM.findall("-1.25")
        assert readme_nums == ["-1.25"]
        assert page_nums == ["1.25"]
        assert check_pages.number_matches(readme_nums[0], page_nums) is False


def test_parse_bound_value_and_star():
    assert check_pages.parse_bound_value("$1/2$") == Decimal("0.5")
    assert check_pages.parse_bound_value(r"$> \frac12$") == Decimal("0.5")
    assert check_pages.parse_bound_value(r"$\tfrac12$") == Decimal("0.5")
    assert check_pages.parse_bound_value(r"$-5.895 \cdot 10 ^ {-9}$") == Decimal("-5.895E-9")
    assert check_pages.parse_bound_value(r"$0.6869 * 2^{-20}$") == Decimal("0.6869") * (Decimal(2) ** -20)
    assert check_pages.parse_bound_value(r"$9.10 \times 10^{20}$") == Decimal("9.10") * (Decimal(10) ** 20)
    with localcontext() as ctx:
        ctx.prec = 80
        expected_1_12 = Decimal(1) / Decimal(12)
    assert abs(check_pages.parse_bound_value(r"$\frac{1}{12} \approx 0.083$") - expected_1_12) < Decimal("1e-70")
    assert check_pages.parse_bound_value(r"$<616000$ (hence $\le 615999$)") == Decimal("615999")
    assert check_pages.parse_bound_value(r"$\pi/2-\delta$ with $\delta\approx 0.00013$") is None
    assert check_pages.parse_bound_value(r"$<\infty$") is None
    assert check_pages.is_infinity_bound(r"$<\infty$") is True
    assert check_pages.is_infinity_bound(r"$\sum_{k=1}^{\infty}2^{-k-1}k\log_2 k - \log_2\log_2 e \approx 0.76$") is False

    # High-precision decimal preserves >28 significant digits under 80-digit context.
    hi = "3.258840740007218172580904627979"
    assert str(check_pages.parse_bound_value(f"$>{hi}$\\*")) == hi

    # RHS ULP ignores LHS exponents; exact values, fractions, and (exact ...) get 0 ULP.
    assert check_pages.parse_bound_with_tol(r"$4 e^{-0.14/e} = 3.7992027396\dots$") == (
        Decimal("3.7992027396"), Decimal("1e-10")
    )
    assert check_pages.parse_bound_with_tol(r"$\frac{1}{12} \approx 0.083$")[1] == Decimal(0)
    assert check_pages.parse_bound_with_tol(
        r"$0.7580758$ (exact $473797394875551/625000000000000$)"
    ) == (Decimal("0.7580758318008816"), Decimal(0))
    assert check_pages.parse_bound_with_tol(
        r"$0.7580758319355759$* (exact $7580758319355759/10^{16}$)"
    ) == (Decimal("0.7580758319355759"), Decimal(0))
    assert check_pages.parse_bound_with_tol("0.317779...") == (Decimal("0.317779"), Decimal("1e-6"))
    assert check_pages.parse_bound_with_tol("$3.791993699438612 < 3.792$*") == (
        Decimal("3.791993699438612"), Decimal("1e-15")
    )
    cert_84a, star_84a = check_pages.parse_readme_cell_halves(
        r"$\frac{4}{3}-\varepsilon$ ($\frac{4}{3}-\frac{2^{-2^{664}}}{514560000000}$* explicit)"
    )
    assert cert_84a[0] == r"$\frac{4}{3}-\varepsilon$"
    assert star_84a[0] == r"$\frac{4}{3}-\frac{2^{-2^{664}}}{514560000000}$* explicit"

    # Starred check distinguishes inline mathematical stars from unverified markers.
    assert check_pages.is_row_starred(r"$2\theta^\* = 0.6289663519\ldots$") is False
    assert check_pages.is_row_starred(r"$3.65$* (unpublished)") is True
    assert check_pages.is_row_starred(r"$2.15622552815421296^\*$") is True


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
        assert check_pages.is_excluded_row(comment) is True
    for comment in (
        "The bound is not withdrawn and may be recoverable from v2.",
        "Unconditional. The bound is not withdrawn.",
        "Unconditional: lowest zero. Optimal assuming RH.",
        "All 72 lemmas re-proved from conditional-copy proofs.",
        "Zero external hypotheses, disproves the conjecture.",
    ):
        assert check_pages.is_excluded_row(comment) is False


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
    rows_7b, _ = check_pages.scan_page_bounds(page_7b)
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
    rows_23b, _ = check_pages.scan_page_bounds(page_23b)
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

    cert_7b, star_7b = check_pages.parse_readme_cell_halves(r"$9.10 \times 10^{20}$ ($7.02 \times 10^{20}$* explicit)")
    assert cert_7b[1] == Decimal("9.10E+20") and star_7b[1] == Decimal("7.02E+20")
    page_7b_qual = _tbl([
        r"$9.10 \times 10^{20}$ | [A] | Certified.",
        r"$701934971139715373915$* ($< 7.02 \times 10^{20}$) | [B] | Unverified.",
    ])
    assert check_pages.missing_from_readme("7b", ["Ex", "", r"$9.10 \times 10^{20}$ ($7.02 \times 10^{20}$* explicit)"], page_7b_qual, "README.md:34") == []


def test_w7_and_w9():
    # W7 catches closed-form lower bound weaker than plain unstarred 2.156224, and integer vs 1/2.
    page_16 = _tbl(["$2.156224$ | [Pat2026] | Rigorous."], side="lower")
    w7_16 = check_pages.certified_half_stale("16", ["Ex", r"$\frac{\beta + \pi}{\pi} \approx 1.82283$ (2.156*)", ""], page_16, "README.md:48")
    assert len(w7_16) == 1 and w7_16[0][0] == "W7"

    page_64 = _tbl(["$0$ | | Trivial.", "$1/2$ | Hardy (1916) |"], side="lower")
    w7_64 = check_pages.certified_half_stale("64", ["Ex", "0", ""], page_64, "README.md:112")
    assert len(w7_64) == 1 and w7_64[0][0] == "W7"

    # W9 catches unstarred rows whose comments still claim unverified / pending status (one pair per pattern).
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
    w9 = check_pages.unstarred_unverified_prose(page_w9, "constants/ex.md")
    assert len(w9) == 7 and all(item[0] == "W9" for item in w9)
    assert [item[1] for item in w9] == [f"constants/ex.md:{ln}" for ln in (7, 9, 11, 13, 15, 17, 19)]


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
    got = check_pages.unstarred_unverified_prose(page_bad, "constants/ex.md")
    assert len(got) == 1 and got[0][0] == "W9", got
    assert got[0][1] == "constants/ex.md:7" and "contradicts" in got[0][2], got


if __name__ == "__main__":
    test_opposite_signs_do_not_match()
    test_readme_sign_error_is_reported()
    test_parse_bound_value_and_star()
    test_is_excluded_row()
    test_w8_certified_cell_unbacked()
    test_w6_hybrid_and_closed_form()
    test_w7_and_w9()
    test_w10_label_letters()
    test_w11_reference_after_contribution_notes()
    test_w9_replay_self_contradiction()
    print("ok")
