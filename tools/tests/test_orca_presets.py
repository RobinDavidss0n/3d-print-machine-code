"""Spec of the orca-presets command: `status` and `new-test`.

Both run against the ssh host described in scenario.py. Texts written with
two backslashes before the n hold a literal backslash-n, which is how the
account (and a file made from it) keeps a line break in G-code and notes;
a file Orca saved itself holds a real line break there.
"""
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import date
from pathlib import Path
from unittest import mock

import orca_presets
import pull_presets
from tests.scenario import (HOST, LIST, ORCA_ACCOUNT, PRINTER_04_ID, TEST_KEY, Scenario,
                            fixture, kprofiles_path, tree)

HEADLINE = "Presets that differ between the account, orca-gui and presets/current:"
RUNNING = "orca-gui is running; stop it first, since Orca reads new preset files only when it starts"
PLA = "PLA Matte - 0.4 HF"
PRINTER = "P1S - 0.4 HF"
PROCESS = "main - 0.4 nozzle"

# The recorded account's presets as Orca keeps them on disk.
RECORDED_ORCA_FILES = [
    ("printer", "Bambu Lab P1S - 0.15", {
        "inherits": "Bambu Lab P1S 0.2 nozzle",
        "machine_start_gcode": ";===== machine: P1S ========================\n"
                               ";===== date: 20231107 =====================\n"
                               ";===== turn on the HB fan & MC board fan =================\n"
                               "M104 S75 ;set extruder temp to turn on the HB fan and prevent filament oozing from nozzle",
        "nozzle_diameter": ["0.15"],
        "nozzle_type": ["brass", "brass"],
        "printer_extruder_id": ["1", "1"],
        "printer_extruder_variant": ["Direct Drive Standard", "Direct Drive High Flow"],
        "printer_settings_id": "Bambu Lab P1S - 0.15",
        "retraction_length": ["0.5", "0.5"]}),
    ("printer", "P1S - 0.4 HF", {
        "inherits": "Bambu Lab P1S 0.4 nozzle",
        "machine_start_gcode": ";===== machine: P1S ========================\\n"
                               ";===== date: 20231107 =====================\\n"
                               ";===== turn on the HB fan & MC board fan =================\\n"
                               "M104 S75 ;set extruder temp to turn on the HB fan and prevent filament oozing from nozzle",
        "printer_notes": "steinwipe_before_abl\\nsteinwipe_after_tool_change",
        "printer_settings_id": "P1S - 0.4 HF",
        "retraction_length": ["0.4", "0.4"],
        "retraction_speed": ["45", "45"],
        "template_custom_gcode": ";BBS_P1_Template Custom G-code\\n"
                                 ";==========================================================\\n"
                                 ";----------------------LECKIESTEIN-------------------------\\n"
                                 ";==========================================================",
        "z_hop": ["0.2", "0.2"]}),
    ("filament", "Generic PETG HF - 0.4 HF nozzle", {
        "compatible_printers": [
            "Bambu Lab X1 Carbon 0.4 nozzle", "Bambu Lab X1 Carbon 0.6 nozzle", "Bambu Lab X1 Carbon 0.8 nozzle",
            "Bambu Lab X1E 0.4 nozzle", "Bambu Lab X1E 0.6 nozzle", "Bambu Lab X1E 0.8 nozzle",
            "Bambu Lab P1S 0.8 nozzle", "Bambu Lab P1S 0.4 nozzle", "Bambu Lab P1S 0.6 nozzle",
            "Bambu Lab X1 0.4 nozzle", "Bambu Lab X1 0.6 nozzle", "Bambu Lab X1 0.8 nozzle"],
        "filament_flow_ratio": ["0.97", "0.97"],
        "filament_max_volumetric_speed": ["18", "18"],
        "filament_settings_id": ["Generic PETG HF - 0.4 HF nozzle"],
        "inherits": "Generic PETG HF @BBL X1C",
        "nozzle_temperature": ["250", "250"],
        "nozzle_temperature_initial_layer": ["230", "230"],
        "pressure_advance": ["0.045", "0.045"]}),
    ("filament", "Generic PETG HF - 0.6 & 0.8 HF nozzle", {
        "filament_settings_id": ["Generic PETG HF - 0.6 & 0.8 HF nozzle"],
        "inherits": "Generic PETG HF @BBL X1C",
        "nozzle_temperature": ["250", "250"]}),
    ("process", "main - 0.4 nozzle", {
        "inherits": "0.20mm Standard @BBL X1C",
        "print_settings_id": "main - 0.4 nozzle",
        "seam_position": "aligned_back",
        "sparse_infill_density": "10%",
        "sparse_infill_pattern": "gyroid",
        "top_shell_layers": "4"}),
]


class OrcaPresetsTestCase(unittest.TestCase):
    """Starts with an empty account, an orca-gui signed in to it and a repo
    without presets."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / "repo"
        self.current = self.repo / "presets" / "current"
        self.current.mkdir(parents=True)
        self.remote = Scenario(self.tmp)
        self.remote.list_with(printer=[], filament=[], process=[])
        self.remote.sign_in_orca()

    def run_tool(self, *argv, client=None, orca_gui=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = orca_presets.main(list(argv), client=client or self.remote.client(),
                                     orca_gui=orca_gui or self.remote.orca_gui(), repo=self.repo,
                                     today=date(2026, 12, 22))
        return code, stdout.getvalue(), stderr.getvalue()

    def in_account(self, kind, name, **values):
        """A preset in the account, whose values are texts."""
        number = sum(len(entries) for entries in self.remote.listing.values())
        self.remote.add_preset(kind, f"30000000-0000-0000-0000-{number:012}", name, {
            "base_id": "GFSG96_00", "name": name, "type": "print" if kind == "process" else kind,
            "version": "2.1.0.19", **values})

    def in_git(self, kind, file_stem, **values):
        """A preset in presets/current/, as pull-presets writes it. Its name
        is the file's, unless values has another."""
        file = self.current / kind / f"{file_stem}.json"
        file.parent.mkdir(exist_ok=True)
        content = {"name": file_stem, "type": "print" if kind == "process" else kind, **values}
        file.write_text(json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")

    def everywhere(self, kind, name, values, orca_values, sync_info=""):
        """The same preset in all three places, with orca-gui's own form of
        its values."""
        self.in_account(kind, name, **values)
        self.in_git(kind, name, **values)
        self.remote.orca_file(kind, name, orca_values, sync_info)

    def pla_everywhere(self, sync_info=""):
        self.everywhere("filament", PLA, {"nozzle_temperature": "220,220"},
                        {"nozzle_temperature": ["220", "220"]}, sync_info)


class StatusWhenAllAgree(OrcaPresetsTestCase):
    def test_a_pulled_account_and_the_files_orca_keeps_of_it_all_agree(self):
        self.remote.list_with(**fixture("profiles-list.json"))
        for kind, name, setting in RECORDED_ORCA_FILES:
            self.remote.orca_file(kind, name, setting)
        with redirect_stdout(io.StringIO()):
            pull_presets.main(["--out", str(self.current)], client=self.remote.client())

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 5\n", ""))

    def test_a_value_as_the_accounts_text_and_as_orcas_file_keeps_it_is_the_same_value(self):
        cases = [  # field, the account's text, orca-gui's file
            ("nozzle_temperature", "245,245", ["245", "245"]),
            ("overhang_fan_threshold", "25%", ["25%"]),
            ("filament_z_hop", "nil,0.6", ["nil", "0.6"]),
            ("filament_extruder_variant", '"Direct Drive Standard";"Direct Drive High Flow"',
             ["Direct Drive Standard", "Direct Drive High Flow"]),
            ("compatible_printers", '"P1S 0.4 HF"', ["P1S 0.4 HF"]),
            ("filament_type", "PETG;PLA", ["PETG", "PLA"]),
            ("filament_vendor", '"a;b";"say \\"hi\\""', ["a;b", 'say "hi"']),
            ("compatible_prints", "", []),
            ("filament_start_gcode", '""', [""]),
            ("filament_notes", '"Seams: off->on\\\\nFan: 40->100"', ["Seams: off->on\\nFan: 40->100"]),
            ("filament_end_gcode", '"M400\\nM106 S0"', ["M400\nM106 S0"]),
            ("inherits", "Generic PETG HF @BBL X1C", "Generic PETG HF @BBL X1C"),
            ("thumbnails", "48x48/PNG, 300x300/PNG", "48x48/PNG, 300x300/PNG"),
            ("machine_start_gcode", "G28\\nM104 S75", "G28\\nM104 S75"),
            ("machine_end_gcode", 'M400\\n{if type == \\"PETG\\"}\\nM106 S0', 'M400\n{if type == "PETG"}\nM106 S0'),
        ]
        self.everywhere("filament", PLA, {field: text for field, text, _ in cases},
                        {field: value for field, _, value in cases})

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def test_a_value_that_is_not_text_is_the_same_as_its_text(self):
        cases = [  # field, the account's value, orca-gui's file
            ("a_number", 5, "5"),
            ("b_number_in_the_file", "0.2", 0.2),
            ("c_list_of_numbers", "245,245", [245, 245]),
            ("d_object", {"b": 1, "a": "x"}, {"a": "x", "b": 1}),
        ]
        self.everywhere("process", PROCESS, {field: value for field, value, _ in cases},
                        {field: value for field, _, value in cases})

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def test_ids_times_versions_and_where_a_preset_came_from_are_no_difference(self):
        self.in_account("filament", PLA, nozzle_temperature="220,220", version="2.1.0.19", user_id="998877",
                        setting_id="PFUS1", updated_time="1797521999", update_time="1797521999", is_custom="1")
        self.in_git("filament", PLA, nozzle_temperature="220,220")
        self.remote.orca_file("filament", PLA, {"nozzle_temperature": ["220", "220"], "version": "2.8.0.16",
                                                "from": "User"})

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def test_files_that_are_not_the_accounts_presets_are_not_compared(self):
        self.pla_everywhere()
        self.remote.orca_file("filament", "Made before the sign-in", {}, folder="default")
        shutil.copy(self.remote.orca_path("filament", PLA), self.remote.orca_path("filament", PLA, ".json.bak-20261221"))
        self.remote.orca_path("printer", "notes", ".txt").write_text("not a preset")
        (self.current / "kprofiles" / "0.4").mkdir(parents=True)
        (self.current / "kprofiles" / "0.4" / "PLA.json").write_text('{"k_value": "0.02", "name": "PLA"}\n')
        (self.current / "README.md").write_text("not a preset")

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def test_the_folder_orca_prepares_exports_in_is_not_an_account(self):
        self.pla_everywhere()
        (self.remote.orca_user / "Temp" / "filament").mkdir(parents=True)

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def test_preset_folders_orca_has_not_made_yet_hold_no_presets(self):
        self.pla_everywhere()
        for folder in ("machine", "process", "filament/base"):
            shutil.rmtree(self.remote.orca_user / ORCA_ACCOUNT / folder)

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def test_a_name_that_is_not_ascii_is_the_same_everywhere(self):
        self.everywhere("filament", "PETG vit – 65 °C", {"filament_notes": "torka vid 65 °C"},
                        {"filament_notes": "torka vid 65 °C"})

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def test_presets_that_inherit_from_none_are_read_from_orcas_base_folder(self):
        for kind, name in [("printer", "Own printer"), ("filament", "Own filament"), ("process", "Own process")]:
            self.in_account(kind, name, notes="mine")
            self.in_git(kind, name, notes="mine")
            self.remote.orca_file(kind, f"base/{name}", {"notes": "mine"})

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 3\n", ""))

    def test_the_presets_can_be_compared_while_the_printer_is_offline(self):
        self.pla_everywhere()
        for size in ("0.2", "0.4", "0.6", "0.8"):
            self.remote.answer(kprofiles_path(size), {"detail": "Printer not connected"}, status=400)

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def test_comparing_works_while_orca_gui_runs_and_changes_nothing(self):
        self.pla_everywhere()
        self.remote.orca_gui_is("running")
        before = tree(self.remote.dir / "home"), tree(self.repo)

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

        self.assertEqual((tree(self.remote.dir / "home"), tree(self.repo)), before)


class StatusWithDifferences(OrcaPresetsTestCase):
    def test_each_differing_field_is_named_with_its_value_in_every_place(self):
        self.pla_everywhere()
        self.in_account("printer", PRINTER, retraction_length="0.4,0.4", z_hop="0.2,0.2", retraction_speed="45,45")
        self.in_git("printer", PRINTER, retraction_length="0.5,0.5", z_hop="0.2,0.2", retraction_speed="45,45")
        self.remote.orca_file("printer", PRINTER, {"retraction_length": ["0.4", "0.4"], "z_hop": ["0.3", "0.3"],
                                                   "retraction_speed": ["45", "45"]})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 2\n"
            "\n"
            "printer 'P1S - 0.4 HF'\n"
            "  retraction_length\n"
            "    account: 0.4,0.4\n"
            "    orca-gui: 0.4,0.4\n"
            "    presets/current: 0.5,0.5\n"
            "  z_hop\n"
            "    account: 0.2,0.2\n"
            "    orca-gui: 0.3,0.3\n"
            "    presets/current: 0.2,0.2\n"), ""))

    def test_values_that_look_alike_but_are_not_the_same_are_differences(self):
        cases = [  # field, the account's text, orca-gui's file
            ("a_order", "0.1,0.2", ["0.2", "0.1"]),
            ("b_fewer_values", "245,245", ["245"]),
            ("c_no_value_of_its_own", "nil,0.4", ["nil", "nil"]),
            ("d_one_text_with_a_semicolon", '"PLA;PETG"', ["PLA", "PETG"]),
            ("e_last_line_break", "M400\\n", "M400"),
            ("f_spaces", "M400  S1", "M400 S1"),
            ("g_case", "Gyroid", "gyroid"),
            ("h_empty_text", "", "0"),
        ]
        self.everywhere("process", PROCESS, {field: text for field, text, _ in cases},
                        {field: value for field, _, value in cases})

        code, out, err = self.run_tool("status")

        self.assertEqual((code, err), (1, ""))
        self.assertEqual([line.split(",")[0].strip() for line in out.splitlines()
                          if line.startswith("  ") and not line.startswith("    ")],
                         [field for field, _, _ in cases])

    def test_values_are_shown_in_the_accounts_form_so_they_can_be_compared_by_eye(self):
        self.in_account("filament", PLA, compatible_printers='"P1S 0.4 HF"')
        self.in_git("filament", PLA, compatible_printers='"P1S 0.4 HF"')
        self.remote.orca_file("filament", PLA, {"compatible_printers": ["P1S 0.4 HF", 'P1S "0.6"; HF']})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "filament 'PLA Matte - 0.4 HF'\n"
            "  compatible_printers\n"
            '    account: "P1S 0.4 HF"\n'
            '    orca-gui: "P1S 0.4 HF";"P1S \\"0.6\\"; HF"\n'
            '    presets/current: "P1S 0.4 HF"\n'), ""))

    def test_a_field_one_place_lacks_is_shown_as_not_set_there(self):
        self.in_account("filament", PLA, fan_max_speed="60")
        self.in_git("filament", PLA, fan_max_speed="60")
        self.remote.orca_file("filament", PLA, {"filament_cost": ["200"]})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "filament 'PLA Matte - 0.4 HF'\n"
            "  fan_max_speed\n"
            "    account: 60\n"
            "    orca-gui: not set\n"
            "    presets/current: 60\n"
            "  filament_cost\n"
            "    account: not set\n"
            "    orca-gui: 200\n"
            "    presets/current: not set\n"), ""))

    def test_an_empty_text_is_shown_apart_from_a_field_that_is_not_set(self):
        self.in_account("process", PROCESS, brim_type="", filename_format="")
        self.in_git("process", PROCESS, brim_type="", filename_format="")
        self.remote.orca_file("process", PROCESS, {"filename_format": "{input_filename_base}.gcode"})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "process 'main - 0.4 nozzle'\n"
            "  brim_type\n"
            '    account: ""\n'
            "    orca-gui: not set\n"
            '    presets/current: ""\n'
            "  filename_format\n"
            '    account: ""\n'
            "    orca-gui: {input_filename_base}.gcode\n"
            '    presets/current: ""\n'), ""))

    def test_different_values_that_would_look_the_same_are_shown_with_what_sets_them_apart(self):
        cases = [  # the account's text, orca-gui's file, how each is shown
            ("an empty text and a list of one empty text", "", [""],
             '""', '"" (a list of one empty text)'),
            ("the same the other way round", '""', [],
             '"" (a list of one empty text)', '""'),
            ("a space at the end", "G28", "G28 ", "G28", "G28  (4 characters)"),
            ("a space at the start", " G28", "G28", " G28 (4 characters)", "G28"),
            ("only spaces", "  ", "", "   (2 characters)", '""'),
        ]
        for label, text, value, account_shown, orca_shown in cases:
            with self.subTest(label):
                self.setUp()
                self.everywhere("printer", PRINTER, {"machine_pause_gcode": text}, {"machine_pause_gcode": value})

                self.assertEqual(self.run_tool("status"), (1, (
                    f"{HEADLINE} 1 of 1\n"
                    "\n"
                    "printer 'P1S - 0.4 HF'\n"
                    "  machine_pause_gcode\n"
                    f"    account: {account_shown}\n"
                    f"    orca-gui: {orca_shown}\n"
                    f"    presets/current: {account_shown}\n"), ""))

    def test_a_list_of_named_choices_is_shown_with_commas_like_the_accounts(self):
        self.everywhere("printer", PRINTER, {"nozzle_type": "brass,brass"}, {"nozzle_type": ["brass", "hardened_steel"]})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "printer 'P1S - 0.4 HF'\n"
            "  nozzle_type\n"
            "    account: brass,brass\n"
            "    orca-gui: brass,hardened_steel\n"
            "    presets/current: brass,brass\n"), ""))

    def test_another_filament_id_is_a_difference(self):
        self.everywhere("filament", PLA, {"filament_id": "P1111111"}, {"filament_id": "P2222222"})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "filament 'PLA Matte - 0.4 HF'\n"
            "  filament_id\n"
            "    account: P1111111\n"
            "    orca-gui: P2222222\n"
            "    presets/current: P1111111\n"), ""))

    def test_text_of_several_lines_shows_only_the_lines_that_differ(self):
        self.in_account("printer", PRINTER, machine_start_gcode="G28\\nM104 S75\\nG92 E0")
        self.in_git("printer", PRINTER, machine_start_gcode="G28\\nM104 S75\\nG92 E0\\nM400")
        self.remote.orca_file("printer", PRINTER, {"machine_start_gcode": "G28\nM104 S80\nG92 E0"})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "printer 'P1S - 0.4 HF'\n"
            "  machine_start_gcode, orca-gui against the account\n"
            "    -M104 S75\n"
            "    +M104 S80\n"
            "  machine_start_gcode, presets/current against the account\n"
            "    +M400\n"), ""))

    def test_text_of_several_lines_that_one_place_lacks_is_shown_by_its_length(self):
        self.in_account("printer", PRINTER, machine_end_gcode="M400\\nG92 E0\\nM84")
        self.in_git("printer", PRINTER, machine_end_gcode="M400\\nG92 E0\\nM84")
        self.remote.orca_file("printer", PRINTER, {})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "printer 'P1S - 0.4 HF'\n"
            "  machine_end_gcode\n"
            "    account: 3 lines\n"
            "    orca-gui: not set\n"
            "    presets/current: 3 lines\n"), ""))

    def test_text_of_several_lines_that_one_place_lacks_still_shows_how_the_others_differ(self):
        self.in_git("printer", PRINTER, machine_end_gcode="M400\\nG92 E0")
        self.in_account("printer", PRINTER)
        self.remote.orca_file("printer", PRINTER, {"machine_end_gcode": "M400\nG92 E0\nM84"})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "printer 'P1S - 0.4 HF'\n"
            "  machine_end_gcode\n"
            "    account: not set\n"
            "    orca-gui: 3 lines\n"
            "    presets/current: 2 lines\n"
            "  machine_end_gcode, presets/current against orca-gui\n"
            "    -M84\n"), ""))

    def test_a_preset_missing_in_one_or_two_places_is_named_with_where_it_is_missing(self):
        cases = [
            ("only the account", (True, False, False), "  missing in orca-gui\n  missing in presets/current\n"),
            ("only orca-gui", (False, True, False), "  missing in the account\n  missing in presets/current\n"),
            ("only git", (False, False, True), "  missing in the account\n  missing in orca-gui\n"),
            ("not the account", (False, True, True), "  missing in the account\n"),
            ("not orca-gui", (True, False, True), "  missing in orca-gui\n"),
            ("not git", (True, True, False), "  missing in presets/current\n"),
        ]
        for label, (account, orca, git), expected in cases:
            with self.subTest(label):
                self.setUp()
                self.pla_everywhere()
                if account:
                    self.in_account("process", PROCESS, top_shell_layers="4")
                if orca:
                    self.remote.orca_file("process", PROCESS, {"top_shell_layers": "4"})
                if git:
                    self.in_git("process", PROCESS, top_shell_layers="4")

                self.assertEqual(self.run_tool("status"),
                                 (1, f"{HEADLINE} 1 of 2\n\nprocess 'main - 0.4 nozzle'\n{expected}", ""))

    def test_a_preset_missing_in_one_place_is_still_compared_between_the_other_two(self):
        self.remote.orca_file("process", PROCESS, {"top_shell_layers": "5"})
        self.in_git("process", PROCESS, top_shell_layers="4")

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "process 'main - 0.4 nozzle'\n"
            "  missing in the account\n"
            "  top_shell_layers\n"
            "    orca-gui: 5\n"
            "    presets/current: 4\n"), ""))

    def test_a_repo_without_presets_current_misses_every_preset(self):
        self.in_account("filament", PLA, nozzle_temperature="220,220")
        self.remote.orca_file("filament", PLA, {"nozzle_temperature": ["220", "220"]})
        shutil.rmtree(self.repo / "presets")

        self.assertEqual(self.run_tool("status"), (
            1, f"{HEADLINE} 1 of 1\n\nfilament 'PLA Matte - 0.4 HF'\n  missing in presets/current\n", ""))

    def test_printers_come_first_then_filaments_then_processes_each_by_name(self):
        for kind, name in [("process", "a"), ("filament", "c"), ("filament", "b"), ("printer", "z")]:
            self.in_account(kind, name)

        code, out, _ = self.run_tool("status")

        self.assertEqual(code, 1)
        self.assertEqual([line for line in out.splitlines()[1:] if line and not line.startswith(" ")],
                         ["printer 'z'", "filament 'b'", "filament 'c'", "process 'a'"])

    def test_a_filament_and_a_process_with_the_same_name_are_two_presets(self):
        self.everywhere("filament", "Fine", {"filament_cost": "200"}, {"filament_cost": ["200"]})
        self.everywhere("process", "Fine", {"layer_height": "0.12"}, {"layer_height": "0.12"})

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 2\n", ""))

    def test_a_name_that_no_file_can_have_is_matched_with_its_file_in_git(self):
        self.in_account("filament", "PETG 0.4/0.6", nozzle_temperature="250")
        self.in_git("filament", "PETG 0.4_0.6", nozzle_temperature="250", name="PETG 0.4/0.6")

        self.assertEqual(self.run_tool("status"), (
            1, f"{HEADLINE} 1 of 1\n\nfilament 'PETG 0.4/0.6'\n  missing in orca-gui\n", ""))


PETG = "Bambu PETG HF - 0.4 HF nozzle"
PETG_PARENT = "Bambu PETG HF @BBL X1C"
TWO_NOZZLES = ["Direct Drive Standard", "Direct Drive High Flow"]
UNKNOWN_VALUES = "Built-in values that are unknown, so a value that is not set may be the same:"
OTHER_VERSION = "Built-in values that may not be orca-gui's, since they were read from orca-slicer-api:"


class BuiltInPresetsTestCase(OrcaPresetsTestCase):
    """Starts with a few of Orca's built-in presets, in the shapes of the
    real ones: a chain of parents, with a template for a printer that has a
    standard and a high-flow nozzle."""

    def setUp(self):
        super().setUp()
        self.remote.install_built_in_presets()
        self.remote.built_in("filament", "fdm_filament_common", {
            "instantiation": "false", "filament_type": ["PLA"], "fan_max_speed": ["100"], "filament_vendor": ["Generic"],
            "filament_wipe": ["0"]}, subfolder="base")
        self.remote.built_in("filament", "Bambu PETG HF @base", {
            "instantiation": "false", "inherits": "fdm_filament_common", "filament_type": ["PETG"],
            "fan_max_speed": ["40"], "nozzle_temperature": ["245"], "filament_retraction_length": ["0.9"],
            "filament_start_gcode": ["; start\n{if true}M106 P3 S180"]})
        self.remote.built_in("filament", "fdm_filament_template_direct_dual", {
            "instantiation": "false", "filament_extruder_variant": TWO_NOZZLES, "filament_wipe": ["nil", "nil"],
            "filament_retraction_length": ["nil", "nil"]})
        self.remote.built_in("filament", PETG_PARENT, {
            "inherits": "Bambu PETG HF @base", "include": ["fdm_filament_template_direct_dual"],
            "filament_flow_ratio": ["0.95", "0.952"], "filament_retraction_length": ["nil", "0.4"],
            "compatible_printers": ["Bambu Lab X1 Carbon 0.4 nozzle", "Bambu Lab X1 0.4 nozzle"]})

    def petg(self, account=None, orca=None, git=None):
        """The preset with its own values in each place, and PETG_PARENT as
        its parent."""
        self.in_account("filament", PETG, **{"inherits": PETG_PARENT, **(account or {})})
        self.remote.orca_file("filament", PETG, {"inherits": PETG_PARENT, **(orca or {})})
        self.in_git("filament", PETG, **{"inherits": PETG_PARENT, **(git or {})})

    def assert_same(self):
        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def assert_differs(self, lines, then=""):
        self.assertEqual(self.run_tool("status"), (1, f"{HEADLINE} 1 of 1\n\nfilament '{PETG}'\n{lines}{then}", ""))


class StatusLeftOutValues(BuiltInPresetsTestCase):
    """A value a preset leaves out is the one it inherits."""

    def test_a_value_left_out_in_orca_gui_that_the_others_write_out_is_the_same_value(self):
        cases = [  # where the parent has it from, the field, the account's text
            ("the parent itself", "filament_retraction_length", "nil,0.4"),
            ("the parent's own parent", "filament_type", "PETG"),
            ("the first in the chain", "filament_vendor", "Generic"),
            ("a template the parent includes, over what it inherits", "filament_wipe", "nil,nil"),
            ("one value for every nozzle", "nozzle_temperature", "245,245"),
            ("no preset: an override of the printer's value is off", "filament_retract_lift_above", "nil,nil"),
            ("a list of texts", "compatible_printers", '"Bambu Lab X1 Carbon 0.4 nozzle";"Bambu Lab X1 0.4 nozzle"'),
            ("text of several lines", "filament_start_gcode", '"; start\\n{if true}M106 P3 S180"'),
        ]
        for label, field, text in cases:
            with self.subTest(label):
                self.setUp()
                self.petg(account={field: text}, git={field: text})

                self.assert_same()

    def test_it_does_not_matter_which_place_leaves_the_value_out(self):
        text, value = {"filament_retraction_length": "nil,0.4"}, {"filament_retraction_length": ["nil", "0.4"]}
        cases = [
            ("the account", {"orca": value, "git": text}),
            ("presets/current", {"account": text, "orca": value}),
            ("the account and presets/current", {"orca": value}),
            ("orca-gui and presets/current", {"account": text}),
        ]
        for label, places in cases:
            with self.subTest(label):
                self.setUp()
                self.petg(**places)

                self.assert_same()

    def test_values_that_printers_and_processes_leave_out_are_inherited_too(self):
        self.remote.built_in("printer", "Bambu Lab P1S 0.4 nozzle", {
            "printer_extruder_variant": TWO_NOZZLES, "retraction_length": ["0.8"], "machine_pause_gcode": "M400 U1"})
        self.remote.built_in("process", "0.20mm Standard @BBL X1C", {
            "print_extruder_variant": TWO_NOZZLES, "outer_wall_speed": ["200"], "seam_position": "aligned"})
        cases = [
            ("printer", PRINTER, "Bambu Lab P1S 0.4 nozzle",
             {"retraction_length": "0.8,0.8", "machine_pause_gcode": "M400 U1"}),
            ("process", PROCESS, "0.20mm Standard @BBL X1C",
             {"outer_wall_speed": "200,200", "seam_position": "aligned"}),
        ]
        for kind, name, parent, values in cases:
            self.everywhere(kind, name, {"inherits": parent, **values}, {"inherits": parent})

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 2\n", ""))

    def test_a_template_can_be_included_by_its_name_alone(self):
        self.remote.built_in("filament", "Bambu ABS @BBL X1C", {"include": "fdm_filament_template_direct_dual"})
        self.everywhere("filament", PETG, {"inherits": "Bambu ABS @BBL X1C", "filament_wipe": "nil,nil"},
                        {"inherits": "Bambu ABS @BBL X1C"})

        self.assert_same()

    def test_a_parent_in_orcas_filament_library_is_found_too(self):
        self.remote.built_in("filament", "Generic ABS @base", {"filament_type": ["ABS"]}, vendor="OrcaFilamentLibrary")
        self.remote.built_in("filament", "Generic ABS", {"inherits": "Generic ABS @base", "filament_z_hop": ["0.2"]},
                             vendor="OrcaFilamentLibrary")
        own = {"inherits": "Generic ABS", "filament_type": "ABS", "filament_z_hop": "0.2", "filament_wipe": "nil"}
        self.everywhere("filament", PETG, own, {"inherits": "Generic ABS"})

        self.assert_same()

    def test_a_bambu_preset_can_inherit_from_orcas_filament_library(self):
        self.remote.built_in("filament", "Panchroma @base", {"filament_type": ["PVA"]}, vendor="OrcaFilamentLibrary")
        self.remote.built_in("filament", "Panchroma @BBL X1C", {"inherits": "Panchroma @base"})
        self.everywhere("filament", PETG, {"inherits": "Panchroma @BBL X1C", "filament_type": "PVA"},
                        {"inherits": "Panchroma @BBL X1C"})

        self.assert_same()

    def test_a_value_unlike_the_inherited_one_is_a_difference_and_shows_what_the_left_out_one_amounts_to(self):
        self.petg(account={"filament_retraction_length": "nil,0.6", "filament_type": "PETG", "filament_wipe": "1,1"},
                  orca={"filament_wipe": ["1", "1"]},
                  git={"filament_retraction_length": "nil,0.4", "nozzle_temperature": "250,250"})

        self.assert_differs(
            "  filament_retraction_length\n"
            "    account: nil,0.6\n"
            "    orca-gui: not set (inherits nil,0.4)\n"
            "    presets/current: nil,0.4\n"
            "  filament_wipe\n"
            "    account: 1,1\n"
            "    orca-gui: 1,1\n"
            "    presets/current: not set (inherits nil,nil)\n"
            "  nozzle_temperature\n"
            "    account: not set (inherits 245)\n"
            "    orca-gui: not set (inherits 245)\n"
            "    presets/current: 250,250\n")

    def test_one_inherited_value_stands_for_as_many_values_as_the_parent_has_nozzles_and_no_more(self):
        text = {"nozzle_temperature": "245,245,245"}
        self.petg(account=text, git=text)

        self.assert_differs(
            "  nozzle_temperature\n"
            "    account: 245,245,245\n"
            "    orca-gui: not set (inherits 245)\n"
            "    presets/current: 245,245,245\n")

    def test_a_value_that_equals_the_inherited_one_only_in_part_is_a_difference(self):
        cases = [  # the field, the others' text, what orca-gui's left-out one is told as
            ("one nozzle unlike the value that stands for both", "nozzle_temperature", "245,250", "inherits 245"),
            ("no value for the second nozzle", "filament_flow_ratio", "0.95", "inherits 0.95,0.952"),
            ("an override off for the nozzle that has a value", "filament_retraction_length", "nil,nil",
             "inherits nil,0.4"),
            ("an override that no preset sets, on for one nozzle", "filament_retract_lift_above", "nil,0.2",
             "inherits nil"),
        ]
        for label, field, text, told in cases:
            with self.subTest(label):
                self.setUp()
                self.petg(account={field: text}, git={field: text})

                self.assert_differs(
                    f"  {field}\n"
                    f"    account: {text}\n"
                    f"    orca-gui: not set ({told})\n"
                    f"    presets/current: {text}\n")

    def test_a_value_that_orca_does_not_keep_per_nozzle_is_not_repeated_for_the_second_one(self):
        # Both nozzle types are for one extruder, and a second nozzle_diameter
        # is a second extruder. Orca repeats only the values in its lists
        # *_options_with_variant (PrintConfig.cpp).
        self.remote.built_in("printer", "Bambu Lab P1S 0.4 nozzle", {
            "printer_extruder_variant": TWO_NOZZLES, "nozzle_diameter": ["0.4"], "max_layer_height": ["0.28"]})
        parent = {"inherits": "Bambu Lab P1S 0.4 nozzle"}
        self.everywhere("printer", PRINTER, {**parent, "nozzle_diameter": "0.4,0.4", "max_layer_height": "0.28,0.28"},
                        parent)

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "printer 'P1S - 0.4 HF'\n"
            "  max_layer_height\n"
            "    account: 0.28,0.28\n"
            "    orca-gui: not set (inherits 0.28)\n"
            "    presets/current: 0.28,0.28\n"
            "  nozzle_diameter\n"
            "    account: 0.4,0.4\n"
            "    orca-gui: not set (inherits 0.4)\n"
            "    presets/current: 0.4,0.4\n"), ""))

    def test_a_file_of_orca_gui_without_the_list_of_nozzle_types_does_not_inherit_that_list(self):
        # Orca reads a file's values by the list in that file. Without one it
        # keeps the first value only, so 245,255 becomes 245 for both
        # (extend_default_config_length in Preset.cpp).
        text = {"filament_extruder_variant": '"Direct Drive Standard";"Direct Drive High Flow"',
                "nozzle_temperature": "245,255"}
        self.petg(account=text, orca={"nozzle_temperature": ["245", "255"]}, git=text)

        self.assert_differs(
            "  filament_extruder_variant\n"
            '    account: "Direct Drive Standard";"Direct Drive High Flow"\n'
            "    orca-gui: not set\n"
            '    presets/current: "Direct Drive Standard";"Direct Drive High Flow"\n')

    def test_the_nozzle_types_and_their_extruders_are_never_inherited(self):
        types = '"Direct Drive Standard";"Direct Drive High Flow"'
        cases = [  # the preset, the field, its text and its value in a file
            ("printer", PRINTER, "printer_extruder_variant", types, TWO_NOZZLES),
            ("printer", PRINTER, "printer_extruder_id", "1,1", ["1", "1"]),
            ("process", PROCESS, "print_extruder_variant", types, TWO_NOZZLES),
            ("process", PROCESS, "print_extruder_id", "1,1", ["1", "1"]),
        ]
        for kind, name, field, text, value in cases:
            with self.subTest(field):
                self.setUp()
                self.remote.built_in(kind, "The parent", {field: value})
                self.everywhere(kind, name, {"inherits": "The parent", field: text}, {"inherits": "The parent"})

                self.assertEqual(self.run_tool("status"), (1, (
                    f"{HEADLINE} 1 of 1\n"
                    "\n"
                    f"{kind} '{name}'\n"
                    f"  {field}\n"
                    f"    account: {text}\n"
                    "    orca-gui: not set\n"
                    f"    presets/current: {text}\n"), ""))

    def test_an_older_upload_without_the_list_of_nozzle_types_is_a_difference(self):
        text = {"filament_extruder_variant": '"Direct Drive Standard";"Direct Drive High Flow"'}
        self.petg(orca={"filament_extruder_variant": TWO_NOZZLES}, git=text)

        self.assert_differs(
            "  filament_extruder_variant\n"
            "    account: not set\n"
            '    orca-gui: "Direct Drive Standard";"Direct Drive High Flow"\n'
            '    presets/current: "Direct Drive Standard";"Direct Drive High Flow"\n')

    def test_text_of_several_lines_is_compared_line_by_line_with_the_inherited_text(self):
        text = {"filament_start_gcode": '"; start\\n{if true}M106 P3 S255"'}
        self.petg(account=text, git=text)

        self.assert_differs(
            "  filament_start_gcode\n"
            "    account: 2 lines\n"
            "    orca-gui: not set (inherits 2 lines)\n"
            "    presets/current: 2 lines\n"
            "  filament_start_gcode, orca-gui against the account\n"
            '    -{if true}M106 P3 S255"\n'
            '    +{if true}M106 P3 S180"\n')

    def test_an_override_switched_off_where_the_parent_has_a_value_is_a_difference(self):
        self.remote.built_in("filament", "Generic TPU", {"filament_z_hop": ["0.2"]})
        self.everywhere("filament", PETG, {"inherits": "Generic TPU", "filament_z_hop": "nil"},
                        {"inherits": "Generic TPU"})

        self.assert_differs(
            "  filament_z_hop\n"
            "    account: nil\n"
            "    orca-gui: not set (inherits 0.2)\n"
            "    presets/current: nil\n")

    def test_another_parent_is_a_difference_and_each_place_inherits_from_its_own(self):
        self.remote.built_in("filament", "Generic PETG", {"filament_type": ["PETG"], "nozzle_temperature": ["230"]})
        self.petg(account={"nozzle_temperature": "245,245", "filament_type": "PETG"},
                  orca={"inherits": "Generic PETG"}, git={"filament_type": "PETG"})

        self.assert_differs(
            "  inherits\n"
            "    account: Bambu PETG HF @BBL X1C\n"
            "    orca-gui: Generic PETG\n"
            "    presets/current: Bambu PETG HF @BBL X1C\n"
            "  nozzle_temperature\n"
            "    account: 245,245\n"
            "    orca-gui: not set (inherits 230)\n"
            "    presets/current: not set (inherits 245,245)\n")

    def test_a_parent_named_in_some_places_only_is_a_difference(self):
        self.in_account("filament", PETG, inherits=PETG_PARENT)
        self.in_git("filament", PETG, inherits=PETG_PARENT)
        self.remote.orca_file("filament", PETG, {})

        self.assert_differs(
            "  inherits\n"
            "    account: Bambu PETG HF @BBL X1C\n"
            "    orca-gui: not set\n"
            "    presets/current: Bambu PETG HF @BBL X1C\n")

    def test_what_a_preset_says_of_itself_is_never_inherited(self):
        self.remote.built_in("filament", "Described", {"description": "Bambu's", "filament_settings_id": ["Described"]})
        own = {"inherits": "Described", "description": "Bambu's", "filament_settings_id": "Described"}
        self.everywhere("filament", PETG, own, {"inherits": "Described"})

        self.assert_differs(
            "  description\n"
            "    account: Bambu's\n"
            "    orca-gui: not set\n"
            "    presets/current: Bambu's\n"
            "  filament_settings_id\n"
            "    account: Described\n"
            "    orca-gui: not set\n"
            "    presets/current: Described\n")

    def test_a_preset_of_the_user_between_gives_its_values_first(self):
        self.everywhere("filament", "My PETG", {"inherits": PETG_PARENT, "nozzle_temperature": "255,255"},
                        {"inherits": PETG_PARENT, "nozzle_temperature": ["255", "255"]})
        self.everywhere("filament", PETG,
                        {"inherits": "My PETG", "nozzle_temperature": "255,255", "filament_type": "PETG"},
                        {"inherits": "My PETG"})

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 2\n", ""))

    def test_a_nil_in_a_preset_of_the_user_between_is_what_that_one_inherits(self):
        self.everywhere("filament", "My PETG", {"inherits": PETG_PARENT, "nozzle_temperature": "245,255"},
                        {"inherits": PETG_PARENT, "nozzle_temperature": ["nil", "255"]})
        self.everywhere("filament", PETG, {"inherits": "My PETG", "nozzle_temperature": "245,255"},
                        {"inherits": "My PETG"})

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 2\n", ""))

    def test_a_preset_of_the_user_between_counts_as_it_is_in_the_same_place(self):
        self.everywhere("filament", "My PETG", {"inherits": PETG_PARENT, "fan_max_speed": "60"},
                        {"inherits": PETG_PARENT, "fan_max_speed": ["80"]})
        self.everywhere("filament", PETG, {"inherits": "My PETG", "fan_max_speed": "60"}, {"inherits": "My PETG"})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 2 of 2\n"
            "\n"
            "filament 'Bambu PETG HF - 0.4 HF nozzle'\n"
            "  fan_max_speed\n"
            "    account: 60\n"
            "    orca-gui: not set (inherits 80)\n"
            "    presets/current: 60\n"
            "\n"
            "filament 'My PETG'\n"
            "  fan_max_speed\n"
            "    account: 60\n"
            "    orca-gui: 80\n"
            "    presets/current: 60\n"), ""))

    def test_a_preset_named_like_its_built_in_parent_inherits_from_that(self):
        self.everywhere("filament", PETG_PARENT, {"inherits": PETG_PARENT, "filament_type": "PETG"},
                        {"inherits": PETG_PARENT})

        self.assert_same()

    def test_nil_for_one_nozzle_in_orcas_file_is_the_inherited_value_for_that_nozzle(self):
        cases = [  # the field, orca-gui's file, the account's text
            ("one inherited value for every nozzle", "nozzle_temperature", ["nil", "255"], "245,255"),
            ("an inherited value per nozzle", "filament_flow_ratio", ["0.97", "nil"], "0.97,0.952"),
        ]
        for label, field, value, text in cases:
            with self.subTest(label):
                self.setUp()
                self.petg(account={field: text}, orca={field: value}, git={field: text})

                self.assert_same()

    def test_a_different_value_beside_a_nil_is_shown_with_what_the_nil_amounts_to(self):
        text = {"nozzle_temperature": "245,250"}
        self.petg(account=text, orca={"nozzle_temperature": ["nil", "255"]}, git=text)

        self.assert_differs(
            "  nozzle_temperature\n"
            "    account: 245,250\n"
            "    orca-gui: 245,255 (saved as nil,255, where nil is the inherited value)\n"
            "    presets/current: 245,250\n")

    def test_nil_in_an_override_of_the_printers_value_is_a_value_of_its_own(self):
        text = {"filament_retraction_length": "nil,0.4"}
        self.petg(account=text, orca={"filament_retraction_length": ["nil", "nil"]}, git=text)

        self.assert_differs(
            "  filament_retraction_length\n"
            "    account: nil,0.4\n"
            "    orca-gui: nil,nil\n"
            "    presets/current: nil,0.4\n")

    def test_a_test_copy_shows_only_the_values_that_are_not_the_inherited_ones(self):
        copy = f"TEST 2026-12-22-1 {PETG}"
        self.petg()
        self.in_account("filament", copy, inherits=PETG_PARENT, filament_type="PETG", nozzle_temperature="250,250")
        self.remote.orca_file("filament", copy, {"inherits": PETG_PARENT})

        self.assertEqual(self.run_tool("status"), (0, (
            f"{HEADLINE} none of 1\n"
            "\n"
            "Test copies:\n"
            f"  filament '{copy}': account, orca-gui\n"
            "    nozzle_temperature\n"
            "      account: 250,250\n"
            "      orca-gui: not set (inherits 245)\n"), ""))

    def test_the_built_in_presets_are_read_at_once_and_nothing_is_changed(self):
        self.remote.orca_gui_is("running")
        for name in ("One", "Two"):
            self.everywhere("filament", name, {"inherits": PETG_PARENT, "filament_type": "PETG"},
                            {"inherits": PETG_PARENT})
        calls_for_the_places = 1 + 1 + 2  # orca-gui's files, the account's list, its two presets
        before = tree(self.remote.dir / "home"), tree(self.remote.slicer), tree(self.repo)

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 2\n", ""))

        self.assertEqual(len(self.remote.ssh_calls()), calls_for_the_places + 1)
        self.assertEqual({(call[0], call[-1]) for call in self.remote.docker_calls()}, {("cp", "-")})
        self.assertEqual((tree(self.remote.dir / "home"), tree(self.remote.slicer), tree(self.repo)), before)


class StatusUnknownBuiltInValues(BuiltInPresetsTestCase):
    """What a left-out value amounts to is never guessed: the difference is
    shown, with why the value is unknown."""

    def petg_without_a_type(self, parent=PETG_PARENT):
        self.everywhere("filament", PETG, {"inherits": parent, "filament_type": "PETG"}, {"inherits": parent})

    def assert_unknown(self, reason):
        self.assert_differs(
            "  filament_type\n"
            "    account: PETG\n"
            "    orca-gui: not set (inherits an unknown value)\n"
            "    presets/current: PETG\n",
            then=f"\n{UNKNOWN_VALUES}\n  {reason}\n")

    def test_a_parent_that_is_no_built_in_preset_is_named(self):
        self.petg_without_a_type(parent="Renamed @BBL X1C")

        self.assert_unknown("filament 'Renamed @BBL X1C': no built-in filament has that name")

    def test_a_broken_or_incomplete_chain_of_parents_is_named_with_what_is_wrong(self):
        def break_file(name):
            self.remote.built_in_path("filament", name).write_text('{"name": "cut o')

        def without(name):
            self.remote.built_in_path("filament", name).unlink()

        cases = [
            ("a broken parent", lambda: break_file(PETG_PARENT), f"the file of '{PETG_PARENT}' is not a JSON object"),
            ("a broken file further up", lambda: break_file("Bambu PETG HF @base"),
             "the file of 'Bambu PETG HF @base' is not a JSON object"),
            ("a missing parent further up", lambda: without("Bambu PETG HF @base"),
             "it needs 'Bambu PETG HF @base', which no built-in filament is called"),
            ("a missing template", lambda: without("fdm_filament_template_direct_dual"),
             "it needs 'fdm_filament_template_direct_dual', which no built-in filament is called"),
            ("a chain that goes round", lambda: self.remote.built_in(
                "filament", "Bambu PETG HF @base", {"inherits": PETG_PARENT}),
             f"'{PETG_PARENT}' inherits from itself"),
        ]
        for label, damage, reason in cases:
            with self.subTest(label):
                self.setUp()
                damage()
                self.petg_without_a_type()

                self.assert_unknown(f"filament '{PETG_PARENT}': {reason}")

    def test_a_broken_built_in_preset_that_no_preset_needs_does_not_matter(self):
        self.remote.built_in_path("filament", "Other").write_text("{")
        self.petg_without_a_type()

        self.assert_same()

    def test_built_in_presets_that_cannot_be_read_at_all_are_reported_once_with_the_reason(self):
        def no_container():
            shutil.rmtree(self.remote.slicer.parent)

        def no_presets():
            shutil.rmtree(self.remote.slicer / "bundled-profiles")

        cases = [
            ("no container", no_container, "Error response from daemon: No such container: orca-slicer-api"),
            ("another layout", no_presets, "Error response from daemon: Could not find the file "
                                           "/app/bundled-profiles/. in container orca-slicer-api"),
            ("docker refuses", lambda: self.remote.docker_fails("permission denied"), "permission denied"),
        ]
        for label, break_it, reason in cases:
            with self.subTest(label):
                self.setUp()
                break_it()
                self.petg_without_a_type()

                self.assert_unknown(f"could not read Orca's built-in presets: {reason}")

    def test_a_lost_connection_for_the_built_in_presets_still_shows_the_comparison(self):
        self.remote.answer_to_the_second_orca_gui_command_is_lost()
        self.petg_without_a_type()

        self.assert_unknown("could not ssh to printer-vm: Connection to printer-vm closed by remote host.")

    def test_a_value_that_no_built_in_preset_sets_is_orcas_own_default_which_is_unknown(self):
        self.everywhere("filament", PETG, {"inherits": PETG_PARENT, "filament_cost": "20"}, {"inherits": PETG_PARENT})

        self.assert_differs(
            "  filament_cost\n"
            "    account: 20\n"
            "    orca-gui: not set (inherits Orca's own default, which is unknown)\n"
            "    presets/current: 20\n")

    def test_a_nil_that_is_no_override_and_that_no_preset_sets_is_not_taken_for_off(self):
        self.petg(account={"filament_ramming_travel_time": "nil,nil"}, git={"filament_ramming_travel_time": "nil,nil"})

        self.assert_differs(
            "  filament_ramming_travel_time\n"
            "    account: nil,nil (nil inherits Orca's own default, which is unknown)\n"
            "    orca-gui: not set (inherits Orca's own default, which is unknown)\n"
            "    presets/current: nil,nil (nil inherits Orca's own default, which is unknown)\n")

    def test_a_preset_of_another_maker_is_not_taken_for_the_parent(self):
        self.remote.built_in("filament", "Prusament PETG", {"filament_type": ["PETG"]}, vendor="Prusa")
        self.petg_without_a_type(parent="Prusament PETG")

        self.assert_unknown("filament 'Prusament PETG': no built-in filament has that name")

    def test_a_value_of_a_preset_between_is_known_even_when_its_built_in_parent_is_not(self):
        self.everywhere("filament", "My PETG", {"inherits": "Gone", "filament_type": "PETG"},
                        {"inherits": "Gone", "filament_type": ["PETG"]})
        self.petg_without_a_type(parent="My PETG")

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 2\n", ""))

    def test_a_preset_between_that_inherits_from_none_leaves_the_rest_to_orcas_defaults(self):
        self.everywhere("filament", "My PETG", {"filament_type": "PETG"}, {"filament_type": ["PETG"]})
        self.everywhere("filament", PETG, {"inherits": "My PETG", "filament_type": "PETG", "filament_cost": "20"},
                        {"inherits": "My PETG"})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 2\n"
            "\n"
            f"filament '{PETG}'\n"
            "  filament_cost\n"
            "    account: 20\n"
            "    orca-gui: not set (inherits Orca's own default, which is unknown)\n"
            "    presets/current: 20\n"), ""))

    def test_an_override_is_not_taken_for_off_when_the_parent_is_unknown(self):
        self.everywhere("filament", PETG, {"inherits": "Gone", "filament_wipe": "nil"}, {"inherits": "Gone"})

        self.assert_differs(
            "  filament_wipe\n"
            "    account: nil\n"
            "    orca-gui: not set (inherits an unknown value)\n"
            "    presets/current: nil\n",
            then=f"\n{UNKNOWN_VALUES}\n  filament 'Gone': no built-in filament has that name\n")

    def test_two_presets_of_the_user_that_inherit_from_each_other_have_no_built_in_parent(self):
        self.everywhere("filament", "My PETG", {"inherits": PETG}, {"inherits": PETG})
        self.everywhere("filament", PETG, {"inherits": "My PETG", "filament_type": "PETG"}, {"inherits": "My PETG"})

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 2\n"
            "\n"
            f"filament '{PETG}'\n"
            "  filament_type\n"
            "    account: PETG\n"
            "    orca-gui: not set (inherits an unknown value)\n"
            "    presets/current: PETG\n"
            f"\n{UNKNOWN_VALUES}\n"
            f"  filament '{PETG}': no built-in filament has that name\n"), ""))

    def test_a_nil_whose_inherited_value_is_unknown_is_shown_as_it_is(self):
        text = {"inherits": "Gone", "nozzle_temperature": "245,255"}
        self.everywhere("filament", PETG, text, {"inherits": "Gone", "nozzle_temperature": ["nil", "255"]})

        self.assert_differs(
            "  nozzle_temperature\n"
            "    account: 245,255\n"
            "    orca-gui: nil,255 (nil inherits an unknown value)\n"
            "    presets/current: 245,255\n",
            then=f"\n{UNKNOWN_VALUES}\n  filament 'Gone': no built-in filament has that name\n")


class StatusBuiltInVersions(BuiltInPresetsTestCase):
    """The built-in values come from another Orca than orca-gui, so they
    hold only while both have the same version of them."""

    def setUp(self):
        super().setUp()
        self.system = self.remote.orca_user.parent / "system"
        self.packed = self.remote.slicer / "squashfs-root" / "resources" / "profiles"

    def assert_same_with_note(self, note):
        self.assertEqual(self.run_tool("status"),
                         (0, f"{HEADLINE} none of 1\n\n{OTHER_VERSION}\n  {note}\n", ""))

    def test_another_version_in_orca_gui_is_told_with_the_result(self):
        (self.system / "BBL.opc").write_bytes(b"ZCRO\x02\x00 a newer version")
        self.petg(account={"filament_type": "PETG"})

        self.assert_same_with_note("BBL: the two have different versions of it")

    def test_a_version_that_cannot_be_compared_is_told_with_the_reason(self):
        cases = [
            ("not in orca-gui", lambda: self.system, "orca-gui's BBL.opc: No such file or directory"),
            ("not in orca-slicer-api", lambda: self.packed,
             "Error response from daemon: Could not find the file /app/squashfs-root/resources/profiles/BBL.opc "
             "in container orca-slicer-api"),
        ]
        for label, folder, reason in cases:
            with self.subTest(label):
                self.setUp()
                (folder() / "BBL.opc").unlink()
                self.petg(account={"filament_type": "PETG"})

                self.assert_same_with_note(f"BBL: their versions could not be compared: {reason}")

    def test_a_version_file_that_docker_hands_over_as_a_link_is_told_and_the_values_still_compared(self):
        packed = self.packed / "BBL.opc"
        packed.rename(self.packed / "BBL-2.opc")
        packed.symlink_to("BBL-2.opc")
        self.petg(account={"filament_type": "PETG"})

        self.assert_same_with_note("BBL: their versions could not be compared: "
                                   "BBL.opc in orca-slicer-api is not one plain file")

    def test_the_library_a_bambu_preset_inherits_from_counts_too(self):
        self.remote.built_in("filament", "Panchroma @base", {"filament_type": ["PVA"]}, vendor="OrcaFilamentLibrary")
        self.remote.built_in("filament", "Panchroma @BBL X1C", {"inherits": "Panchroma @base"})
        (self.system / "OrcaFilamentLibrary.opc").write_bytes(b"another version")
        self.everywhere("filament", PETG, {"inherits": "Panchroma @BBL X1C", "filament_type": "PVA"},
                        {"inherits": "Panchroma @BBL X1C"})

        self.assert_same_with_note("OrcaFilamentLibrary: the two have different versions of it")

    def test_only_the_set_of_built_in_presets_that_was_used_counts(self):
        (self.system / "OrcaFilamentLibrary.opc").write_bytes(b"another version")
        self.petg(account={"filament_type": "PETG"})

        self.assert_same()

    def test_the_version_does_not_matter_when_no_built_in_value_was_needed(self):
        (self.system / "BBL.opc").write_bytes(b"another version")
        self.petg()

        self.assert_same()


class StatusWaitingForUpload(OrcaPresetsTestCase):
    def test_a_preset_orca_has_still_to_upload_is_listed_with_what_waits(self):
        cases = [
            ("changed", "update", "changed"),
            ("new", "create", "new"),
            ("a file Orca hasn't read yet", None, "new, not read by Orca yet"),
        ]
        for label, sync_info, expected in cases:
            with self.subTest(label):
                self.setUp()
                self.pla_everywhere(sync_info)

                self.assertEqual(self.run_tool("status"), (
                    0, f"{HEADLINE} none of 1\n\nWaiting for upload in orca-gui:\n"
                       f"  filament 'PLA Matte - 0.4 HF': {expected}\n", ""))

    def test_a_preset_without_an_account_id_waits_as_new_even_when_nothing_else_says_so(self):
        self.pla_everywhere()
        self.remote.orca_info("filament", PLA, sync_info="", setting_id="")

        self.assertEqual(self.run_tool("status"), (
            0, f"{HEADLINE} none of 1\n\nWaiting for upload in orca-gui:\n  filament 'PLA Matte - 0.4 HF': new\n", ""))

    def test_a_preset_whose_info_file_says_something_unusual_is_listed_by_what_orca_does_with_it(self):
        cases = [  # what the .info file holds, what waits
            ("an id the account doesn't use", {"setting_id": "PFUS1234"}, "new"),
            ("an id of another account", {"user_id": "00000000-5555-4666-8777-888888888888"}, "new"),
            ("a mark this tool doesn't know", {"sync_info": "hold"}, "marked 'hold'"),
        ]
        info = {"sync_info": "", "user_id": ORCA_ACCOUNT, "setting_id": "99999999-0000-4000-8000-000000000009"}
        for label, changed, expected in cases:
            with self.subTest(label):
                self.setUp()
                self.pla_everywhere()
                self.remote.orca_path("filament", PLA, ".info").write_text(
                    "".join(f"{key} = {value}\n" for key, value in {**info, **changed}.items()))

                self.assertEqual(self.run_tool("status"), (
                    0, f"{HEADLINE} none of 1\n\nWaiting for upload in orca-gui:\n"
                       f"  filament 'PLA Matte - 0.4 HF': {expected}\n", ""))

    def test_a_deletion_and_a_new_preset_of_the_same_name_are_both_listed(self):
        self.pla_everywhere(sync_info=None)
        self.remote.orca_info("filament", f"base/{PLA}", "delete")

        self.assertEqual(self.run_tool("status"), (
            0, f"{HEADLINE} none of 1\n\nWaiting for upload in orca-gui:\n"
               f"  filament 'PLA Matte - 0.4 HF': new, not read by Orca yet, deleted\n", ""))

    def test_a_deleted_preset_the_account_never_had_is_not_waiting(self):
        self.pla_everywhere()
        self.remote.orca_info("filament", "Never uploaded", setting_id="")

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))

    def test_a_preset_in_orcas_base_folder_waits_like_the_others(self):
        self.everywhere("filament", "Own filament", {"notes": "mine"}, {"notes": "mine"})
        for suffix in (".json", ".info"):
            self.remote.orca_path("filament", "Own filament", suffix).unlink()
        self.remote.orca_file("filament", "base/Own filament", {"notes": "mine"}, sync_info="update")

        self.assertEqual(self.run_tool("status"), (
            0, f"{HEADLINE} none of 1\n\nWaiting for upload in orca-gui:\n  filament 'Own filament': changed\n", ""))

    def test_a_preset_deleted_in_orca_but_not_yet_in_the_account_is_listed_as_deleted(self):
        self.in_account("filament", PLA, nozzle_temperature="220,220")
        self.in_git("filament", PLA, nozzle_temperature="220,220")
        self.remote.orca_info("filament", PLA, "delete")

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 1\n"
            "\n"
            "filament 'PLA Matte - 0.4 HF'\n"
            "  missing in orca-gui\n"
            "\n"
            "Waiting for upload in orca-gui:\n"
            "  filament 'PLA Matte - 0.4 HF': deleted\n"), ""))


class StatusJustDeleted(OrcaPresetsTestCase):
    """Bambuddy's list lags up to 5 minutes, so it can name a preset that is
    gone from the account; only asking for the preset itself shows it."""

    NOTE = "Just deleted from the account, though Bambuddy's list still names them (for up to 5 minutes):"

    def setUp(self):
        super().setUp()
        self.pla_everywhere()

    def deleted_but_listed(self, kind, name):
        self.in_account(kind, name, layer_height="0.2")
        setting_id = self.remote.listing[kind][-1]["setting_id"]
        self.remote.answer_with_file(f"{LIST}/{setting_id}", "error-404-profile.json", status=404)

    def test_a_preset_deleted_everywhere_is_named_and_the_others_are_compared(self):
        self.deleted_but_listed("process", PROCESS)

        self.assertEqual(self.run_tool("status"), (
            0, f"{HEADLINE} none of 1\n\n{self.NOTE}\n  process 'main - 0.4 nozzle'\n", ""))

    def test_a_preset_the_other_places_still_have_is_missing_in_the_account(self):
        self.deleted_but_listed("process", PROCESS)
        self.remote.orca_file("process", PROCESS, {"layer_height": "0.2"})
        self.in_git("process", PROCESS, layer_height="0.2")

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 1 of 2\n"
            "\n"
            "process 'main - 0.4 nozzle'\n"
            "  missing in the account\n"
            f"\n{self.NOTE}\n"
            "  process 'main - 0.4 nozzle'\n"), ""))

    def test_an_account_where_no_listed_preset_is_found_misses_every_preset(self):
        for entry in self.remote.listing["filament"]:
            self.remote.answer_with_file(f"{LIST}/{entry['setting_id']}", "error-404-profile.json", status=404)
        self.deleted_but_listed("process", PROCESS)
        self.in_git("process", PROCESS, layer_height="0.2")

        self.assertEqual(self.run_tool("status"), (1, (
            f"{HEADLINE} 2 of 2\n"
            "\n"
            "filament 'PLA Matte - 0.4 HF'\n"
            "  missing in the account\n"
            "\n"
            "process 'main - 0.4 nozzle'\n"
            "  missing in the account\n"
            "  missing in orca-gui\n"
            f"\n{self.NOTE}\n"
            "  filament 'PLA Matte - 0.4 HF'\n"
            "  process 'main - 0.4 nozzle'\n"), ""))

    def test_a_deleted_test_copy_is_named_and_no_longer_listed_as_one(self):
        self.deleted_but_listed("filament", f"TEST 2026-12-22-1 {PLA}")

        self.assertEqual(self.run_tool("status"), (
            0, f"{HEADLINE} none of 1\n\n{self.NOTE}\n  filament 'TEST 2026-12-22-1 PLA Matte - 0.4 HF'\n", ""))

    def test_a_deleted_preset_whose_name_the_account_has_again_is_there(self):
        self.deleted_but_listed("filament", PLA)

        self.assertEqual(self.run_tool("status"), (0, f"{HEADLINE} none of 1\n", ""))


class StatusTestCopies(OrcaPresetsTestCase):
    COPY = f"TEST 2026-12-22-1 {PLA}"

    def test_a_test_copy_is_listed_apart_with_where_it_is_and_is_no_difference(self):
        self.pla_everywhere()
        self.in_account("filament", self.COPY, nozzle_temperature="225,225")
        self.remote.orca_file("filament", self.COPY, {"nozzle_temperature": ["225", "225"]})
        self.remote.orca_file("printer", "TEST 2026-12-22-2 P1S - 0.4 HF", {}, sync_info=None)
        self.in_account("process", "TEST 2026-12-21-10 main - 0.4 nozzle")

        self.assertEqual(self.run_tool("status"), (0, (
            f"{HEADLINE} none of 1\n"
            "\n"
            "Test copies:\n"
            "  printer 'TEST 2026-12-22-2 P1S - 0.4 HF': orca-gui; waiting for upload: new, not read by Orca yet\n"
            "  filament 'TEST 2026-12-22-1 PLA Matte - 0.4 HF': account, orca-gui\n"
            "  process 'TEST 2026-12-21-10 main - 0.4 nozzle': account\n"), ""))

    def test_a_test_copy_that_differs_between_the_account_and_orca_gui_shows_its_values(self):
        self.pla_everywhere()
        self.in_account("filament", self.COPY, nozzle_temperature="220,220", fan_max_speed="60")
        self.remote.orca_file("filament", self.COPY, {"nozzle_temperature": ["225", "225"], "fan_max_speed": ["60"]},
                              sync_info="update")

        self.assertEqual(self.run_tool("status"), (0, (
            f"{HEADLINE} none of 1\n"
            "\n"
            "Test copies:\n"
            "  filament 'TEST 2026-12-22-1 PLA Matte - 0.4 HF': account, orca-gui; waiting for upload: changed\n"
            "    nozzle_temperature\n"
            "      account: 220,220\n"
            "      orca-gui: 225,225\n"), ""))

    def test_a_preset_with_a_name_that_only_resembles_a_test_copy_counts_as_a_real_one(self):
        self.in_account("filament", "TEST PLA")

        self.assertEqual(self.run_tool("status"), (
            1, f"{HEADLINE} 1 of 1\n\nfilament 'TEST PLA'\n  missing in orca-gui\n  missing in presets/current\n", ""))


class StatusSecrets(OrcaPresetsTestCase):
    def test_secret_looking_fields_are_named_as_not_compared_and_their_values_never_shown(self):
        self.everywhere("printer", PRINTER, {"z_hop": "0.4,0.4"}, {
            "z_hop": ["0.4", "0.4"], "printhost_apikey": "apikey-in-orca", "print_host": "192.0.2.50"})
        self.in_account("filament", PLA, access_code="code-in-account", nozzle_temperature="220")

        code, out, err = self.run_tool("status")

        self.assertEqual((code, out, err), (1, (
            f"{HEADLINE} 1 of 2\n"
            "\n"
            "filament 'PLA Matte - 0.4 HF'\n"
            "  missing in orca-gui\n"
            "  missing in presets/current\n"
            "\n"
            "Not compared, since they look like secrets:\n"
            "  printer 'P1S - 0.4 HF': print_host, printhost_apikey\n"
            "  filament 'PLA Matte - 0.4 HF': access_code\n"), ""))

    def test_nothing_but_preset_files_is_read_from_orcas_config_and_no_key_or_account_id_is_shown(self):
        self.pla_everywhere(sync_info="update")
        config = self.remote.orca_user.parent
        (config / "orca_refresh_token.sec").write_text("refresh-token-value")
        (config / "OrcaSlicer.conf").write_text('{"app": {"access": "conf-token-value"}}')
        (self.remote.orca_user / ORCA_ACCOUNT / "session.json").write_text('{"access": "session-token-value"}')

        code, out, err = self.run_tool("status")

        self.assertEqual((code, err), (0, ""))
        self.assertIn("filament 'PLA Matte - 0.4 HF': changed", out)
        for secret in ("refresh-token-value", "conf-token-value", "session-token-value", TEST_KEY):
            self.assertNotIn(secret, self.remote.ssh_output())
        for call in self.remote.ssh_calls():
            self.assertNotIn(TEST_KEY, " ".join(call))
        self.assertNotIn(ORCA_ACCOUNT, out)


class StatusThatCannotRead(OrcaPresetsTestCase):
    """What can't be read is never told as agreeing: exit code 2, and no
    comparison at all."""

    def setUp(self):
        super().setUp()
        self.pla_everywhere()

    def assert_not_compared(self, message, **clients):
        self.assertEqual(self.run_tool("status", **clients),
                         (2, "", f"orca-presets: {message}\nNothing was compared.\n"))

    def test_an_account_that_cannot_be_read_is_reported_with_the_reason(self):
        self.remote.answer(LIST, {"detail": "Orca Cloud is not connected — sign in first."}, status=401)

        self.assert_not_compared(f"Bambuddy refused GET {LIST} (HTTP 401): "
                                 "Orca Cloud is not connected — sign in first.")

    def test_one_unreadable_preset_in_the_account_stops_the_comparison(self):
        self.remote.list_with(**fixture("profiles-list.json"))
        self.remote.answer(f"{LIST}/{PRINTER_04_ID}", {"detail": "Orca Cloud did not answer"}, status=502)

        self.assert_not_compared(f"Bambuddy refused GET {LIST}/{PRINTER_04_ID} (HTTP 502): Orca Cloud did not answer")

    def test_an_account_whose_list_is_not_found_is_not_taken_for_an_empty_one(self):
        self.remote.answer(LIST, {"detail": "Not Found"}, status=404)

        self.assert_not_compared(f"Bambuddy refused GET {LIST} (HTTP 404): Not Found")

    def test_an_odd_answer_from_the_account_stops_the_comparison(self):
        self.remote.answer(LIST, {"filament": [], "printer": []})

        self.assert_not_compared(f"unexpected answer from Bambuddy for GET {LIST}: no list of process profiles")

    def test_ssh_failing_for_orca_guis_files_is_reported_with_ssh_own_message(self):
        self.remote.ssh_fails(255, "ssh: connect to host printer-vm port 22: Connection refused\n", only="orca-gui")

        self.assert_not_compared("could not ssh to printer-vm: ssh: connect to host printer-vm port 22: "
                                 "Connection refused")

    def test_a_host_that_does_not_answer_in_time_for_orca_guis_files_is_reported(self):
        self.remote.ssh_hangs(5, only="orca-gui")

        self.assert_not_compared("no answer from printer-vm within 0.5 s for orca-gui's presets",
                                 orca_gui=self.remote.orca_gui(timeout=0.5))

    def test_a_missing_ssh_program_is_reported(self):
        missing = self.tmp / "no-such-ssh"

        self.assert_not_compared(f"could not run {missing}: No such file or directory",
                                 orca_gui=orca_presets.SshOrcaGui(HOST, ssh_cmd=[str(missing)]))

    def test_a_host_without_orca_guis_folder_is_reported(self):
        shutil.rmtree(self.remote.orca_user)

        self.assert_not_compared("no folder ~/orca-gui/config/user on printer-vm")

    def test_an_orca_gui_that_is_not_signed_in_is_reported(self):
        shutil.rmtree(self.remote.orca_user / ORCA_ACCOUNT)

        self.assert_not_compared("orca-gui is not signed in to an Orca account: ~/orca-gui/config/user on "
                                 "printer-vm holds no account's folder")

    def test_two_account_folders_are_reported_since_either_could_be_the_right_one(self):
        self.remote.sign_in_orca("00000000-5555-4666-8777-888888888888")

        self.assert_not_compared("~/orca-gui/config/user on printer-vm holds 2 accounts' folders; "
                                 "remove the one that is no longer used")

    def test_a_broken_preset_file_in_orca_gui_is_reported_by_its_name(self):
        for label, content in [("cut off", '{"name": "Broken"'), ("empty", ""), ("not an object", '["Broken"]')]:
            with self.subTest(label):
                self.remote.orca_path("printer", "Broken").write_text(content)

                self.assert_not_compared("orca-gui's machine/Broken.json is not a JSON object")

    def test_a_broken_preset_file_in_orcas_base_folder_is_reported_by_its_name(self):
        self.remote.orca_path("printer", "base/Broken").write_text('{"name": "Broken"')

        self.assert_not_compared("orca-gui's machine/base/Broken.json is not a JSON object")

    def test_a_preset_file_in_orca_gui_that_is_not_utf_8_is_reported_by_its_name(self):
        self.remote.orca_path("printer", "Broken").write_bytes(b'{"name": "Broken", "printer_notes": "65 \xb0C"}')

        self.assert_not_compared("orca-gui's machine/Broken.json is not a JSON object")

    def test_two_presets_with_one_name_in_one_place_are_reported(self):
        def beside_the_base_folder():
            self.remote.orca_file("filament", f"base/{PLA}", {})

        def a_second_file_in_git():
            self.in_git("filament", "Copy of PLA", name=PLA)

        cases = [
            ("the account", lambda: self.in_account("filament", PLA), "the account"),
            ("orca-gui", beside_the_base_folder, "orca-gui"),
            ("git", a_second_file_in_git, "presets/current"),
        ]
        for label, add_second, place in cases:
            with self.subTest(label):
                self.setUp()
                add_second()

                self.assert_not_compared(f"{place} has two filament presets called 'PLA Matte - 0.4 HF'; "
                                         "remove one of them")

    def test_a_failing_command_on_the_host_is_reported_with_the_last_line_it_wrote(self):
        self.remote.host_python_is("printf 'Traceback:\\n  line 1\\nMemoryError\\n' >&2; exit 1")

        self.assert_not_compared("the command for orca-gui's presets on printer-vm failed (exit 1): MemoryError")

    def test_an_answer_from_the_host_that_is_not_a_json_object_is_reported(self):
        for answer in ("Welcome to printer-vm", "", "[]"):
            with self.subTest(answer):
                self.remote.host_python_is(f"echo '{answer}'")

                self.assert_not_compared("unexpected answer from printer-vm for orca-gui's presets")

    def test_an_unforeseen_error_does_not_pass_for_a_difference(self):
        class BrokenClient:
            def get(self, path):
                raise RuntimeError("nobody foresaw this")

        code, out, err = self.run_tool("status", client=BrokenClient())

        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("Traceback "), err)
        self.assertTrue(err.endswith("\norca-presets: unforeseen error: RuntimeError: nobody foresaw this\n"
                                     "Nothing was compared.\n"), err)

    def test_a_file_or_folder_of_orca_gui_that_may_not_be_read_is_reported(self):
        cases = [
            ("folder of all accounts", self.remote.orca_user, "config/user"),
            ("preset file", self.remote.orca_path("filament", PLA), f"filament/{PLA}.json"),
            ("info file", self.remote.orca_path("filament", PLA, ".info"), f"filament/{PLA}.info"),
            ("folder", self.remote.orca_path("filament", PLA).parent, "filament"),
        ]
        for label, path, shown in cases:
            with self.subTest(label):
                mode = path.stat().st_mode
                path.chmod(0)
                try:
                    self.assert_not_compared(f"could not read orca-gui's {shown}: Permission denied")
                finally:
                    path.chmod(mode)

    def test_a_broken_file_in_presets_current_is_reported_by_its_name(self):
        for label, content in [("cut off", '{"name": "Broken"'), ("not an object", '["Broken"]')]:
            with self.subTest(label):
                (self.current / "filament" / "Broken.json").write_text(content)

                self.assert_not_compared("presets/current/filament/Broken.json is not a JSON object")

    def test_a_file_or_folder_in_presets_current_that_cannot_be_read_is_reported(self):
        for shown in ("presets/current/filament", f"presets/current/filament/{PLA}.json"):
            with self.subTest(shown):
                path = self.repo / shown
                mode = path.stat().st_mode
                path.chmod(0)
                try:
                    self.assert_not_compared(f"could not read {shown}: Permission denied")
                finally:
                    path.chmod(mode)

    def test_a_file_in_presets_current_that_vanishes_while_reading_does_not_make_others_missing(self):
        # What a file removed between listing the folder and reading it looks like
        (self.current / "filament" / "Gone.json").symlink_to("nowhere")

        self.assert_not_compared("could not read presets/current/filament/Gone.json: No such file or directory")


class NewTestCase(OrcaPresetsTestCase):
    """The repo has a git history here, and orca-gui holds one filament."""

    SETTING = {"compatible_printers": ["P1S 0.4 HF"], "filament_flow_ratio": ["0.93", "0.93"],
               "filament_notes": ["Fan: 40->100\\nDry 4 h at 65 °C"], "filament_settings_id": [PLA],
               "inherits": "Generic PLA @BBL P1S"}

    def setUp(self):
        super().setUp()
        env = mock.patch.dict(os.environ, {
            "HOME": str(self.tmp), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
            "GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"})
        env.start()
        self.addCleanup(env.stop)
        self.git("init", "-q", "-b", "main")
        self.commit("Start")
        self.remote.orca_file("filament", PLA, self.SETTING)
        self.home = self.remote.dir / "home"

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def new_files(self, before):
        """The files on the host that weren't in before, after checking that
        those in it are all still there and unchanged."""
        after = tree(self.home)
        self.assertEqual({path: after.get(path) for path in before}, before)
        return {path: json.loads(content) for path, content in after.items() if path not in before}

    def assert_nothing_written(self, code, message, name=PLA, **clients):
        before = tree(self.home), tree(self.current)
        self.assertEqual(self.run_tool("new-test", name, **clients),
                         (code, "", f"orca-presets: {message}\nNothing was written.\n"))
        self.assertEqual((tree(self.home), tree(self.current)), before)


def orca_path_in_home(orca_type, name):
    return f"orca-gui/config/user/{ORCA_ACCOUNT}/{orca_type}/{name}.json"


class NewTest(NewTestCase):
    def test_a_filament_copy_holds_every_value_under_its_new_name_and_has_no_info_file(self):
        before = tree(self.home)

        result = self.run_tool("new-test", PLA)

        name = "TEST 2026-12-22-1 PLA Matte - 0.4 HF"
        self.assertEqual(result, (0, f"Wrote filament '{name}' to orca-gui. "
                                     "Orca uploads it to the account at its next start.\n", ""))
        self.assertEqual(self.new_files(before), {orca_path_in_home("filament", name): {
            "compatible_printers": ["P1S 0.4 HF"],
            "filament_flow_ratio": ["0.93", "0.93"],
            "filament_notes": ["Fan: 40->100\\nDry 4 h at 65 °C"],
            "filament_settings_id": [name],
            "from": "User",
            "inherits": "Generic PLA @BBL P1S",
            "name": name,
            "version": "2.8.0.16"}})

    def test_a_printer_and_a_process_copy_go_into_their_own_folder_with_their_own_name_field(self):
        cases = [
            ("printer", "machine", PRINTER, "printer_settings_id",
             {"inherits": "Bambu Lab P1S 0.4 nozzle", "machine_start_gcode": "G28\\nM104 S75"}),
            ("process", "process", PROCESS, "print_settings_id",
             {"inherits": "0.20mm Standard @BBL X1C", "layer_height": "0.2"}),
        ]
        for kind, orca_type, name, name_field, setting in cases:
            with self.subTest(kind):
                self.setUp()
                self.remote.orca_file(kind, name, {name_field: name, **setting})
                before = tree(self.home)

                code, _, err = self.run_tool("new-test", name)

                copy = f"TEST 2026-12-22-1 {name}"
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(self.new_files(before), {orca_path_in_home(orca_type, copy): {
                    "from": "User", "name": copy, "version": "2.8.0.16", name_field: copy, **setting}})

    def test_a_copy_of_a_preset_that_inherits_from_none_goes_into_orcas_base_folder(self):
        self.remote.orca_file("filament", "base/Own filament", {"filament_settings_id": ["Own filament"], "inherits": ""})
        before = tree(self.home)

        code, _, err = self.run_tool("new-test", "Own filament")

        copy = "TEST 2026-12-22-1 Own filament"
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.new_files(before), {orca_path_in_home("filament", f"base/{copy}"): {
            "filament_settings_id": [copy], "from": "User", "inherits": "", "name": copy, "version": "2.8.0.16"}})

    def test_secret_looking_fields_are_copied_on_the_host_but_never_shown(self):
        self.remote.orca_file("printer", PRINTER, {"printer_settings_id": PRINTER, "printhost_apikey": "apikey-in-orca"})
        before = tree(self.home)

        code, out, err = self.run_tool("new-test", PRINTER)

        self.assertEqual((code, err), (0, ""))
        self.assertEqual([content["printhost_apikey"] for content in self.new_files(before).values()],
                         ["apikey-in-orca"])
        self.assertNotIn("apikey-in-orca", out)

    def test_a_name_with_shell_characters_is_copied_and_runs_nothing(self):
        name = "It's 100% \"PLA\" & $(touch pwned); touch pwned"
        self.remote.orca_file("filament", name, {"filament_settings_id": [name], "inherits": "Generic PLA"})
        before = tree(self.home)

        code, _, err = self.run_tool("new-test", name)

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(list(self.new_files(before)), [orca_path_in_home("filament", f"TEST 2026-12-22-1 {name}")])

    def test_orca_gui_is_never_started_or_stopped(self):
        self.run_tool("new-test", PLA)

        self.assertEqual({call[0] for call in self.remote.docker_calls()}, {"inspect"})


class NewTestNumbers(NewTestCase):
    """A name deleted from the account can't be used for a new preset, so a
    number is used once a day for all presets together."""

    def assert_next_number(self, number):
        before = tree(self.home)
        code, _, err = self.run_tool("new-test", PLA)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(list(self.new_files(before)),
                         [orca_path_in_home("filament", f"TEST 2026-12-22-{number} {PLA}")])

    def test_a_second_copy_on_the_same_day_gets_the_next_number(self):
        self.run_tool("new-test", PLA)

        self.assert_next_number(2)

    def test_a_number_used_in_any_of_the_three_places_is_not_used_again(self):
        cases = [
            ("account", lambda: self.in_account("process", "TEST 2026-12-22-1 main")),
            ("orca-gui", lambda: self.remote.orca_file("printer", "TEST 2026-12-22-1 P1S", {})),
            ("orca-gui's base folder", lambda: self.remote.orca_file("filament", "base/TEST 2026-12-22-1 PLA", {})),
            ("a copy orca-gui has deleted but the account may still have",
             lambda: self.remote.orca_info("filament", "TEST 2026-12-22-1 PLA", "delete")),
            ("a commit message", lambda: self.commit("Raise the flow, seen on TEST 2026-12-22-1 PLA")),
            ("a line that was removed again", self.mention_and_remove),
            ("a file name", self.commit_a_copys_file),
            ("another branch", self.mention_on_another_branch),
            ("a line that only a merge brought in", self.mention_in_a_merge),
            ("a line in the settings log that isn't committed yet", self.mention_without_a_commit),
        ]
        for label, use_number_1 in cases:
            with self.subTest(label):
                self.setUp()
                use_number_1()

                self.assert_next_number(2)

    def mention_and_remove(self):
        log = self.repo / "SETTINGS-LOG.md"
        log.write_text("| flow | 0.95 -> 0.93 | TEST 2026-12-22-1 PLA |\n")
        self.commit("Log the flow")
        log.write_text("")
        self.commit("Clean the log")

    def commit_a_copys_file(self):
        self.in_git("filament", "TEST 2026-12-22-1 PLA", name="PLA")
        self.commit("Keep a copy")

    def mention_on_another_branch(self):
        self.git("checkout", "-q", "-b", "other")
        self.commit("Seen on TEST 2026-12-22-1 PLA")
        self.git("checkout", "-q", "main")

    def mention_in_a_merge(self):
        self.git("checkout", "-q", "-b", "other")
        self.commit("On the other branch")
        self.git("checkout", "-q", "main")
        self.commit("On main")
        self.git("merge", "-q", "--no-commit", "--no-ff", "other")
        (self.repo / "SETTINGS-LOG.md").write_text("| flow | 0.95 -> 0.93 | TEST 2026-12-22-1 PLA |\n")
        self.commit("Merge the other branch")
        (self.repo / "SETTINGS-LOG.md").write_text("")  # so that only the merge still has it

    def mention_without_a_commit(self):
        (self.repo / "SETTINGS-LOG.md").write_text("| flow | 0.95 -> 0.93 | TEST 2026-12-22-1 PLA |\n")

    def test_the_first_free_number_is_used_whatever_the_order_of_the_used_ones(self):
        cases = [
            ("one in each place", ["TEST 2026-12-22-1 a"], ["TEST 2026-12-22-2 b"], "TEST 2026-12-22-3 c", 4),
            ("a gap", ["TEST 2026-12-22-1 a", "TEST 2026-12-22-3 b"], [], "Nothing", 2),
            ("past nine", [f"TEST 2026-12-22-{n} a" for n in range(1, 11)], [], "Nothing", 11),
            ("only ten used", ["TEST 2026-12-22-10 a"], ["TEST 2026-12-22-10 b"], "TEST 2026-12-22-10 c", 1),
            ("another day", ["TEST 2026-12-21-1 a"], ["TEST 2026-12-21-1 b"], "TEST 2026-12-21-1 c", 1),
        ]
        for label, in_account, in_orca, commit_message, expected in cases:
            with self.subTest(label):
                self.setUp()
                for name in in_account:
                    self.in_account("process", name)
                for name in in_orca:
                    self.remote.orca_file("process", name, {})
                self.commit(commit_message)

                self.assert_next_number(expected)


class NewTestRefusals(NewTestCase):
    def test_it_refuses_while_orca_gui_runs(self):
        for state in ("running", "paused", "restarting"):
            with self.subTest(state):
                self.remote.orca_gui_is(state)

                self.assert_nothing_written(1, RUNNING)

    def test_it_refuses_a_preset_that_orca_gui_does_not_have(self):
        self.in_account("filament", "Only in the account")
        self.remote.orca_file("filament", "Made before the sign-in", {}, folder="default")
        for name in ("No such preset", "pla matte - 0.4 hf", "Only in the account", "Made before the sign-in",
                     "../../default/filament/Made before the sign-in", ""):
            with self.subTest(name):
                self.assert_nothing_written(1, f"orca-gui has no preset {name!r}", name=name)

    def test_it_refuses_when_orca_gui_starts_after_its_files_were_read(self):
        self.remote.orca_gui_starts_after_the_next_command()

        self.assert_nothing_written(1, RUNNING)

    def test_it_refuses_a_test_copy(self):
        name = f"TEST 2026-12-21-1 {PLA}"
        self.remote.orca_file("filament", name, self.SETTING)

        self.assert_nothing_written(1, f"{name!r} is a test copy itself; give the preset it was made from", name=name)

    def test_it_refuses_a_preset_without_a_version(self):
        file = self.remote.orca_path("filament", PLA)
        file.write_text(json.dumps({"from": "User", "name": PLA, **self.SETTING}))

        self.assert_nothing_written(1, "orca-gui's filament 'PLA Matte - 0.4 HF' has no version, and Orca refuses "
                                       "a preset without one")

    def test_it_refuses_a_name_that_two_types_of_preset_share(self):
        self.remote.orca_file("process", PLA, {})

        self.assert_nothing_written(1, "orca-gui has a filament and a process called 'PLA Matte - 0.4 HF'; "
                                       "rename one of them")

    def test_a_preset_file_that_exists_is_never_written_over(self):
        name = f"TEST 2026-12-22-1 {PLA}"
        cases = [
            ("a preset", lambda: self.remote.orca_file("filament", name, {"filament_cost": ["200"]})),
            ("a preset Orca hasn't read yet",
             lambda: self.remote.orca_file("filament", name, {"filament_cost": ["200"]}, sync_info=None)),
            ("a deletion the account hasn't heard of", lambda: self.remote.orca_info("filament", name, "delete")),
        ]
        for label, put in cases:
            with self.subTest(label):
                self.setUp()
                put()
                before = tree(self.home)

                with self.assertRaises(orca_presets.NameTakenError) as caught:
                    self.remote.orca_gui().create("filament", name, {"name": name, "version": "2.8.0.16"})

                self.assertEqual(str(caught.exception), f"orca-gui already has a filament {name!r}")
                self.assertEqual(tree(self.home), before)


class CreatingAPresetFile(NewTestCase):
    """SshOrcaGui.create(), where what can go wrong during the write itself
    can be brought about."""

    NAME = f"TEST 2026-12-22-1 {PLA}"

    def create(self, **setting):
        self.remote.orca_gui().create("filament", self.NAME, {
            "inherits": "Generic PLA @BBL P1S", "name": self.NAME, "version": "2.8.0.16", **setting})

    def test_one_remote_command_checks_that_orca_gui_is_stopped_and_writes_the_file(self):
        before = tree(self.home)

        self.create()

        self.assertEqual(list(self.new_files(before)), [orca_path_in_home("filament", self.NAME)])
        self.assertEqual((len(self.remote.ssh_calls()), len(self.remote.docker_calls())), (1, 1))

    def test_a_first_preset_in_a_folder_orca_has_not_made_yet_gets_that_folder(self):
        shutil.rmtree(self.remote.orca_user / ORCA_ACCOUNT / "filament")
        before = tree(self.home)

        self.remote.orca_gui().create("filament", self.NAME, {"name": self.NAME, "version": "2.8.0.16"})

        self.assertEqual(self.new_files(before), {orca_path_in_home("filament", f"base/{self.NAME}"): {
            "name": self.NAME, "version": "2.8.0.16"}})

    def test_a_name_in_use_is_refused_whichever_of_orcas_two_folders_holds_it(self):
        cases = [  # where the name is, what the new preset inherits from
            ("in base", f"base/{self.NAME}", "Generic PLA @BBL P1S"),
            ("beside base", self.NAME, ""),
        ]
        for label, taken, inherits in cases:
            with self.subTest(label):
                self.setUp()
                self.remote.orca_file("filament", taken, {})
                before = tree(self.home)

                with self.assertRaises(orca_presets.NameTakenError):
                    self.create(inherits=inherits)

                self.assertEqual(tree(self.home), before)

    def test_a_name_that_would_be_a_path_is_refused(self):
        name = "../../default/filament/PLA"
        before = tree(self.home)

        with self.assertRaises(orca_presets.OrcaGuiError) as caught:
            self.remote.orca_gui().create("filament", name, {"name": name, "version": "2.8.0.16"})

        self.assertEqual(str(caught.exception), f"no preset can be called {name!r}, since its name is also its file's")
        self.assertEqual((tree(self.home), self.remote.ssh_calls()), (before, []))

    def test_nothing_is_written_when_orca_gui_runs_at_that_moment(self):
        self.remote.orca_gui_is("running")
        before = tree(self.home)

        with self.assertRaises(orca_presets.OrcaGuiRunningError) as caught:
            self.create()

        self.assertEqual(str(caught.exception), RUNNING)
        self.assertEqual(tree(self.home), before)

    def test_a_file_somebody_else_writes_at_that_moment_is_not_replaced(self):
        self.remote.file_appears_while_docker_answers(self.remote.orca_path("filament", self.NAME))

        with self.assertRaises(orca_presets.NameTakenError):
            self.create()

        self.assertEqual(self.remote.orca_path("filament", self.NAME).read_text(),
                         '{"name": "Written by somebody else"}\n')

    def test_a_write_that_is_cut_off_leaves_nothing_behind(self):
        cases = [
            ("the connection drops", self.remote.connection_drops_halfway_through_stdin,
             "could not ssh to printer-vm: Connection to printer-vm closed by remote host."),
            ("the disk is full", lambda: self.remote.writes_are_cut_off_at(4096),
             f"could not write orca-gui's filament/{self.NAME}.json: File too large"),
        ]
        for label, cut_off, message in cases:
            with self.subTest(label):
                self.remote.config.pop("ssh", None)
                cut_off()
                before = tree(self.home)

                with self.assertRaises(orca_presets.OrcaGuiError) as caught:
                    self.create(filament_start_gcode=["M400\\n" * 2000])

                self.assertEqual(str(caught.exception), message)
                self.assertEqual(tree(self.home), before)

    def test_a_write_without_a_usable_answer_leaves_open_whether_the_file_is_there(self):
        cases = [
            ("not JSON", "echo Welcome", "unexpected answer from printer-vm for a new preset in orca-gui"),
            ("the command failed", "echo MemoryError >&2; exit 1",
             "the command for a new preset in orca-gui on printer-vm failed (exit 1): MemoryError"),
        ]
        for label, python, message in cases:
            with self.subTest(label):
                self.remote.host_python_is(python)

                with self.assertRaises(orca_presets.UnclearWriteError) as caught:
                    self.create()

                self.assertEqual(str(caught.exception), message)

    def test_a_values_text_never_shows_on_a_command_line(self):
        before = tree(self.home)

        self.create(printhost_apikey="apikey-in-orca")

        self.assertEqual([content["printhost_apikey"] for content in self.new_files(before).values()],
                         ["apikey-in-orca"])
        self.assertNotIn("apikey-in-orca", " ".join(self.remote.ssh_calls()[0]))


class NewTestFailures(NewTestCase):
    """When a used number could be missed or the state isn't known, nothing
    is written: exit code 2."""

    def test_an_account_that_cannot_be_read_stops_it(self):
        self.remote.answer(LIST, "Bad Gateway", status=502)

        self.assert_nothing_written(2, f"Bambuddy refused GET {LIST} (HTTP 502): Bad Gateway")

    def test_an_orca_gui_that_is_not_signed_in_stops_it(self):
        shutil.rmtree(self.remote.orca_user / ORCA_ACCOUNT)

        self.assert_nothing_written(2, "orca-gui is not signed in to an Orca account: ~/orca-gui/config/user on "
                                       "printer-vm holds no account's folder")

    def test_ssh_failing_stops_it(self):
        self.remote.ssh_fails(255, "ssh: connect to host printer-vm port 22: Connection refused\n", only="orca-gui")

        self.assert_nothing_written(2, "could not ssh to printer-vm: ssh: connect to host printer-vm port 22: "
                                       "Connection refused")

    def test_not_knowing_whether_orca_gui_runs_stops_it(self):
        for stderr in ("Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?",
                       "error: no such object: orca-gui"):
            with self.subTest(stderr):
                self.remote.docker_fails(stderr + "\n")

                self.assert_nothing_written(2, f"could not tell whether orca-gui runs: {stderr}")

    def test_a_git_history_that_cannot_be_read_stops_it(self):
        (self.repo / ".git" / "refs" / "heads" / "main").write_text("not a commit\n")
        before = tree(self.home)

        code, out, err = self.run_tool("new-test", PLA)

        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith(f"orca-presets: could not read the git history of {self.repo}: "), err)
        self.assertTrue(err.endswith("\nNothing was written.\n"), err)
        self.assertEqual(tree(self.home), before)

    def test_a_settings_log_that_cannot_be_read_stops_it(self):
        log = self.repo / "SETTINGS-LOG.md"
        log.write_text(f"| flow | 0.95 -> 0.93 | TEST 2026-12-22-1 {PLA} |\n")
        log.chmod(0)

        self.assert_nothing_written(2, "could not read SETTINGS-LOG.md: Permission denied")

    def test_a_missing_git_program_stops_it(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.tmp)}):
            self.assert_nothing_written(2, "could not run git: No such file or directory")

    def test_two_presets_with_that_name_in_orca_gui_stop_it(self):
        self.remote.orca_file("filament", f"base/{PLA}", {})

        self.assert_nothing_written(2, "orca-gui has two filament presets called 'PLA Matte - 0.4 HF'; "
                                       "remove one of them")

    def test_a_name_somebody_else_takes_at_that_moment_is_refused(self):
        name = f"TEST 2026-12-22-1 {PLA}"
        self.remote.file_appears_while_docker_answers(self.remote.orca_path("filament", name))

        self.assertEqual(self.run_tool("new-test", PLA), (
            1, "", f"orca-presets: orca-gui already has a filament {name!r}\nNothing was written.\n"))

    def test_a_connection_lost_before_the_answer_to_the_write_says_the_copy_may_be_there(self):
        self.remote.answer_to_the_second_orca_gui_command_is_lost()
        before = tree(self.home)

        self.assertEqual(self.run_tool("new-test", PLA), (
            2, "", "orca-presets: could not ssh to printer-vm: Connection to printer-vm closed by remote host.\n"
                   "The copy may have been written all the same: see status.\n"))

        self.assertEqual(list(self.new_files(before)), [orca_path_in_home("filament", f"TEST 2026-12-22-1 {PLA}")])

    def test_an_unforeseen_error_does_not_pass_for_a_refusal(self):
        with mock.patch.object(orca_presets.SshOrcaGui, "create", side_effect=RuntimeError("nobody foresaw this")):
            code, out, err = self.run_tool("new-test", PLA)

        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("Traceback "), err)
        self.assertTrue(err.endswith("\norca-presets: unforeseen error: RuntimeError: nobody foresaw this\n"
                                     "The copy may have been written all the same: see status.\n"), err)

    def test_a_folder_that_may_not_be_written_is_reported(self):
        folder = self.remote.orca_path("filament", PLA).parent
        folder.chmod(0o555)
        self.addCleanup(folder.chmod, 0o755)

        self.assert_nothing_written(2, f"could not write orca-gui's filament/TEST 2026-12-22-1 {PLA}.json: "
                                       "Permission denied")


if __name__ == "__main__":
    unittest.main()
