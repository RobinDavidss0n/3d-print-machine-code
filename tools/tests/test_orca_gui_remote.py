"""Spec of orca_gui_remote.py, called directly for what can't be brought
about through ssh: a name taken in the middle of a write, what a killed
write left behind, and a host without docker or with an odd one. The rest of
what it does is in test_orca_presets.py.
"""
import io
import json
import os
import shutil
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import orca_gui_remote
from tests.scenario import tree

NAME = "TEST 2026-12-22-1 PLA.json"
TEXT = '{\n\t"name": "TEST 2026-12-22-1 PLA",\n\t"filament_notes": "65 °C"\n}\n'


class RemoteTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)


class WritingANewFile(RemoteTestCase):
    def write(self, name=NAME, text=TEXT):
        orca_gui_remote.write_new_file(str(self.tmp), name, text)

    def assert_name_taken(self):
        with self.assertRaises(orca_gui_remote.Failed) as caught:
            self.write()
        self.assertEqual(caught.exception.answer, {"failed": "name taken"})

    def test_a_file_that_has_the_name_is_not_replaced(self):
        (self.tmp / NAME).write_text("somebody else's")

        self.assert_name_taken()

        self.assertEqual(tree(self.tmp), {NAME: b"somebody else's"})

    def test_a_link_that_leads_nowhere_and_has_the_name_is_not_replaced(self):
        (self.tmp / NAME).symlink_to("nowhere")

        self.assert_name_taken()

        self.assertEqual({path.name: os.readlink(path) for path in self.tmp.iterdir()}, {NAME: "nowhere"})

    def test_what_a_killed_write_left_behind_is_cleared_away_and_not_mixed_in(self):
        (self.tmp / orca_gui_remote.UNFINISHED).write_text("half of another preset " * 100)

        self.write()

        self.assertEqual(tree(self.tmp), {NAME: TEXT.encode()})

    def test_a_second_write_waits_until_the_first_is_done(self):
        second = threading.Thread(target=self.write, args=("second.json", "second"))
        fsync = os.fsync

        def second_starts_before_the_first_is_done(descriptor):
            fsync(descriptor)
            if second.ident is None:
                second.start()
                second.join(0.3)  # time to get in the way, if it could

        with mock.patch("os.fsync", second_starts_before_the_first_is_done):
            self.write("first.json", "first")
            second.join()

        self.assertEqual(tree(self.tmp), {"first.json": b"first", "second.json": b"second"})


class AskingDocker(RemoteTestCase):
    """Unless docker says plainly that orca-gui is stopped, nothing is
    written, and unless it hands over the built-in presets whole, none are
    told."""

    def test_an_unclear_answer_from_docker_stops_the_write_with_its_reason(self):
        cases = [  # the docker program on the host, as an sh script; the reason
            ("not installed", None, "could not run docker: No such file or directory"),
            ("no answer in time", "exec /bin/sleep 30", "docker did not answer within 0.2 s"),
            ("an unknown word", "echo maybe", "docker answered 'maybe'"),
            ("no word at all", "exit 0", "docker answered ''"),
            ("a failure without a reason", "echo false; exit 3", "docker answered 'false'"),
        ]
        for label, docker, reason in cases:
            with self.subTest(label):
                self.setUp()
                user = self.tmp / "user"
                (user / "an-account" / "filament").mkdir(parents=True)

                with mock.patch.object(orca_gui_remote, "USER_FOLDER", str(user)):
                    answer = self.answer_to({"do": "create", "folder": "filament", "name": "PLA", "text": TEXT}, docker)

                self.assertEqual(answer, {"failed": "state", "reason": reason})
                self.assertEqual(tree(user), {})

    def test_built_in_presets_that_docker_does_not_hand_over_whole_are_a_failure_with_its_reason(self):
        cases = [  # the docker program on the host, as an sh script; the reason
            ("not installed", None, "could not run docker: No such file or directory"),
            ("no answer in time", "exec /bin/sleep 30", "docker did not answer within 0.2 s"),
            ("something else than files", "echo maybe", "docker cp gave no whole tar file: truncated header"),
            ("nothing", "exit 0", "docker cp gave no whole tar file: empty file"),
        ]
        for label, docker, reason in cases:
            with self.subTest(label):
                self.setUp()

                answer = self.answer_to({"do": "read built-in", "presets": [["filament", "Generic PETG"]]}, docker)

                self.assertEqual(answer, {"failed": "built-in", "reason": reason})

    def answer_to(self, request, docker):
        """docker: the program of that name there, as an sh script, or None
        when there is none."""
        programs = self.tmp / "bin"
        programs.mkdir()
        if docker:
            (programs / "docker").write_text(f"#!/bin/sh\n{docker}\n")
            (programs / "docker").chmod(0o755)
        stdout = io.StringIO()
        with mock.patch.dict(os.environ, {"PATH": str(programs)}), \
                mock.patch.object(orca_gui_remote, "DOCKER_TIMEOUT_SECONDS", 0.2), \
                mock.patch("sys.stdin", io.StringIO(json.dumps(request))), redirect_stdout(stdout):
            orca_gui_remote.main()
        return json.loads(stdout.getvalue())


if __name__ == "__main__":
    unittest.main()
