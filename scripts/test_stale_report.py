"""The maintenance preview must run while triage still has the fetched refs."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import tempfile
from unittest.mock import patch

import triage


def _report(statuses):
    live, checked = set(), []
    queue = [{"number": n} for n in statuses]

    def run(cmd, **kwargs):
        if cmd[:2] == ["git", "fetch"]:
            # Two kinds of fetch now: a PR head into a local ref (has a ":" in the
            # refspec), and the plain "git fetch -q origin main" that the clone
            # currency check makes. Only the first creates a ref to clean up.
            spec = next((c for c in cmd if ":" in c), None)
            if spec:
                ref = "refs/heads/" + spec.split(":")[1]
                assert ref not in live
                live.add(ref)
        elif cmd[:2] == ["git", "rev-parse"]:
            # The temp root has no origin, so origin/main does not resolve and
            # the currency check reports that it could not tell.
            return subprocess.CompletedProcess(cmd, 1, "")
        elif cmd[:3] == ["git", "update-ref", "-d"]:
            live.remove(cmd[3])
        elif cmd[0] != "git":
            assert Path(cmd[1]).name == "check_stale.py" and cmd[2] == "HEAD"
            assert cmd[3] in live
            n = int(cmd[3].split("/pr")[1])
            checked.append(n)
            if statuses[n] is None:
                raise OSError("cannot start preview")
            return subprocess.CompletedProcess(cmd, statuses[n], f"output for {n}\n")
        return subprocess.CompletedProcess(cmd, 0, "base" if cmd[1] == "merge-base" else "")

    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "stale.txt"
        (Path(tmp) / "README.md").write_text("", encoding="utf-8")
        with patch.object(triage, "gh_paged", return_value=queue), \
                patch.object(triage.subprocess, "run", side_effect=run), redirect_stdout(StringIO()):
            assert triage.main(["--root", tmp, "--no-comments", "--stale-report", str(report)]) == 0
        assert checked == list(statuses) and not live
        return report.read_text(encoding="utf-8")


def test_stale_preview_before_cleanup():
    report = _report({12: 0, 24: 1, 36: 2, 48: 0})
    assert "#24 (exit 1)\noutput for 24" in report
    assert "#36 (exit 2)\noutput for 36" in report
    assert "Review #24\nIncomplete for #36" in report
    assert "Checked 3 of 4" in report and "1 with findings, 1 incomplete" in report


def test_clean_and_empty_queues_are_different():
    assert "Checked 2 of 2" in _report({19: 0, 72: 0})
    assert _report({}) == "No open pull requests to check.\n"


def test_unavailable_checker_leaves_other_previews_running():
    report = _report({12: None, 24: 1})
    assert "cannot start preview" in report
    assert "Review #24\nIncomplete for #12\nChecked 1 of 2" in report


def test_failed_fetch_cannot_reuse_an_old_ref():
    with patch.object(triage, "gh_paged", return_value=[{"number": 12}]), \
            patch.object(triage.subprocess, "run", return_value=subprocess.CompletedProcess([], 1)), \
            redirect_stderr(StringIO()) as errors:
        try:
            triage.main(["--no-comments"])
        except SystemExit as exc:
            assert exc.code == 2 and "could not fetch #12" in errors.getvalue()
        else:
            raise AssertionError("continued after a failed fetch")
