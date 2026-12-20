#!/usr/bin/env python3
"""Run every test in scripts/test_*.py.

One command, and no list of test names to keep in step. The previous
arrangement had test_check_pages.py calling its tests by name from __main__,
so a test added without a matching line in that list never ran -- which is the
one failure a test suite must not have. Files are found by glob and tests by
name within each file, so adding either is enough to have it run.

A test that raises unittest.SkipTest is reported and does not fail the run:
audit_approx.py needs sympy, which the merge gate deliberately does not.

Usage:  python3 scripts/test_all.py
Exit status is 1 if any test fails. Pure Python 3 standard library.
"""
import glob
import os
import sys
import traceback
from importlib import import_module
from unittest import SkipTest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def main():
    failed, ran, skipped = [], 0, []
    for path in sorted(glob.glob(os.path.join(HERE, "test_*.py"))):
        mod_name = os.path.basename(path)[:-3]
        if mod_name == "test_all":
            continue
        try:
            mod = import_module(mod_name)
        except SkipTest as exc:
            skipped.append((mod_name, str(exc)))
            continue
        for name in sorted(vars(mod)):
            fn = getattr(mod, name)
            if not name.startswith("test_") or not callable(fn):
                continue
            try:
                fn()
                ran += 1
            except SkipTest as exc:
                skipped.append(("%s.%s" % (mod_name, name), str(exc)))
            except Exception:
                failed.append("%s.%s" % (mod_name, name))
                print("FAIL %s.%s" % (mod_name, name))
                traceback.print_exc()

    for what, why in skipped:
        print("skip %s: %s" % (what, why))
    print("\n%d passed, %d failed, %d skipped" % (ran, len(failed), len(skipped)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
