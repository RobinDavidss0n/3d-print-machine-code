"""The part of orca_gui.py that runs on orca-gui's host, which gets this
file's text as a python3 command, so nothing has to be installed there.

It reads one JSON request on stdin and prints one JSON answer, as pure
ASCII so that neither side's locale matters:

    {"do": "read"}
        -> {"account": <account id>, "files": {"filament/PLA.json": <its text>, ...}}
    {"do": "read built-in", "presets": [["filament", <name>], ...]}
        -> {"presets": [{"settings": {...}} or {"problem": <what>, "of": <name>}, ...],
            "versions": [{"vendor": <vendor>, "reason": <why it can't be told, or null>}, ...]}
        with in versions the vendors whose presets in orca-gui are others, or may be
    {"do": "create", "folder": "filament", "name": <name>, "text": <the file's text>}
        -> {}

or {"failed": <what>, ...} with the details orca_gui.py words. A request cut
off by a lost connection isn't JSON, so it ends here with nothing done.
"""
import fcntl
import io
import json
import os
import subprocess
import sys
import tarfile
from pathlib import PurePosixPath

USER_FOLDER = os.path.expanduser("~/orca-gui/config/user")
# Beside the account's folder: Orca's presets from before a sign-in, and
# what it puts together for an export.
NO_ACCOUNT_FOLDERS = ("default", "Temp")
PRESET_FOLDERS = ("machine", "machine/base", "filament", "filament/base", "process", "process/base")
SUFFIXES = (".json", ".info")
# Not a name Orca reads, and always the same so a killed write's is found.
UNFINISHED = ".orca-presets.tmp"
DOCKER_TIMEOUT_SECONDS = 20

# Orca's built-in presets, one folder per vendor. The presets of a vendor can
# inherit from the library's too.
BUILT_IN_CONTAINER = "orca-slicer-api"
BUILT_IN_FOLDER = "/app/bundled-profiles"
LIBRARY = "OrcaFilamentLibrary"
VENDORS = ("BBL", LIBRARY)
# The same presets as one binary file per vendor: those of the container's
# Orca, and those that orca-gui uses.
PACKED_FOLDER = "/app/squashfs-root/resources/profiles"
SYSTEM_FOLDER = os.path.expanduser("~/orca-gui/config/system")


class Failed(Exception):
    def __init__(self, what, **details):
        super().__init__(what)
        self.answer = {"failed": what, **details}


def account_folder():
    try:
        accounts = [entry.name for entry in os.scandir(USER_FOLDER)
                    if entry.is_dir() and entry.name not in NO_ACCOUNT_FOLDERS]
    except FileNotFoundError:
        raise Failed("no user folder") from None
    except OSError as e:
        raise Failed("read", file="config/user", reason=e.strerror) from None
    if len(accounts) != 1:
        raise Failed("not one account", count=len(accounts))
    return accounts[0]


def read(request):
    account = account_folder()
    files = {}
    for folder in PRESET_FOLDERS:
        path = os.path.join(USER_FOLDER, account, folder)
        for name in list_folder(path, folder):
            if name.endswith(SUFFIXES):
                files[f"{folder}/{name}"] = read_file(os.path.join(path, name), f"{folder}/{name}")
    return {"account": account, "files": files}


def list_folder(path, shown):
    try:
        return sorted(os.listdir(path))
    except FileNotFoundError:  # Orca makes these folders when it needs them
        return []
    except OSError as e:
        raise Failed("read", file=shown, reason=e.strerror) from None


def read_file(path, shown):
    try:
        # What isn't UTF-8 is passed on as it is, for the other side to refuse
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as f:
            return f.read()
    except OSError as e:
        raise Failed("read", file=shown, reason=e.strerror) from None


def read_built_in(request):
    profiles = built_in_profiles()
    presets, vendors = [], set()
    for folder, name in request["presets"]:
        try:
            presets.append({"settings": resolve(profiles, folder, name, VENDORS, (), vendors)})
        except Unresolved as e:
            presets.append({"problem": e.problem, "of": e.name})
    return {"presets": presets, "versions": [doubt for doubt in map(version_doubt, sorted(vendors)) if doubt]}


def built_in_profiles():
    """(vendor, folder, name) -> the content of that profile's file, None
    for a file that isn't a JSON object."""
    profiles = {}
    for path, data in container_files(f"{BUILT_IN_FOLDER}/.", ".json"):
        vendor, folder = path.parts[0], path.parts[1:2]
        if vendor not in VENDORS or len(path.parts) < 3:
            continue
        try:
            content = json.loads(data)
        except ValueError:
            content = None
        if not isinstance(content, dict):
            profiles[(vendor, *folder, path.stem)] = None  # its name can only be told from the file's
        elif isinstance(content.get("name"), str):  # there are lists of colours and ids among them
            profiles[(vendor, *folder, content["name"])] = content
    return profiles


def container_files(path, suffix):
    """Every file with that suffix at path in the container, as (path,
    bytes). docker cp only reads, and leaves nothing running there."""
    try:
        result = run_docker("cp", f"{BUILT_IN_CONTAINER}:{path}", "-")
        if result.returncode != 0:
            raise Failed("built-in", reason=result.stderr.decode("utf-8", "replace").strip())
        with tarfile.open(fileobj=io.BytesIO(result.stdout), mode="r:") as tar:
            return [(PurePosixPath(member.name), tar.extractfile(member).read())
                    for member in tar if member.isfile() and member.name.endswith(suffix)]
    except DockerError as e:
        raise Failed("built-in", reason=str(e)) from None
    except tarfile.TarError as e:
        raise Failed("built-in", reason=f"docker cp gave no whole tar file: {e}") from None


class Unresolved(Exception):
    """A built-in preset can't be put together, because of the one called
    name."""

    def __init__(self, problem, name):
        super().__init__(problem, name)
        self.problem, self.name = problem, name


def resolve(profiles, folder, name, vendors, children, used):
    """What a built-in preset sets together with all it inherits, as Orca's
    resolve_vendor_preset does it: its parent's values, over them those of
    the templates it includes, over them its own. vendors: where to look
    for it; children: the presets that led here; used: gets the vendor.

    Orca leaves out a template's value that is Orca's own default. Here it
    counts, since the defaults aren't in any file; of the templates in Orca
    2.5.3 it makes no difference."""
    if name in children:
        raise Unresolved("round", name)
    vendor = next((vendor for vendor in vendors if (vendor, folder, name) in profiles), None)
    if vendor is None:
        raise Unresolved("missing", name)
    used.add(vendor)
    own = profiles[vendor, folder, name]
    if own is None:
        raise Unresolved("broken", name)
    children = (*children, name)
    settings = {}
    if own.get("inherits"):
        settings.update(resolve(profiles, folder, own["inherits"], (vendor, LIBRARY), children, used))
    templates = own.get("include", [])
    for template in [templates] if isinstance(templates, str) else templates:
        settings.update(resolve(profiles, folder, template, (vendor,), children, used))
    return {**settings, **own}


def version_doubt(vendor):
    """None when orca-gui has the same built-in presets of that vendor as
    the container, else an entry for the answer's versions."""
    name = f"{vendor}.opc"
    try:
        with open(os.path.join(SYSTEM_FOLDER, name), "rb") as f:
            in_orca_gui = f.read()
        in_container = [data for _, data in container_files(f"{PACKED_FOLDER}/{name}", name)]
    except OSError as e:
        return {"vendor": vendor, "reason": f"orca-gui's {name}: {e.strerror}"}
    except Failed as e:
        return {"vendor": vendor, "reason": e.answer["reason"]}
    if len(in_container) != 1:
        return {"vendor": vendor, "reason": f"{name} in {BUILT_IN_CONTAINER} is not one plain file"}
    return None if in_container == [in_orca_gui] else {"vendor": vendor, "reason": None}


def create(request):
    folder, name = request["folder"], request["name"]
    account = os.path.join(USER_FOLDER, account_folder())
    require_stopped()
    # Orca has one preset per name, whether it is in base/ or not
    type_folder = folder.split("/")[0]
    for place in (type_folder, f"{type_folder}/base"):
        for suffix in SUFFIXES:
            if os.path.lexists(os.path.join(account, place, name + suffix)):
                raise Failed("name taken")
    try:
        write_new_file(os.path.join(account, folder), name + ".json", request["text"])
    except OSError as e:
        raise Failed("write", file=f"{folder}/{name}.json", reason=e.strerror) from None
    return {}


def require_stopped():
    try:
        result = run_docker("inspect", "--format", "{{.State.Running}}", "orca-gui")
    except DockerError as e:
        raise Failed("state", reason=str(e)) from None
    running, error = (output.decode("utf-8", "replace").strip() for output in (result.stdout, result.stderr))
    if result.returncode != 0 or running not in ("true", "false"):
        raise Failed("state", reason=error or f"docker answered {running!r}")
    if running == "true":
        raise Failed("running")


class DockerError(Exception):
    """docker gave no answer; the message says why."""


def run_docker(*args):
    try:
        return subprocess.run(["docker", *args], stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=DOCKER_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        raise DockerError(f"docker did not answer within {DOCKER_TIMEOUT_SECONDS} s") from None
    except OSError as e:
        raise DockerError(f"could not run docker: {e.strerror}") from None


def write_new_file(folder, name, text):
    """Write the file so that it appears whole or not at all, and never in
    place of another: a hard link fails when its name exists, where a rename
    would replace that file."""
    os.makedirs(folder, exist_ok=True)
    unfinished = os.path.join(folder, UNFINISHED)
    lock = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
    try:
        # With the lock, an unfinished file can only be one a killed write left
        fcntl.flock(lock, fcntl.LOCK_EX)
        remove_if_there(unfinished)
        try:
            with open(unfinished, "x", encoding="utf-8", newline="") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())
            try:
                os.link(unfinished, os.path.join(folder, name))
            except FileExistsError:
                raise Failed("name taken") from None
        finally:
            remove_if_there(unfinished)
    finally:
        os.close(lock)


def remove_if_there(path):
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass


def main():
    request = json.load(sys.stdin)
    try:
        answer = {"read": read, "read built-in": read_built_in, "create": create}[request["do"]](request)
    except Failed as e:
        answer = e.answer
    print(json.dumps(answer))


if __name__ == "__main__":
    main()
