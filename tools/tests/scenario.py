"""The ssh host as the tests see it: Bambuddy with its API key and answers,
orca-gui's files and container state, and ways for each to fail.

The commands run against a fake ssh that executes the real remote script
locally, with a fake curl answering from Bambuddy answers recorded on
2026-12-20 (fixtures/bambuddy, trimmed, account id replaced) and a fake
docker. Orca's own files are built here in the shapes OrcaSlicer 2.5.3
writes: values as text or lists of text, tab indent, and an .info file.
"""
import json
import sys
from pathlib import Path
from urllib.parse import quote

import orca_presets
import pull_presets

HERE = Path(__file__).resolve().parent
FIXTURES = HERE / "fixtures" / "bambuddy"
FAKE_SSH = HERE / "fakes" / "fake_ssh.py"
FAKE_CURL = HERE / "fakes" / "fake_curl.py"
FAKE_DOCKER = HERE / "fakes" / "fake_docker.py"

HOST = "printer-vm"
TEST_KEY = "test-api-key-5f3a9c"
LIST = "/api/v1/orca-cloud/profiles"
PRINTER_04_ID = "a4d909be-a237-58d5-b2e2-62ee99752edd"
FILAMENT_06_ID = "e46195b9-fd05-580b-b0ae-2e6956a4eb39"
ORCA_ACCOUNT = "00000000-1111-4222-8333-444444444444"

# Orca's folder for each type of preset.
ORCA_TYPES = {"printer": "machine", "filament": "filament", "process": "process"}

# The two sets of built-in presets that the printer's presets come from.
VENDORS = ("BBL", "OrcaFilamentLibrary")


def kprofiles_path(size):
    return f"/api/v1/printers/1/kprofiles/?nozzle_diameter={size}"


RECORDED_ROUTES = {
    LIST: {"file": "profiles-list.json"},
    f"{LIST}/{PRINTER_04_ID}": {"file": "profile-printer-a4d909be.json"},
    f"{LIST}/d7d15d1a-2f64-5b2c-b40f-1cc73e448aff": {"file": "profile-printer-d7d15d1a.json"},
    f"{LIST}/87b4234c-be20-5a63-b4eb-25a5d651af28": {"file": "profile-filament-87b4234c.json"},
    f"{LIST}/{FILAMENT_06_ID}": {"file": "profile-filament-e46195b9.json"},
    f"{LIST}/bc8883e5-ccbf-58de-ae1c-23f42cd20ff2": {"file": "profile-process-bc8883e5.json"},
    kprofiles_path("0.2"): {"file": "kprofiles-0.2.json"},
    kprofiles_path("0.4"): {"file": "kprofiles-0.4.json"},
    kprofiles_path("0.6"): {"file": "kprofiles-0.6.json"},
    kprofiles_path("0.8"): {"file": "kprofiles-0.8.json"},
}


def fixture(name):
    return json.loads((FIXTURES / name).read_text())


class Scenario:
    """The ssh host as the fakes see it: Bambuddy's API key and answers,
    orca-gui's files and container, and ways for ssh, curl or docker to
    fail."""

    def __init__(self, root):
        self.dir = root / "remote"
        key_dir = self.dir / "home" / ".config" / "bambuddy"
        key_dir.mkdir(parents=True)
        (key_dir / "api-key").write_text(TEST_KEY + "\n")
        (self.dir / "bin").mkdir()
        (self.dir / "bin" / "curl").symlink_to(FAKE_CURL)
        (self.dir / "bin" / "docker").symlink_to(FAKE_DOCKER)
        self.config = {"routes": dict(RECORDED_ROUTES), "docker": {"state": "exited"}}
        self.listing = fixture("profiles-list.json")
        self.ssh_cmd = [sys.executable, str(FAKE_SSH), str(self.dir)]

    def answer(self, path, body, status=200):
        """Bambuddy answers GET path with body (a str as is, else as JSON).
        For the profile list this replaces the list built by list_with and
        add_preset."""
        text = body if isinstance(body, str) else json.dumps(body)
        self.config["routes"][path] = {"body": text, "status": status}

    def answer_with_file(self, path, name, status=200):
        self.config["routes"][path] = {"file": name, "status": status}

    def list_with(self, **types):
        """The profile list with the given types replaced."""
        self.listing.update(types)
        self.config["routes"].pop(LIST, None)

    def add_preset(self, kind, setting_id, name, setting):
        """A preset in the profile list, with its detail answer."""
        self.listing[kind].append({"setting_id": setting_id, "name": name, "type": kind,
                                   "version": "2.1.0.19", "user_id": "redacted-user-id",
                                   "updated_time": "1797521075", "is_custom": True})
        self.config["routes"].pop(LIST, None)
        self.answer(f"{LIST}/{quote(setting_id, safe='')}", {
            "setting_id": setting_id, "name": name, "type": kind, "version": "2.1.0.19",
            "base_id": setting.get("inherits"), "update_time": "1797521075", "setting": setting})

    def ssh_fails(self, exit_code, stderr, only=""):
        """only: a text the remote command must hold for the call to fail."""
        self.config["ssh"] = {"exit": exit_code, "stderr": stderr, "only": only}

    def ssh_hangs(self, seconds, only=""):
        self.config["ssh"] = {"sleep": seconds, "only": only}

    def curl_fails(self, exit_code, stderr):
        self.config["curl"] = {"exit": exit_code, "stderr": stderr}

    def remove_api_key(self):
        (self.dir / "home" / ".config" / "bambuddy" / "api-key").unlink()

    def orca_gui_is(self, state):
        """The orca-gui container's state, in docker's words."""
        self.config["docker"] = {"state": state}

    def orca_gui_starts_after_the_next_command(self):
        self.config["docker"] = {"state": "exited", "then": "running"}

    def file_appears_while_docker_answers(self, path):
        self.config["docker"] = {"state": "exited", "creates": str(path)}

    def connection_drops_halfway_through_stdin(self):
        self.config["ssh"] = {"cut_stdin": True}

    def answer_to_the_second_orca_gui_command_is_lost(self):
        """It is carried out, but the connection drops before its answer."""
        self.config["ssh"] = {"lose_answer": True, "only": "orca-gui", "skip": 1}

    def host_python_is(self, script):
        """Every python3 command on the host runs this sh script instead."""
        python = self.dir / "bin" / "python3"
        python.write_text(f"#!/bin/sh\n{script}\n")
        python.chmod(0o755)

    def writes_are_cut_off_at(self, size):
        self.config["ssh"] = {"file_limit": size}

    def docker_fails(self, stderr):
        self.config["docker"] = {"exit": 1, "stderr": stderr}

    @property
    def orca_user(self):
        return self.dir / "home" / "orca-gui" / "config" / "user"

    def sign_in_orca(self, account=ORCA_ACCOUNT):
        """Orca's folders after a sign-in: the account's beside the default
        one that Orca used before it."""
        for folder in ("default", account):
            for orca_type in ORCA_TYPES.values():
                (self.orca_user / folder / orca_type / "base").mkdir(parents=True, exist_ok=True)

    def orca_path(self, kind, name, suffix=".json", folder=ORCA_ACCOUNT):
        return self.orca_user / folder / ORCA_TYPES[kind] / (name + suffix)

    def orca_file(self, kind, name, setting, sync_info="", folder=ORCA_ACCOUNT):
        """A preset as Orca keeps it: name.json, and name.info with what
        waits for the account (None: a file Orca hasn't read yet has none).
        A preset that inherits from none has "base/" before its name."""
        content = {"from": "User", "name": name.removeprefix("base/"), "version": "2.8.0.16", **setting}
        self.orca_path(kind, name, folder=folder).write_text(
            json.dumps(content, indent="\t", sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        if sync_info is not None:
            self.orca_info(kind, name, sync_info, folder)

    def orca_info(self, kind, name, sync_info="", folder=ORCA_ACCOUNT,
                  setting_id="99999999-0000-4000-8000-000000000009"):
        self.orca_path(kind, name, ".info", folder).write_text(
            f"sync_info = {sync_info}\nuser_id = {folder}\n"
            f"setting_id = {setting_id}\nbase_id = GFSG96_00\nupdated_time = 1797521075\n",
            encoding="utf-8")

    @property
    def slicer(self):
        """The files of the orca-slicer-api container, which has Orca's
        built-in presets as JSON."""
        return self.dir / "orca-slicer-api" / "app"

    def install_built_in_presets(self):
        """Two Orcas of one version: orca-gui with its built-in presets in
        binary files, and orca-slicer-api with the same files and the JSON
        that built_in adds to."""
        packed = self.slicer / "squashfs-root" / "resources" / "profiles"
        system = self.orca_user.parent / "system"
        for folder in (packed, system):
            folder.mkdir(parents=True)
            for vendor in VENDORS:
                (folder / f"{vendor}.opc").write_bytes(b"ZCRO\x02\x00 the presets of " + vendor.encode())
        for vendor in VENDORS:
            (self.slicer / "bundled-profiles" / vendor).mkdir(parents=True)
        # Beside the presets there are files that are none
        (self.slicer / "bundled-profiles" / "BBL.json").write_text('{"name": "Bambulab", "version": "02.08.00.16"}')
        (self.slicer / "bundled-profiles" / "BBL" / "cover.png").write_bytes(b"\x89PNG")
        (self.slicer / "bundled-profiles" / "BBL" / "cli_config.json").write_text('{"printer": {}}')
        (self.slicer / "bundled-profiles" / "BBL" / "filament").mkdir()
        (self.slicer / "bundled-profiles" / "BBL" / "filament" / "filament_id_map.json").write_text('{"data": []}')

    def built_in_path(self, kind, name, vendor="BBL", subfolder=""):
        return self.slicer / "bundled-profiles" / vendor / ORCA_TYPES[kind] / subfolder / f"{name}.json"

    def built_in(self, kind, name, values, vendor="BBL", subfolder=""):
        """One of Orca's built-in presets, with the values it sets itself."""
        path = self.built_in_path(kind, name, vendor, subfolder)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"type": ORCA_TYPES[kind], "name": name, "from": "system",
                                    "instantiation": "true", **values}, indent="\t", ensure_ascii=False),
                        encoding="utf-8")

    def orca_gui(self, timeout=30):
        self.save()
        return orca_presets.SshOrcaGui(HOST, ssh_cmd=self.ssh_cmd, timeout=timeout)

    def client(self, timeout=30):
        self.save()
        return pull_presets.SshBambuddy(HOST, ssh_cmd=self.ssh_cmd, timeout=timeout)

    def save(self):
        """Hand the scenario to the fakes."""
        routes = self.config["routes"]
        if LIST not in routes:
            routes[LIST] = {"body": json.dumps(self.listing), "status": 200}
        (self.dir / "scenario.json").write_text(json.dumps(self.config))

    def ssh_calls(self):
        return self._recorded("ssh-calls.jsonl")

    def ssh_output(self):
        """Everything the remote commands printed: what left the host."""
        return "".join(self._recorded("ssh-output.jsonl"))

    def curl_urls(self):
        return self._recorded("curl-calls.jsonl")

    def docker_calls(self):
        return self._recorded("docker-calls.jsonl")

    def _recorded(self, name):
        path = self.dir / name
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def tree(folder):
    """Every file under folder, relative path -> bytes."""
    return {p.relative_to(folder).as_posix(): p.read_bytes()
            for p in sorted(folder.rglob("*")) if p.is_file()}
