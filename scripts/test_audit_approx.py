"""Run with python scripts/test_audit_approx.py in an environment with SymPy."""
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import SkipTest


def run_audit(root):
    if find_spec("sympy") is None:
        raise SkipTest("audit_approx requires SymPy")
    import audit_approx
    return audit_approx.audit(root)


def test_readme_bounds_and_progress():
    """A README carrying its own progress list, which is how it looked before
    14 Dec 2026. Kept deliberately: both files are read section-aware, so this
    is the compatibility case, not a stale fixture to be tidied away.
    """
    # The 73a table rounded up at five places. Its page was correct at six.
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "constants").mkdir()
        (root / "constants/73a.md").write_text(
            r"| $\frac{107}{40}+\frac{2}{\sqrt{3}} \approx 3.829701$* | [Ref] | |",
            encoding="utf-8")
        (root / "README.md").write_text(r"""## Table of Constants
| [73](constants/73a.html) | $1 \approx 2$ | $1/3 \approx 0.33$ | $<3.972$ ($\frac{107}{40}+\frac{2}{\sqrt{3}}\approx 3.82971$*) |
## Recent progress
- [9](constants/9a.html) $C_{9} \ge 134753^{1/10} \approx 3.258020$ (previously $1/2 \approx 0.5$).
- [73](constants/73a.html) $C_{73} \le 107/40+2/\sqrt{3} < 3.82971$.
- [48](constants/48a.html) $\approx 5.33386$ and $x \approx 1.0$.
- Example in code `$1 \approx 2$`.
## Maintainers
- Example outside the list $1 \approx 2$.
""", encoding="utf-8")
        bad, ok, skipped = run_audit(tmp)
        assert [(f, n, d, want) for f, n, _, d, want, _ in bad] == [
            ("README.md", 2, "3.82971", "3.82970"),
            ("README.md", 4, "3.258020", "3.258021"),
        ], bad
        assert ok == 3, ok
        assert [s[2] for s in skipped] == ["(no closed form)", "x"], skipped


def test_base_two_log():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "constants").mkdir()
        (root / "constants/35a.md").write_text(
            r"| $\log_2(1+\sqrt{2}) \approx 1.271$ | [AP24] | |" "\n"
            r"| $\log_{2}(1+\sqrt{2}) \approx 1.2716$ | [YL2026] | |" "\n"
            r"| $\log_2(3)+(1) \approx 2.585$ | [Ref] | |" "\n"
            r"| $\log_2 x \approx 1.0$ | [Ref] | |", encoding="utf-8")
        bad, ok, skipped = run_audit(tmp)
        assert [(row[1], row[4]) for row in bad] == [(1, "1.272")], bad
        assert ok == 1, ok
        assert [row[1] for row in skipped] == [3, 4], skipped


def test_page_only():
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "constants").mkdir()
        (root / "constants/1a.md").write_text(
            r"| $\sqrt{\frac{1}{2}} \approx 0.7071$ | [Ref] | $1 \approx 2$ |" "\n"
            r"| $2^{-14} \approx 6.1035 \times 10^{-5}$ | [Ref] | |",
            encoding="utf-8")
        assert run_audit(tmp) == ([], 2, [])


if __name__ == "__main__":
    try:
        test_readme_bounds_and_progress()
        test_base_two_log()
        test_page_only()
    except SkipTest as exc:
        print("skipped:", exc)
        raise SystemExit(0)
    print("ok")
