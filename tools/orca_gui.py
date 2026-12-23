"""The presets of orca-gui, the OrcaSlicer window in a container on the home
server: read from its files, and new ones written while it is stopped.

Orca reads its preset files only when it starts and writes them when a
preset is saved. Beside each <name>.json it keeps a <name>.info with the
preset's account id and what still has to be sent to the account.

Orca's built-in presets are in orca-gui only as binary files. They are read
from the container orca-slicer-api on the same host, which has them as JSON.
"""
import json
import shlex
from dataclasses import dataclass
from pathlib import Path

from inheritance import BuiltInPresets
from presets import parse_object
from ssh_host import DEFAULT_HOST, SSH_CMD, TIMEOUT_SECONDS, SshError, SshHost

REMOTE_SCRIPT = Path(__file__).resolve().parent / "orca_gui_remote.py"
USER_FOLDER = "~/orca-gui/config/user"

# Orca's folder for each type of preset. Presets that inherit from none are
# in a base/ folder in it.
ORCA_FOLDERS = {"printer": "machine", "filament": "filament", "process": "process"}
KINDS = {folder: kind for kind, folder in ORCA_FOLDERS.items()}

NEW = "new"
WAITING = {"create": NEW, "update": "changed", "delete": "deleted"}


class OrcaGuiError(Exception):
    """orca-gui's presets couldn't be read or written; the message says why."""


class NameTakenError(OrcaGuiError):
    """orca-gui already has a file for a preset of that name."""


class OrcaGuiRunningError(OrcaGuiError):
    """orca-gui runs, so no preset file may be written."""


class UnclearWriteError(OrcaGuiError):
    """No answer came to a write, so the file may be there or not."""


@dataclass
class OrcaPreset:
    kind: str  # "printer", "filament" or "process"
    name: str
    content: dict | None  # all of its .json; None when only its .info is left
    waiting: str | None  # what the account hasn't heard of yet, in words


class SshOrcaGui:
    """orca-gui's preset files, reached through ssh to its host.

    What to run goes on ssh's command line and a preset's content on stdin,
    so no value shows in a process list. Whether its container runs is asked
    with `docker inspect --format '{{.State.Running}}' orca-gui`."""

    def __init__(self, host=DEFAULT_HOST, ssh_cmd=SSH_CMD, timeout=TIMEOUT_SECONDS):
        self.ssh = SshHost(host, ssh_cmd, timeout)

    def read(self):
        """Every preset of the account orca-gui is signed in to, as a list
        of OrcaPreset. Reads the .json and .info files only, and changes
        nothing."""
        try:
            answer = self._ask({"do": "read"}, "orca-gui's presets")
        except SshError as e:
            raise OrcaGuiError(str(e)) from e
        self._raise_failure(answer)
        return _presets(answer["account"], answer["files"])

    def read_built_in(self, wanted):
        """Orca's built-in presets that are in wanted, a list of (type,
        name), as BuiltInPresets. Changes nothing."""
        request = {"do": "read built-in", "presets": [(ORCA_FOLDERS[kind], name) for kind, name in wanted]}
        try:
            answer = self._ask(request, "Orca's built-in presets")
        except SshError as e:
            raise OrcaGuiError(str(e)) from e
        self._raise_failure(answer)
        result = BuiltInPresets(version_notes=[_version_note(**version) for version in answer["versions"]])
        for (kind, name), found in zip(wanted, answer["presets"]):
            if "settings" in found:
                result.settings[kind, name] = found["settings"]
            else:
                result.problems[kind, name] = f"{kind} {name!r}: {_problem(kind, name, **found)}"
        return result

    def create(self, kind, name, setting):
        """Write setting as a new preset file, without an .info file. kind is
        "printer", "filament" or "process"; a preset that inherits from none
        goes into the type's base/ folder, where Orca keeps those.

        One remote command checks that orca-gui is stopped and writes the
        file, which appears whole or not at all. Raises OrcaGuiRunningError
        when it runs, NameTakenError when the name has a .json or .info file
        already (that file stays as it is), and UnclearWriteError when no
        answer came."""
        if "/" in name:
            raise OrcaGuiError(f"no preset can be called {name!r}, since its name is also its file's")
        folder = ORCA_FOLDERS[kind] if setting.get("inherits") else f"{ORCA_FOLDERS[kind]}/base"
        text = json.dumps(setting, indent="\t", sort_keys=True, ensure_ascii=False) + "\n"  # as Orca writes them
        try:
            answer = self._ask({"do": "create", "folder": folder, "name": name, "text": text},
                               "a new preset in orca-gui")
        except (SshError, OrcaGuiError) as e:
            raise UnclearWriteError(str(e)) from e
        if answer.get("failed") == "name taken":
            raise NameTakenError(f"orca-gui already has a {kind} {name!r}")
        self._raise_failure(answer)

    def _ask(self, request, purpose):
        # -I: no Python file or setting on the host can change what runs.
        # -X utf8: file names are UTF-8 whatever the locale there.
        remote = f"python3 -I -X utf8 -c {shlex.quote(REMOTE_SCRIPT.read_text(encoding='utf-8'))}"
        result = self.ssh.run(remote, purpose, stdin=json.dumps(request))
        if result.returncode != 0:
            # The last line, since a Python traceback ends with its error
            reason = result.stderr.strip().rpartition("\n")[2]
            raise OrcaGuiError(f"the command for {purpose} on {self.ssh.host} failed "
                               f"(exit {result.returncode}): {reason}")
        answer = parse_object(result.stdout)
        if answer is None:
            raise OrcaGuiError(f"unexpected answer from {self.ssh.host} for {purpose}")
        return answer

    def _raise_failure(self, answer):
        failed, host = answer.get("failed"), self.ssh.host
        if failed is None:
            return
        if failed == "running":
            raise OrcaGuiRunningError("orca-gui is running; stop it first, since Orca reads new preset files only "
                                      "when it starts")
        if failed == "no user folder":
            raise OrcaGuiError(f"no folder {USER_FOLDER} on {host}")
        if failed == "not one account":
            if answer["count"] == 0:
                raise OrcaGuiError(f"orca-gui is not signed in to an Orca account: {USER_FOLDER} on {host} holds "
                                   "no account's folder")
            raise OrcaGuiError(f"{USER_FOLDER} on {host} holds {answer['count']} accounts' folders; remove the one "
                               "that is no longer used")
        if failed == "built-in":
            raise OrcaGuiError(f"could not read Orca's built-in presets: {answer['reason']}")
        if failed == "state":
            raise OrcaGuiError(f"could not tell whether orca-gui runs: {answer['reason']}")
        raise OrcaGuiError(f"could not {failed} orca-gui's {answer['file']}: {answer['reason']}")


def _problem(kind, name, problem, of):
    """Why a built-in preset is unknown. of: the preset in its chain of
    parents and templates that is the cause."""
    if problem == "broken":
        return f"the file of {of!r} is not a JSON object"
    if problem == "round":
        return f"{of!r} inherits from itself"
    if of == name:
        return f"no built-in {kind} has that name"
    return f"it needs {of!r}, which no built-in {kind} is called"


def _version_note(vendor, reason):
    if reason is None:
        return f"{vendor}: the two have different versions of it"
    return f"{vendor}: their versions could not be compared: {reason}"


def _presets(account, files):
    """The presets in files, a dict of path in the account's folder -> text."""
    presets = []
    for path in sorted({file.rpartition(".")[0] for file in files}):
        folder, _, name = path.rpartition("/")
        kind = KINDS[folder.split("/")[0]]
        text, info = files.get(f"{path}.json"), files.get(f"{path}.info")
        content = None
        if text is not None:
            # surrogateescape gives back the file's own bytes
            content = parse_object(text.encode("utf-8", "surrogateescape"))
            if content is None:
                raise OrcaGuiError(f"orca-gui's {path}.json is not a JSON object")
        presets.append(OrcaPreset(kind, name, content, _waiting(account, content is not None, info)))
    return presets


def _waiting(account, has_file, info):
    """What Orca still has to send to the account for a preset, by the rules
    Orca itself goes by (get_user_presets, check_and_fix_syncinfo and
    queue_orphaned_info_files in its source), or None."""
    if info is None:
        return f"{NEW}, not read by Orca yet"
    values = {key.strip(): value.strip() for key, _, value in (line.partition("=") for line in info.splitlines())}
    sync_info, setting_id = values.get("sync_info", ""), values.get("setting_id", "")
    in_account = "-" in setting_id
    if not has_file:
        return "deleted" if in_account else None
    if sync_info:
        return WAITING.get(sync_info, f"marked {sync_info!r}")
    return None if in_account and values.get("user_id") == account else NEW
