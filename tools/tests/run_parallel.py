#!/usr/bin/env python3
"""Run the tools' tests at the same time, on every core this process may use.

The same tests as `python3 -m unittest discover -s tools`, one per process
at a time, since they take over stdout and the environment.

    tools/tests/run_parallel.py [FOLDER]
"""
import io
import os
import sys
import time
import unittest
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent

tests = []  # filled before the workers are forked, so they have it too


def run_one(index):
    """Whether the test passed, whether it was skipped, and its report."""
    report = io.StringIO()
    result = unittest.TextTestRunner(stream=report, verbosity=0).run(tests[index])
    return result.wasSuccessful(), bool(result.skipped), report.getvalue()


def each_test(suite):
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            yield from each_test(test)
        else:
            yield test


def main(folder=TOOLS):
    """Returns the exit code: 0 all passed, 1 a failure or no tests found."""
    start = time.monotonic()
    tests.extend(each_test(unittest.defaultTestLoader.discover(str(folder))))
    if not tests:
        print(f"No tests in {folder}")
        return 1
    failed = skipped = 0
    with ProcessPoolExecutor(len(os.sched_getaffinity(0)), mp_context=get_context("fork")) as pool:
        for test, (passed, was_skipped, report) in zip(tests, pool.map(run_one, range(len(tests)))):
            skipped += was_skipped
            if not passed:
                failed += 1
                print(f"{test.id()}\n{report}")
    print(f"Ran {len(tests)} tests in {time.monotonic() - start:.1f}s: "
          f"{failed or 'none'} failed, {skipped or 'none'} skipped")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(*sys.argv[1:]))
