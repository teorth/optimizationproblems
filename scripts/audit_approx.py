"""Check every display decimal written beside a closed form against nearest rounding.

Two rounding rules apply in this repository, and they differ on purpose:

  * A decimal that *is* the recorded bound -- a bare decimal in a Bound column,
    or a README cell half with no closed form beside it -- is rounded **away
    from the true value**: up for an upper bound, truncated for a lower one. The
    printed number is the claim, so it has to be a number that actually holds.

  * A decimal written as `\\approx d` beside a closed form is rounded **to
    nearest**. Here the closed form is the claim and `d` is a reading aid, so
    the most accurate reading is the right one. Adopted 5 Dec 2026.

This checks the second rule, which `check_pages.py` cannot: evaluating
$\\sqrt{4-\\sqrt{15}}$ or $134753^{1/10}$ needs sympy, and the merge gate is
deliberately stdlib-only so it runs anywhere with no install step. So this is a
separate, occasional audit rather than part of the gate.

It is deliberately narrow. A small LaTeX vocabulary is translated to sympy and
anything left holding an unrecognised token is **skipped and reported as
skipped, never guessed at** -- silently "correcting" a bound on a misparse would
be far worse than leaving a historical row unchecked. The audit covers the Bound
column on constant pages, the README bounds, and the Recent progress
list in progress.md (which was part of README.md until 14 Dec 2026).

Usage:
    python scripts/audit_approx.py          # report disagreements
    python scripts/audit_approx.py --all    # also list what was skipped

Exits 1 if any row disagrees with nearest rounding, 0 otherwise, 2 if sympy is
not installed.
"""
import glob
import io
import os
import re
import sys
from decimal import Decimal, localcontext, ROUND_HALF_UP

try:
    import sympy
    from sympy import Rational  # noqa: F401  (named inside translated expressions)
except ImportError:
    sys.stderr.write("audit_approx: needs sympy (pip install sympy); "
                     "the merge gate check_pages.py does not.\n")
    sys.exit(2)

PREC = 50

# a decimal after \approx, optionally followed by a scientific-notation factor
APPROX = re.compile(r"\\approx\s*(-?\d+(?:\.\d+)?)\s*"
                    r"(?:(?:\\times|\\cdot|\*)\s*10\s*\^\s*\{?(-?\d+)\}?)?")

# tokens the translator refuses to touch: free variables, operators, named constants
SKIP_TOKENS = re.compile(
    r"\\(?:ldots|dots|cdots|text|mathrm|operatorname|sum|prod|int|lim|inf|sup"
    r"|limsup|liminf|max|min|binom|choose|zeta|Gamma|Lambda|alpha|beta|gamma"
    r"|delta|epsilon|varepsilon|theta|lambda|mu|nu|rho|sigma|tau|phi|varphi"
    r"|chi|psi|omega|Omega|infty)\b|[A-Za-z]_|\\!|_\{|[A-Za-z]\^|\bC\b|\bA\b"
)


def to_sympy(tex):
    """Translate a narrow LaTeX vocabulary to a sympy-parsable string, or None."""
    t = tex.strip().strip("$").strip()
    t = t.replace("\\left", "").replace("\\right", "")
    t = re.sub(r"\\[,;:! ]", "", t)
    t = t.replace("{,}", "")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    # 35a uses a base-two log. Only translate a single, delimited
    # argument so a trailing term cannot end up inside the logarithm.
    t = re.sub(r"^\\log_(?:2|\{2\})\s*\(([^()]*)\)$",
               r"(\\log(\1)/\\log(2))", t)
    if not t or SKIP_TOKENS.search(t):
        return None

    # Work from the inside out: 73a has a square root in a denominator,
    # and other rows have fractions under square roots.
    frac = re.compile(r"\\[tdc]?frac\s*\{([^{}]*)\}\s*\{([^{}]*)\}")
    t = re.sub(r"\\[tdc]?frac\s*(\d)\s*(\d)", r"((\1)/(\2))", t)
    root = re.compile(r"\\sqrt\s*\[([^\]]+)\]\s*\{([^{}]*)\}")
    sq = re.compile(r"\\sqrt\s*\{([^{}]*)\}")
    for _ in range(8):
        before = t
        t = frac.sub(r"((\1)/(\2))", t)
        t = root.sub(r"((\2)**(Rational(1,1)/(\1)))", t)
        t = sq.sub(r"(sqrt(\1))", t)
        if t == before:
            break
    t = re.sub(r"\\sqrt\s*(\d+|\\pi|e)", r"(sqrt(\1))", t)

    t = t.replace("\\pi", "pi")
    t = re.sub(r"\\(?:ln|log)\s*\{([^{}]*)\}", r"log(\1)", t)
    t = re.sub(r"\\(?:ln|log)\s*\(", "log(", t)
    t = re.sub(r"\\exp\s*\{([^{}]*)\}", r"exp(\1)", t)
    t = t.replace("\\cdot", "*").replace("\\times", "*")
    t = t.replace("^", "**")
    t = t.replace("{", "(").replace("}", ")")
    if "\\" in t:
        return None

    # implicit multiplication
    t = re.sub(r"(\d)\s*(?=(?:pi|e\b|sqrt|log|exp|\())", r"\1*", t)
    t = re.sub(r"(?<=\))\s*(?=\()", "*", t)
    t = re.sub(r"(?<=\))\s*(?=(?:pi|e\b|sqrt|log|exp|\d))", "*", t)
    t = re.sub(r"(?<=pi)\s*(?=(?:pi|sqrt|log|exp|\d|\())", "*", t)
    if not re.fullmatch(r"[-+*/()0-9.\s]*"
                        r"(?:pi|e|sqrt|log|exp|Rational|,|[-+*/()0-9.\s])*", t):
        return None
    return t


def value(tex):
    """The closed form's value to PREC digits, or None if it cannot be read safely."""
    s = to_sympy(tex)
    if s is None:
        return None
    try:
        expr = sympy.sympify(s, rational=True)
        if expr.free_symbols:
            return None
        v = expr.evalf(PREC)
        return v if v.is_real else None
    except Exception:
        return None


def nearest(v, digits, scale=0):
    """v rounded to nearest at `digits` places, after dividing out 10**scale."""
    with localcontext() as c:
        c.prec = PREC
        d = Decimal(str(sympy.N(v, PREC - 5))).scaleb(-scale)
        return str(d.quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def same(a, b):
    """Printed-decimal equality, ignoring trailing zeros."""
    norm = lambda s: s.rstrip("0").rstrip(".") if "." in s else s
    return norm(a) == norm(b)


def audit_cells(path, is_readme):
    """Yield page bound cells, or individual formulas from README.md / progress.md.

    is_readme selects the section-aware reading used for both of those files:
    the table halves under "Table of Constants" and whole bullets under
    "Recent progress", which moved to progress.md on 14 Dec 2026.
    """
    section = None
    with io.open(path, encoding="utf-8") as lines:
        for ln, line in enumerate(lines, 1):
            line = line.strip()
            if is_readme and line.startswith("## "):
                section = line[3:].strip()
            if "\\approx" not in line:
                continue
            if not is_readme:
                if line.startswith("|"):
                    yield ln, line.split("|")[1] if line.count("|") > 2 else line
                continue
            if section == "Table of Constants" and line.startswith("|"):
                # Exclude the number and description columns.
                cells = re.split(r"(?<!\\)\|", line.strip("|"))[2:4]
            elif section == "Recent progress" and line.startswith(("- ", "* ")):
                cells = [line]
            else:
                continue
            for cell in cells:
                # Keep examples in inline code out of the audit.
                cell = re.sub(r"`[^`]*`", "", cell)
                for formula in re.findall(r"\$([^$]+)\$", cell):
                    yield ln, formula


def audit(root="."):
    bad, ok, skipped = [], 0, []
    paths = sorted(glob.glob(os.path.join(root, "constants", "*.md")))
    sectioned = [os.path.join(root, name) for name in ("README.md", "progress.md")]
    paths += [p for p in sectioned if os.path.isfile(p)]
    for path in paths:
        rel = os.path.basename(path)
        for ln, cell in audit_cells(path, path in sectioned):
            for m in APPROX.finditer(cell):
                printed, exp = m.group(1), int(m.group(2) or 0)
                # Progress entries often begin with a relation such as C_9 \ge ...
                lhs = re.split(r"\\approx|\\(?:leq?|geq?)\b|[<>=]", cell[:m.start()])[-1]
                lhs = lhs.strip().strip("$").strip()
                if not lhs:
                    skipped.append((rel, ln, "(no closed form)", printed))
                    continue
                v = value(lhs)
                if v is None:
                    skipped.append((rel, ln, lhs[:44], printed))
                    continue
                digits = len(printed.split(".")[1]) if "." in printed else 0
                want = nearest(v, digits, exp)
                if same(want, printed):
                    ok += 1
                else:
                    bad.append((rel, ln, lhs[:40], printed, want, exp))
    return bad, ok, skipped


def main():
    bad, ok, skipped = audit()
    print("closed forms read: %d   disagree with nearest: %d   skipped: %d"
          % (ok + len(bad), len(bad), len(skipped)))
    if bad:
        print()
        for rel, ln, lhs, printed, want, exp in bad:
            tail = (" x 10^%d" % exp) if exp else ""
            print("  W  %-12s:%-4d %-40s prints %s%s, nearest %s"
                  % (rel, ln, lhs, printed, tail, want))
    if "--all" in sys.argv:
        print("\n  -- skipped: vocabulary not recognised, so NOT checked --")
        for rel, ln, lhs, printed in skipped:
            print("     %-12s:%-4d %-44s (%s)" % (rel, ln, lhs, printed))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
