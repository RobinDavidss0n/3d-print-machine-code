"""Spec of the pull-presets command.

The command runs against the ssh host described in scenario.py.
"""
import io
import json
import shutil
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import pull_presets
from tests.scenario import FILAMENT_06_ID, HOST, LIST, PRINTER_04_ID, TEST_KEY, Scenario, fixture, kprofiles_path, tree

RECORDED_FILES = {
    "printer/P1S - 0.4 HF.json",
    "printer/Bambu Lab P1S - 0.15.json",
    "filament/Generic PETG HF - 0.4 HF nozzle.json",
    "filament/Generic PETG HF - 0.6 & 0.8 HF nozzle.json",
    "process/main - 0.4 nozzle.json",
    "kprofiles/0.4/Bambu PETG HF.json",
    "kprofiles/0.4/Bambu PETG HF - 0.4 HF.json",
    "kprofiles/0.6/Bambu PETG HF - 0.6 HF nozzle.json",
    "kprofiles/0.8/Bambu PETG HF - 0.8 HF.json",
}


class PullTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.out = self.tmp / "presets"
        self.remote = Scenario(self.tmp)

    def run_pull(self, *options, client=None, out=None):
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = pull_presets.main(["--out", str(out or self.out), *options],
                                     client=client or self.remote.client())
        return code, stdout.getvalue(), stderr.getvalue()

    def read(self, relpath):
        return json.loads((self.out / relpath).read_text())

    def prefill(self):
        """A previous good pull plus a preset file the account doesn't hold;
        returns the folder's contents."""
        code, _, err = self.run_pull()
        self.assertEqual((code, err), (0, ""))
        (self.out / "filament" / "Old preset.json").write_text('{"name": "Old preset"}\n')
        return tree(self.out)


class WritingPresets(PullTestCase):
    def test_each_preset_and_k_profile_gets_its_own_file_in_its_type_folder(self):
        code, _, err = self.run_pull()

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(set(tree(self.out)), RECORDED_FILES)

    def test_a_printer_preset_file_holds_its_settings_without_sync_fields(self):
        self.run_pull()

        self.assertEqual(self.read("printer/P1S - 0.4 HF.json"), {
            "inherits": "Bambu Lab P1S 0.4 nozzle",
            "machine_start_gcode": ";===== machine: P1S ========================\\n"
                                   ";===== date: 20231107 =====================\\n"
                                   ";===== turn on the HB fan & MC board fan =================\\n"
                                   "M104 S75 ;set extruder temp to turn on the HB fan and prevent filament oozing from nozzle",
            "name": "P1S - 0.4 HF",
            "printer_notes": "steinwipe_before_abl\\nsteinwipe_after_tool_change",
            "printer_settings_id": "P1S - 0.4 HF",
            "retraction_length": "0.4,0.4",
            "retraction_speed": "45,45",
            "template_custom_gcode": ";BBS_P1_Template Custom G-code\\n"
                                     ";==========================================================\\n"
                                     ";----------------------LECKIESTEIN-------------------------\\n"
                                     ";==========================================================",
            "type": "printer",
            "z_hop": "0.2,0.2",
        })

    def test_a_filament_preset_file_holds_its_settings_without_sync_fields(self):
        self.run_pull()

        self.assertEqual(self.read("filament/Generic PETG HF - 0.4 HF nozzle.json"), {
            "compatible_printers": '"Bambu Lab X1 Carbon 0.4 nozzle";"Bambu Lab X1 Carbon 0.6 nozzle";'
                                   '"Bambu Lab X1 Carbon 0.8 nozzle";"Bambu Lab X1E 0.4 nozzle";'
                                   '"Bambu Lab X1E 0.6 nozzle";"Bambu Lab X1E 0.8 nozzle";'
                                   '"Bambu Lab P1S 0.8 nozzle";"Bambu Lab P1S 0.4 nozzle";'
                                   '"Bambu Lab P1S 0.6 nozzle";"Bambu Lab X1 0.4 nozzle";'
                                   '"Bambu Lab X1 0.6 nozzle";"Bambu Lab X1 0.8 nozzle"',
            "filament_flow_ratio": "0.97,0.97",
            "filament_max_volumetric_speed": "18,18",
            "filament_settings_id": '"Generic PETG HF - 0.4 HF nozzle"',
            "inherits": "Generic PETG HF @BBL X1C",
            "name": "Generic PETG HF - 0.4 HF nozzle",
            "nozzle_temperature": "250,250",
            "nozzle_temperature_initial_layer": "230,230",
            "pressure_advance": "0.045,0.045",
            "type": "filament",
        })

    def test_a_process_preset_file_holds_its_settings_without_sync_fields(self):
        self.run_pull()

        self.assertEqual(self.read("process/main - 0.4 nozzle.json"), {
            "inherits": "0.20mm Standard @BBL X1C",
            "name": "main - 0.4 nozzle",
            "print_settings_id": "main - 0.4 nozzle",
            "seam_position": "aligned_back",
            "sparse_infill_density": "10%",
            "sparse_infill_pattern": "gyroid",
            "top_shell_layers": "4",
            "type": "print",
        })

    def test_a_k_profile_file_holds_the_calibration_without_printer_slot_ids(self):
        self.run_pull()

        self.assertEqual(self.read("kprofiles/0.4/Bambu PETG HF - 0.4 HF.json"), {
            "ams_id": 0,
            "extruder_id": 0,
            "filament_id": "GFG02",
            "k_value": "0.03000",
            "n_coef": "1.000",
            "name": "Bambu PETG HF - 0.4 HF",
            "nozzle_diameter": "0.4",
            "nozzle_id": "HS00-0.4",
            "nozzle_pos": None,
            "tray_id": -1,
        })

    def test_files_are_json_with_sorted_keys_two_space_indent_and_a_final_newline(self):
        self.run_pull()

        self.assertEqual((self.out / "kprofiles/0.8/Bambu PETG HF - 0.8 HF.json").read_text(), (
            "{\n"
            '  "ams_id": 0,\n'
            '  "extruder_id": 0,\n'
            '  "filament_id": "GFG02",\n'
            '  "k_value": "0.02500",\n'
            '  "n_coef": "1.000",\n'
            '  "name": "Bambu PETG HF - 0.8 HF",\n'
            '  "nozzle_diameter": "0.8",\n'
            '  "nozzle_id": "HS00-0.8",\n'
            '  "nozzle_pos": null,\n'
            '  "tray_id": -1\n'
            "}\n"))

    def test_non_ascii_text_is_written_as_is(self):
        self.remote.add_preset("filament", "11111111-0000-0000-0000-000000000001", "PETG vit – 0.4",
                               {"name": "PETG vit – 0.4", "type": "filament", "filament_notes": "Torka 4 h i 65 °C"})

        self.run_pull()

        self.assertIn('"filament_notes": "Torka 4 h i 65 °C"',
                      (self.out / "filament/PETG vit – 0.4.json").read_text(encoding="utf-8"))

    def test_a_nozzle_size_without_k_profiles_gets_no_folder(self):
        self.run_pull()

        self.assertFalse((self.out / "kprofiles" / "0.2").exists())

    def test_k_profiles_with_the_same_name_on_two_nozzle_sizes_both_get_a_file(self):
        k06 = fixture("kprofiles-0.6.json")
        k06["profiles"][0]["name"] = "Bambu PETG HF"
        self.remote.answer(kprofiles_path("0.6"), k06)

        code, _, err = self.run_pull()

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.read("kprofiles/0.4/Bambu PETG HF.json")["k_value"], "0.02500")
        self.assertEqual(self.read("kprofiles/0.6/Bambu PETG HF.json")["nozzle_id"], "HS00-0.6")

    def test_volatile_ids_timestamps_and_version_stamps_are_left_out(self):
        self.remote.add_preset("printer", "22222222-0000-0000-0000-000000000002", "P1S stamped", {
            "name": "P1S stamped", "type": "printer", "inherits": "Bambu Lab P1S 0.4 nozzle",
            "base_id": "GM014", "version": "2.5.0.3", "setting_id": "PMUS123", "user_id": "998877",
            "updated_time": "1797521999", "update_time": "1797521999", "is_custom": "1",
            "z_hop": "0.4,0.4"})
        k04 = fixture("kprofiles-0.4.json")
        k04["profiles"][1]["nozzle_sn"] = "NZ0123456789"
        self.remote.answer(kprofiles_path("0.4"), k04)

        self.run_pull()

        self.assertEqual(self.read("printer/P1S stamped.json"), {
            "inherits": "Bambu Lab P1S 0.4 nozzle", "name": "P1S stamped", "type": "printer",
            "z_hop": "0.4,0.4"})
        self.assertNotIn("nozzle_sn", self.read("kprofiles/0.4/Bambu PETG HF - 0.4 HF.json"))

    def test_the_summary_says_how_many_files_of_each_kind_were_written(self):
        _, out, _ = self.run_pull()

        self.assertEqual(out, f"Wrote 9 files to {self.out}: 2 printer, 2 filament, 1 process, 4 K-profiles\n")

    def test_pulling_twice_with_the_same_answers_changes_nothing(self):
        self.run_pull()
        first = tree(self.out)

        code, _, _ = self.run_pull()

        self.assertEqual(code, 0)
        self.assertEqual(tree(self.out), first)


class SecretFields(PullTestCase):
    SECRETS = {
        "print_host": "192.168.1.50",
        "print_host_webui": "http://192.168.1.50/secret-ui",
        "printhost_apikey": "apikey-value-1",
        "printhost_user": "host-user-value",
        "printhost_password": "password-value-2",
        "printhost_authorization_type": "key",
        "access_code": "12345678",
        "cloud_token": "token-value-3",
        "mqtt_secret": "secret-value-4",
        "upload": {"api_key": "nested-key-value-5", "port": "80"},
    }

    def setUp(self):
        super().setUp()
        self.remote.add_preset("printer", "33333333-0000-0000-0000-000000000003", "P1S with host",
                               {"name": "P1S with host", "type": "printer", "z_hop": "0.4,0.4", **self.SECRETS})

    def test_secret_looking_fields_are_left_out_of_the_file(self):
        self.run_pull()

        self.assertEqual(self.read("printer/P1S with host.json"), {
            "name": "P1S with host", "type": "printer", "upload": {"port": "80"}, "z_hop": "0.4,0.4"})

    def test_the_output_names_the_fields_left_out_but_never_their_values(self):
        _, out, err = self.run_pull()

        self.assertIn("Left out secret-looking fields in printer/P1S with host.json: access_code, cloud_token, "
                      "mqtt_secret, print_host, print_host_webui, printhost_apikey, "
                      "printhost_authorization_type, printhost_password, printhost_user, upload.api_key\n", out)
        for value in ["192.168.1.50", "apikey-value-1", "host-user-value", "password-value-2",
                      "12345678", "token-value-3", "secret-value-4", "nested-key-value-5"]:
            self.assertNotIn(value, out + err)

    def test_the_api_key_never_leaves_the_bambuddy_host(self):
        _, out, err = self.run_pull()

        self.assertTrue(self.remote.ssh_calls())
        for call in self.remote.ssh_calls():
            self.assertNotIn(TEST_KEY, " ".join(call))
        self.assertNotIn(TEST_KEY, out + err)
        for content in tree(self.out).values():
            self.assertNotIn(TEST_KEY.encode(), content)


class RemovedPresets(PullTestCase):
    def remove_from_account(self, *setting_ids):
        self.remote.list_with(**{kind: [p for p in fixture("profiles-list.json")[kind]
                                        if p["setting_id"] not in setting_ids]
                                 for kind in ("printer", "filament", "process")})

    def test_a_preset_gone_from_the_account_stops_the_pull_and_nothing_changes(self):
        self.run_pull()
        before = tree(self.out)
        self.remove_from_account(FILAMENT_06_ID)
        self.remote.add_preset("printer", "88888888-0000-0000-0000-000000000008", "P1S new",
                               {"name": "P1S new", "type": "printer", "z_hop": "0.4,0.4"})

        code, out, err = self.run_pull()

        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "pull-presets: no longer in the Orca account: "
                              "filament 'Generic PETG HF - 0.6 & 0.8 HF nozzle'; for each one removed on purpose, "
                              "pass --allow-removed \"<name>\"\nNothing was written.\n")
        self.assertEqual(tree(self.out), before)

    def just_deleted(self, setting_id):
        """Gone from the account, but still in Bambuddy's list."""
        self.remote.answer_with_file(f"{LIST}/{setting_id}", "error-404-profile.json", status=404)

    def assert_stops_on_the_just_deleted_printer(self, before, *options):
        self.assertEqual(self.run_pull(*options), (1, "", (
            "pull-presets: no longer in the Orca account: printer 'P1S - 0.4 HF' (just deleted: Bambuddy's list "
            "still names it); for each one removed on purpose, pass --allow-removed \"<name>\"\n"
            "Nothing was written.\n")))
        self.assertEqual(tree(self.out), before)

    def test_a_preset_the_list_still_names_after_its_deletion_stops_the_pull_too(self):
        self.run_pull()
        before = tree(self.out)
        self.just_deleted(PRINTER_04_ID)
        self.remote.add_preset("printer", "88888888-0000-0000-0000-000000000008", "P1S new",
                               {"name": "P1S new", "type": "printer", "z_hop": "0.4,0.4"})

        self.assert_stops_on_the_just_deleted_printer(before)

    def test_a_just_deleted_preset_stops_the_pull_also_when_it_never_had_a_file(self):
        self.just_deleted(PRINTER_04_ID)

        self.assert_stops_on_the_just_deleted_printer({})

    def test_a_just_deleted_preset_that_is_allowed_by_name_has_its_file_removed_and_the_rest_stay(self):
        self.run_pull()
        self.just_deleted(PRINTER_04_ID)

        code, out, err = self.run_pull("--allow-removed", "P1S - 0.4 HF")

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(set(tree(self.out)), RECORDED_FILES - {"printer/P1S - 0.4 HF.json"})
        self.assertIn("Removed printer/P1S - 0.4 HF.json\n", out)

    def test_allowing_one_just_deleted_preset_does_not_allow_another(self):
        self.run_pull()
        before = tree(self.out)
        self.just_deleted(PRINTER_04_ID)
        self.just_deleted(FILAMENT_06_ID)

        self.assert_stops_on_the_just_deleted_printer(before, "--allow-removed", "Generic PETG HF - 0.6 & 0.8 HF nozzle")

    def test_an_account_where_no_listed_preset_is_found_stops_the_pull_and_names_them_all(self):
        self.run_pull()
        before = tree(self.out)
        for entries in self.remote.listing.values():
            for entry in entries:
                self.just_deleted(entry["setting_id"])

        gone = " (just deleted: Bambuddy's list still names it)"
        self.assertEqual(self.run_pull(), (1, "", (
            "pull-presets: no longer in the Orca account: "
            f"printer 'Bambu Lab P1S - 0.15'{gone}, printer 'P1S - 0.4 HF'{gone}, "
            f"filament 'Generic PETG HF - 0.4 HF nozzle'{gone}, "
            f"filament 'Generic PETG HF - 0.6 & 0.8 HF nozzle'{gone}, process 'main - 0.4 nozzle'{gone}; "
            "for each one removed on purpose, pass --allow-removed \"<name>\"\nNothing was written.\n")))
        self.assertEqual(tree(self.out), before)

    def test_a_just_deleted_preset_whose_name_the_account_has_again_is_not_missing(self):
        self.just_deleted(PRINTER_04_ID)
        self.remote.add_preset("printer", "88888888-0000-0000-0000-000000000008", "P1S - 0.4 HF",
                               {"name": "P1S - 0.4 HF", "type": "printer", "z_hop": "0.4,0.4"})

        code, _, err = self.run_pull()

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(self.read("printer/P1S - 0.4 HF.json"),
                         {"name": "P1S - 0.4 HF", "type": "printer", "z_hop": "0.4,0.4"})

    def test_an_account_that_answers_with_no_presets_at_all_stops_the_pull(self):
        self.run_pull()
        before = tree(self.out)
        self.remote.list_with(printer=[], filament=[], process=[])

        code, out, err = self.run_pull()

        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "pull-presets: no longer in the Orca account: "
                              "printer 'Bambu Lab P1S - 0.15', printer 'P1S - 0.4 HF', "
                              "filament 'Generic PETG HF - 0.4 HF nozzle', "
                              "filament 'Generic PETG HF - 0.6 & 0.8 HF nozzle', process 'main - 0.4 nozzle'; "
                              "for each one removed on purpose, "
                              "pass --allow-removed \"<name>\"\nNothing was written.\n")
        self.assertEqual(tree(self.out), before)

    def test_a_removed_preset_that_is_allowed_by_name_has_its_file_removed_and_the_rest_stay(self):
        self.run_pull()
        self.remove_from_account(FILAMENT_06_ID)

        code, out, err = self.run_pull("--allow-removed", "Generic PETG HF - 0.6 & 0.8 HF nozzle")

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(set(tree(self.out)),
                         RECORDED_FILES - {"filament/Generic PETG HF - 0.6 & 0.8 HF nozzle.json"})
        self.assertIn("Removed filament/Generic PETG HF - 0.6 & 0.8 HF nozzle.json\n", out)

    def test_allowing_one_removed_preset_still_stops_on_another_and_names_only_that_one(self):
        self.run_pull()
        before = tree(self.out)
        self.remove_from_account(FILAMENT_06_ID, PRINTER_04_ID)

        code, out, err = self.run_pull("--allow-removed", "Generic PETG HF - 0.6 & 0.8 HF nozzle")

        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "pull-presets: no longer in the Orca account: printer 'P1S - 0.4 HF'; "
                              "for each one removed on purpose, "
                              "pass --allow-removed \"<name>\"\nNothing was written.\n")
        self.assertEqual(tree(self.out), before)

    def test_several_removed_presets_can_be_allowed_at_once(self):
        self.run_pull()
        self.remove_from_account(FILAMENT_06_ID, PRINTER_04_ID)

        code, out, err = self.run_pull("--allow-removed", "Generic PETG HF - 0.6 & 0.8 HF nozzle",
                                       "--allow-removed", "P1S - 0.4 HF")

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(set(tree(self.out)), RECORDED_FILES - {
            "filament/Generic PETG HF - 0.6 & 0.8 HF nozzle.json", "printer/P1S - 0.4 HF.json"})
        self.assertIn("Removed printer/P1S - 0.4 HF.json\n"
                      "Removed filament/Generic PETG HF - 0.6 & 0.8 HF nozzle.json\n", out)

    def test_allowing_a_name_that_is_not_missing_changes_nothing(self):
        self.run_pull()
        before = tree(self.out)
        options = ["--allow-removed", "P1S - 0.4 HF", "--allow-removed", "Never existed"]

        code, _, err = self.run_pull(*options)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(tree(self.out), before)

        self.remove_from_account(FILAMENT_06_ID)
        code, _, err = self.run_pull(*options)
        self.assertEqual(code, 1)
        self.assertIn("no longer in the Orca account: filament 'Generic PETG HF - 0.6 & 0.8 HF nozzle';", err)
        self.assertEqual(tree(self.out), before)

    def test_allowing_a_name_that_two_types_share_covers_both(self):
        self.remote.add_preset("filament", "44444444-0000-0000-0000-000000000005", "Fine",
                               {"name": "Fine", "type": "filament"})
        self.remote.add_preset("process", "44444444-0000-0000-0000-000000000006", "Fine",
                               {"name": "Fine", "type": "print"})
        self.run_pull()
        self.remove_from_account("44444444-0000-0000-0000-000000000005", "44444444-0000-0000-0000-000000000006")

        code, _, err = self.run_pull()
        self.assertEqual(code, 1)
        self.assertIn("no longer in the Orca account: filament 'Fine', process 'Fine';", err)

        code, _, err = self.run_pull("--allow-removed", "Fine")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(set(tree(self.out)), RECORDED_FILES)

    def test_a_removed_preset_is_named_and_allowed_by_its_own_name_when_its_file_name_differs(self):
        self.remote.add_preset("filament", "44444444-0000-0000-0000-000000000004", "PETG 0.4/0.6",
                               {"name": "PETG 0.4/0.6", "type": "filament"})
        self.run_pull()
        self.assertTrue((self.out / "filament" / "PETG 0.4_0.6.json").exists())
        self.remote.list_with(filament=fixture("profiles-list.json")["filament"])

        code, _, err = self.run_pull()
        self.assertEqual(code, 1)
        self.assertIn("no longer in the Orca account: filament 'PETG 0.4/0.6';", err)

        code, _, err = self.run_pull("--allow-removed", "PETG 0.4/0.6")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(set(tree(self.out)), RECORDED_FILES)


    def test_a_file_without_a_readable_name_is_named_and_allowed_by_its_file_name(self):
        for label, content in [("cut off", '{"name": "PLA"'), ("no name", '{"type": "filament"}'),
                               ("a name that is not text", '{"name": 5}'), ("not UTF-8", b'{"name": "\xb0"}')]:
            with self.subTest(label):
                self.setUp()
                self.run_pull()
                file = self.out / "filament" / "Old preset.json"
                file.write_bytes(content if isinstance(content, bytes) else content.encode())
                before = tree(self.out)

                code, _, err = self.run_pull()
                self.assertEqual((code, err), (1, "pull-presets: no longer in the Orca account: filament 'Old preset'; "
                                                  "for each one removed on purpose, pass --allow-removed \"<name>\"\n"
                                                  "Nothing was written.\n"))
                self.assertEqual(tree(self.out), before)

                code, _, err = self.run_pull("--allow-removed", "Old preset")
                self.assertEqual((code, err), (0, ""))
                self.assertEqual(set(tree(self.out)), RECORDED_FILES)


class TestCopies(PullTestCase):
    """Test copies are named "TEST <date>-<n> <preset name>"."""

    def test_test_copies_are_left_out_of_the_files_and_named_in_the_summary(self):
        self.remote.add_preset("filament", "10000000-0000-0000-0000-000000000001",
                               "TEST 2026-12-22-12 Generic PETG HF - 0.4 HF nozzle",
                               {"name": "TEST 2026-12-22-12 Generic PETG HF - 0.4 HF nozzle", "type": "filament"})
        self.remote.add_preset("printer", "10000000-0000-0000-0000-000000000002", "TEST 2026-12-23-1 P1S - 0.4 HF",
                               {"name": "TEST 2026-12-23-1 P1S - 0.4 HF", "type": "printer"})

        code, out, err = self.run_pull()

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(set(tree(self.out)), RECORDED_FILES)
        self.assertEqual(out, f"Wrote 9 files to {self.out}: 2 printer, 2 filament, 1 process, 4 K-profiles\n"
                              "Left out test copy: printer 'TEST 2026-12-23-1 P1S - 0.4 HF'\n"
                              "Left out test copy: filament 'TEST 2026-12-22-12 Generic PETG HF - 0.4 HF nozzle'\n")

    def test_a_removed_test_copy_does_not_stop_the_pull(self):
        self.remote.add_preset("printer", "10000000-0000-0000-0000-000000000002", "TEST 2026-12-23-1 P1S - 0.4 HF",
                               {"name": "TEST 2026-12-23-1 P1S - 0.4 HF", "type": "printer"})
        self.run_pull()
        self.remote.list_with(printer=fixture("profiles-list.json")["printer"])

        code, out, err = self.run_pull()

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"Wrote 9 files to {self.out}: 2 printer, 2 filament, 1 process, 4 K-profiles\n")

    def test_a_test_copys_file_from_before_is_removed_and_named_without_allowing_it(self):
        self.run_pull()
        for name in ("TEST 2026-12-22-1 Generic PETG HF - 0.4 HF nozzle", "TEST 2026-12-22-2 PLA"):
            (self.out / "filament" / f"{name}.json").write_text(json.dumps({"name": name, "type": "filament"}))
        self.remote.add_preset("filament", "10000000-0000-0000-0000-000000000003", "TEST 2026-12-22-2 PLA",
                               {"name": "TEST 2026-12-22-2 PLA", "type": "filament"})

        code, out, err = self.run_pull()

        self.assertEqual((code, err), (0, ""))
        self.assertEqual(set(tree(self.out)), RECORDED_FILES)
        self.assertEqual(out, f"Wrote 9 files to {self.out}: 2 printer, 2 filament, 1 process, 4 K-profiles\n"
                              "Removed filament/TEST 2026-12-22-1 Generic PETG HF - 0.4 HF nozzle.json\n"
                              "Removed filament/TEST 2026-12-22-2 PLA.json\n"
                              "Left out test copy: filament 'TEST 2026-12-22-2 PLA'\n")

    def test_a_real_preset_with_a_name_that_only_resembles_a_test_copy_is_written(self):
        names = ["TEST PLA", "Test 2026-12-22-1 PLA", "TEST 2026-12-22 PLA", "TESTING 2026-12-22-1 PLA",
                 "My TEST 2026-12-22-1 PLA"]
        self.remote.list_with(filament=[], printer=[], process=[])
        for i, name in enumerate(names):
            self.remote.add_preset("filament", f"20000000-0000-0000-0000-00000000000{i}", name,
                                   {"name": name, "type": "filament"})

        code, out, err = self.run_pull()

        self.assertEqual((code, err), (0, ""))
        self.assertEqual({p.stem for p in (self.out / "filament").iterdir()}, set(names))
        self.assertNotIn("Left out test copy", out)


class StaleFiles(PullTestCase):
    def test_a_k_profile_gone_from_the_printer_has_its_file_and_empty_folder_removed(self):
        self.run_pull()
        self.remote.answer(kprofiles_path("0.8"), {"profiles": [], "nozzle_diameter": "0.8"})

        code, out, _ = self.run_pull()

        self.assertEqual(code, 0)
        self.assertFalse((self.out / "kprofiles" / "0.8").exists())
        self.assertIn("Removed kprofiles/0.8/Bambu PETG HF - 0.8 HF.json\n", out)

    def test_files_that_are_not_preset_files_are_left_alone(self):
        self.run_pull()
        (self.out / "filament" / "notes.txt").write_text("keep me")
        (self.out / "README.md").write_text("keep me too")
        (self.out / "elsewhere").mkdir()
        (self.out / "elsewhere" / "other.json").write_text("{}")
        self.remote.list_with(filament=[])

        self.run_pull("--allow-removed", "Generic PETG HF - 0.4 HF nozzle",
                      "--allow-removed", "Generic PETG HF - 0.6 & 0.8 HF nozzle")

        self.assertEqual((self.out / "filament" / "notes.txt").read_text(), "keep me")
        self.assertEqual((self.out / "README.md").read_text(), "keep me too")
        self.assertEqual((self.out / "elsewhere" / "other.json").read_text(), "{}")
        self.assertEqual([p.name for p in (self.out / "filament").iterdir()], ["notes.txt"])


class FileNames(PullTestCase):
    CASES = [
        ("slash", "PETG 0.4/0.6", "PETG 0.4_0.6.json"),
        ("characters Windows forbids", 'a\\b:c*d?e"f<g>h|i', "a_b_c_d_e_f_g_h_i.json"),
        ("control character", "tab\there", "tab_here.json"),
        ("leading and trailing spaces", "  PLA  ", "PLA.json"),
        ("trailing dot", "PLA.", "PLA.json"),
        ("leading dot", ".hidden", "_hidden.json"),
        ("only dots", "..", "_.json"),
        ("Windows device name", "CON", "CON_.json"),
        ("Windows device name with extension", "nul.backup", "nul.backup_.json"),
        ("ampersand and spaces are kept", "PETG & PLA - 0.4", "PETG & PLA - 0.4.json"),
    ]

    def test_names_with_characters_unsafe_for_file_names_get_safe_file_names(self):
        for label, name, expected in self.CASES:
            with self.subTest(label):
                self.setUp()
                self.remote.list_with(filament=[], printer=[], process=[])
                self.remote.add_preset("filament", "44444444-0000-0000-0000-000000000004", name,
                                       {"name": name, "type": "filament"})

                code, _, err = self.run_pull()

                self.assertEqual((code, err), (0, ""))
                self.assertEqual([p.name for p in (self.out / "filament").iterdir()], [expected])
                self.assertEqual(self.read(f"filament/{expected}")["name"], name)

    def test_two_names_that_map_to_the_same_file_stop_the_pull_and_nothing_changes(self):
        before = self.prefill()
        self.remote.add_preset("filament", "55555555-0000-0000-0000-000000000005", "PETG 0.4/0.6",
                               {"name": "PETG 0.4/0.6", "type": "filament"})
        self.remote.add_preset("filament", "66666666-0000-0000-0000-000000000006", "PETG 0.4:0.6",
                               {"name": "PETG 0.4:0.6", "type": "filament"})

        code, out, err = self.run_pull()

        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "pull-presets: 'PETG 0.4/0.6' and 'PETG 0.4:0.6' would both be written to "
                              "filament/PETG 0.4_0.6.json; rename one of them\nNothing was written.\n")
        self.assertEqual(tree(self.out), before)

    def test_names_that_differ_only_in_case_count_as_the_same_file(self):
        self.remote.add_preset("process", "77777777-0000-0000-0000-000000000007", "Main - 0.4 Nozzle",
                               {"name": "Main - 0.4 Nozzle", "type": "print"})

        code, _, err = self.run_pull()

        self.assertEqual(code, 1)
        self.assertEqual(err, "pull-presets: 'main - 0.4 nozzle' and 'Main - 0.4 Nozzle' would both be written to "
                              "process/main - 0.4 nozzle.json; rename one of them\nNothing was written.\n")


class MalformedAnswers(PullTestCase):
    CASES = [
        ("profile list is not JSON", LIST, "<html>502 Bad Gateway</html>",
         f"unexpected answer from Bambuddy for GET {LIST}: not JSON"),
        ("profile list is not an object", LIST, ["filament"],
         f"unexpected answer from Bambuddy for GET {LIST}: no list of printer profiles"),
        ("profile list lacks a type", LIST, {"filament": [], "printer": []},
         f"unexpected answer from Bambuddy for GET {LIST}: no list of process profiles"),
        ("profile entry without an id", LIST, {"filament": [{"name": "PETG"}], "printer": [], "process": []},
         f"unexpected answer from Bambuddy for GET {LIST}: a filament profile without a setting_id or name"),
        ("profile detail without settings", f"{LIST}/{PRINTER_04_ID}",
         {"setting_id": PRINTER_04_ID, "name": "P1S - 0.4 HF", "type": "printer"},
         f"unexpected answer from Bambuddy for GET {LIST}/{PRINTER_04_ID}: no settings in the answer"),
        ("profile detail with empty settings", f"{LIST}/{PRINTER_04_ID}",
         {"setting_id": PRINTER_04_ID, "name": "P1S - 0.4 HF", "type": "printer", "setting": {}},
         f"unexpected answer from Bambuddy for GET {LIST}/{PRINTER_04_ID}: no settings in the answer"),
        ("K-profile answer without a list", kprofiles_path("0.4"), {"nozzle_diameter": "0.4"},
         f"unexpected answer from Bambuddy for GET {kprofiles_path('0.4')}: no list of K-profiles"),
        ("K-profile without a name", kprofiles_path("0.4"),
         {"profiles": [{"k_value": "0.02", "nozzle_diameter": "0.4"}], "nozzle_diameter": "0.4"},
         f"unexpected answer from Bambuddy for GET {kprofiles_path('0.4')}: a K-profile without a name"),
    ]

    def test_a_malformed_answer_stops_the_pull_with_its_reason_and_nothing_changes(self):
        for label, path, body, message in self.CASES:
            with self.subTest(label):
                self.setUp()
                before = self.prefill()
                self.remote.answer(path, body)

                code, out, err = self.run_pull()

                self.assertEqual((code, out), (1, ""))
                self.assertEqual(err, f"pull-presets: {message}\nNothing was written.\n")
                self.assertEqual(tree(self.out), before)


class FailedFetches(PullTestCase):
    def assert_fails_without_changes(self, before, message, client=None):
        code, out, err = self.run_pull(client=client)
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, f"pull-presets: {message}\nNothing was written.\n")
        self.assertEqual(tree(self.out), before)

    def test_ssh_failing_to_connect_is_reported_with_ssh_own_message(self):
        before = self.prefill()
        self.remote.ssh_fails(255, "ssh: connect to host printer-vm port 22: Connection refused\n")

        self.assert_fails_without_changes(
            before, "could not ssh to printer-vm: ssh: connect to host printer-vm port 22: Connection refused")

    def test_bambuddy_not_running_is_reported_as_unreachable(self):
        before = self.prefill()
        self.remote.curl_fails(7, "curl: (7) Failed to connect to localhost port 8088 after 0 ms: "
                                  "Couldn't connect to server\n")

        self.assert_fails_without_changes(
            before, "could not reach Bambuddy at http://localhost:8088 on printer-vm: curl: (7) Failed to "
                    "connect to localhost port 8088 after 0 ms: Couldn't connect to server")

    def test_bambuddy_not_signed_in_to_orca_cloud_is_reported_with_its_reason(self):
        before = self.prefill()
        self.remote.answer(LIST, {"detail": "Orca Cloud is not connected — sign in first."}, status=401)

        self.assert_fails_without_changes(
            before, f"Bambuddy refused GET {LIST} (HTTP 401): Orca Cloud is not connected — sign in first.")

    def test_a_preset_that_cannot_be_read_is_reported_and_nothing_changes(self):
        before = self.prefill()
        self.remote.answer(f"{LIST}/{PRINTER_04_ID}", {"detail": "Orca Cloud did not answer"}, status=502)

        self.assert_fails_without_changes(
            before, f"Bambuddy refused GET {LIST}/{PRINTER_04_ID} (HTTP 502): Orca Cloud did not answer")

    def test_the_printer_being_offline_for_k_profiles_is_reported_and_nothing_changes(self):
        before = self.prefill()
        self.remote.answer(kprofiles_path("0.6"), {"detail": "Printer not connected"}, status=400)

        self.assert_fails_without_changes(
            before, f"Bambuddy refused GET {kprofiles_path('0.6')} (HTTP 400): Printer not connected")

    def test_an_error_answer_that_is_not_json_is_reported_as_given(self):
        before = self.prefill()
        self.remote.answer(LIST, "Bad Gateway", status=502)

        self.assert_fails_without_changes(before, f"Bambuddy refused GET {LIST} (HTTP 502): Bad Gateway")

    def test_a_missing_api_key_on_the_host_is_reported(self):
        before = self.prefill()
        self.remote.remove_api_key()

        calls_before = len(self.remote.curl_urls())

        self.assert_fails_without_changes(before, "no Bambuddy API key in ~/.config/bambuddy/api-key on printer-vm")
        self.assertEqual(len(self.remote.curl_urls()), calls_before)

    def test_a_host_that_does_not_answer_in_time_is_reported(self):
        before = self.prefill()
        self.remote.ssh_hangs(5)

        self.assert_fails_without_changes(
            before, f"no answer from printer-vm within 0.5 s for GET {LIST}", client=self.remote.client(timeout=0.5))

    def test_bambuddy_answering_too_slowly_is_reported(self):
        before = self.prefill()
        self.remote.curl_fails(28, "curl: (28) Operation timed out after 30001 milliseconds with 0 bytes received\n")

        self.assert_fails_without_changes(before, f"Bambuddy did not answer GET {LIST} within 30 s")

    def test_a_missing_ssh_program_is_reported(self):
        before = self.prefill()
        client = pull_presets.SshBambuddy(HOST, ssh_cmd=[str(self.tmp / "no-such-ssh")])

        self.assert_fails_without_changes(
            before, f"could not run {self.tmp / 'no-such-ssh'}: No such file or directory", client=client)

    def test_any_other_curl_failure_is_reported_with_its_exit_code(self):
        before = self.prefill()
        self.remote.curl_fails(6, "curl: (6) Could not resolve host: localhost\n")

        self.assert_fails_without_changes(
            before, f"GET {LIST} through printer-vm failed (exit 6): curl: (6) Could not resolve host: localhost")


class RemoteCommand(PullTestCase):
    def test_a_profile_id_with_shell_characters_is_sent_as_one_encoded_url_and_runs_nothing(self):
        evil = "x'; touch \"$HOME/pwned\"; echo '"
        self.remote.list_with(filament=[], printer=[], process=[])
        self.remote.add_preset("printer", evil, "Evil", {"name": "Evil", "type": "printer"})
        encoded = "x%27%3B%20touch%20%22%24HOME%2Fpwned%22%3B%20echo%20%27"

        code, _, err = self.run_pull()

        self.assertEqual((code, err), (0, ""))
        self.assertIn(f"http://localhost:8088{LIST}/{encoded}", self.remote.curl_urls())
        self.assertFalse((self.remote.dir / "home" / "pwned").exists())
        self.assertEqual(self.read("printer/Evil.json"), {"name": "Evil", "type": "printer"})


if __name__ == "__main__":
    unittest.main()
