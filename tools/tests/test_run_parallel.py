"""Spec of run_parallel.py: it must never call a suite green that isn't."""
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

RUNNER = Path(__file__).resolve().parent / "run_parallel.py"

PASSING = "import unittest\nclass Good(unittest.TestCase):\n    def test_good(self): pass\n"


class RunParallel(unittest.TestCase):
    def run_on(self, **files):
        with tempfile.TemporaryDirectory() as folder:
            for name, text in files.items():
                (Path(folder) / f"{name}.py").write_text(text)
            result = subprocess.run([sys.executable, str(RUNNER), folder], capture_output=True, text=True, timeout=60)
        last_line = re.sub(r"in [0-9.]+s", "in <time>", result.stdout.strip().rpartition("\n")[2])
        return result.returncode, last_line, result

    def test_a_suite_that_passes_gives_exit_code_0(self):
        self.assertEqual(self.run_on(test_good=PASSING)[:2], (0, "Ran 1 tests in <time>: none failed, none skipped"))

    def test_a_test_that_does_not_pass_gives_exit_code_1_and_is_named(self):
        cases = [
            ("a failed check", "def test_bad(self): self.assertEqual(1, 2)", "1 != 2"),
            ("an error", "def test_bad(self): raise RuntimeError('oops')", "RuntimeError: oops"),
            ("a failed row of a table",
             "def test_bad(self):\n        with self.subTest('row 3'): self.fail('oops')", "[row 3]"),
        ]
        for label, test, reason in cases:
            with self.subTest(label):
                code, last_line, result = self.run_on(
                    test_good=PASSING, test_bad=f"import unittest\nclass Bad(unittest.TestCase):\n    {test}\n")

                self.assertEqual((code, last_line), (1, "Ran 2 tests in <time>: 1 failed, none skipped"))
                self.assertIn("test_bad.Bad.test_bad\n", result.stdout)
                self.assertIn(reason, result.stdout)

    def test_a_test_file_that_cannot_be_loaded_gives_exit_code_1(self):
        code, last_line, result = self.run_on(test_good=PASSING, test_bad="import no_such_module\n")

        self.assertEqual((code, last_line), (1, "Ran 2 tests in <time>: 1 failed, none skipped"))
        self.assertIn("No module named 'no_such_module'", result.stdout)

    def test_a_test_that_ends_its_process_gives_exit_code_1(self):
        code, _, result = self.run_on(test_good=PASSING, test_bad=(
            "import os, unittest\nclass Bad(unittest.TestCase):\n    def test_bad(self): os._exit(0)\n"))

        self.assertEqual(code, 1)
        self.assertIn("BrokenProcessPool", result.stderr)

    def test_a_skipped_test_is_counted(self):
        skipped = "import unittest\nclass Later(unittest.TestCase):\n    @unittest.skip('later')\n    def test_it(self): pass\n"

        self.assertEqual(self.run_on(test_later=skipped)[:2], (0, "Ran 1 tests in <time>: none failed, 1 skipped"))

    def test_a_folder_without_tests_gives_exit_code_1(self):
        self.assertEqual(self.run_on()[0], 1)


if __name__ == "__main__":
    unittest.main()
