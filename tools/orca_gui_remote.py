"""The part of orca_gui.py that runs on orca-gui's host, which gets this
file's text as a python3 command, so nothing has to be installed there.

It reads one JSON request on stdin and prints one JSON answer, as pure
ASCII so that neither side's locale matters:

    {"do": "read"}
        -> {"account": <account id>, "files": {"filament/PLA.json": <its text>, ...}}
    {"do": "create", "folder": "filament", "name": <name>, "text": <the file's text>}
        -> {}

or {"failed": <what>, ...} with the details orca_gui.py words. A request cut
off by a lost connection isn't JSON, so it ends here with nothing done.
"""
import fcntl
import json
import os
import subprocess
import sys

USER_FOLDER = os.path.expanduser("~/orca-gui/config/user")
# Beside the account's folder: Orca's presets from before a sign-in, and
# what it puts together for an export.
NO_ACCOUNT_FOLDERS = ("default", "Temp")
PRESET_FOLDERS = ("machine", "machine/base", "filament", "filament/base", "process", "process/base")
SUFFIXES = (".json", ".info")
# Not a name Orca reads, and always the same so a killed write's is found.
UNFINISHED = ".orca-presets.tmp"
DOCKER_TIMEOUT_SECONDS = 20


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
        result = subprocess.run(["docker", "inspect", "--format", "{{.State.Running}}", "orca-gui"],
                                stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                timeout=DOCKER_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        raise Failed("state", reason=f"docker did not answer within {DOCKER_TIMEOUT_SECONDS} s") from None
    except OSError as e:
        raise Failed("state", reason=f"could not run docker: {e.strerror}") from None
    running = result.stdout.strip()
    if result.returncode != 0 or running not in ("true", "false"):
        raise Failed("state", reason=result.stderr.strip() or f"docker answered {running!r}")
    if running == "true":
        raise Failed("running")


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
        answer = {"read": read, "create": create}[request["do"]](request)
    except Failed as e:
        answer = e.answer
    print(json.dumps(answer))


if __name__ == "__main__":
    main()
