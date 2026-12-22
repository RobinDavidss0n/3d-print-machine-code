#!/usr/bin/env python3
"""Pull the current Orca presets and the printer's K-profiles into the repo.

Fetches, through Bambuddy on the home server (over ssh), every printer,
filament and process preset in the Orca account and the pressure-advance
(K) profiles stored on the printer, and writes one JSON file per preset:

    <out>/printer|filament|process/<name>.json
    <out>/kprofiles/<nozzle size>/<name>.json

Files have sorted keys and a 2-space indent, and leave out fields that
change without a setting changing (ids, timestamps, version stamps) and
fields that look like secrets, so `git diff` after a pull shows exactly
the settings that changed. Files of presets that no longer exist are
removed. Everything is fetched and checked before anything is written:
a failed or odd answer leaves the folder as it was.

Usage: tools/pull_presets.py [--out DIR] [--host SSH_HOST]
"""
import argparse
import json
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import quote

DEFAULT_HOST = "proxmox-ubuntu"
DEFAULT_OUT = Path(__file__).resolve().parent.parent / "presets" / "current"
SSH_CMD = ("ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10")
TIMEOUT_SECONDS = 60

# On the Bambuddy host. The API key is read there and handed to curl on
# stdin, so it never leaves that host or shows on a command line.
BAMBUDDY_URL = "http://localhost:8088"
API_KEY_FILE = "~/.config/bambuddy/api-key"
PRINTER_ID = 1
NOZZLE_SIZES = ("0.2", "0.4", "0.6", "0.8")

PRESET_TYPES = ("printer", "filament", "process")
KPROFILE_DIR = "kprofiles"

# Fields that change on every sync or re-save without a setting changing.
VOLATILE_PRESET_FIELDS = frozenset(
    {"setting_id", "base_id", "version", "update_time", "updated_time", "user_id", "is_custom"})
# slot_id is the printer's storage slot, setting_id a cloud preset id and
# nozzle_sn a serial number: none is part of the calibration.
VOLATILE_KPROFILE_FIELDS = frozenset({"slot_id", "setting_id", "nozzle_sn"})
# Field names that look like credentials. The print_host / printhost_*
# fields are Orca's network-printer upload settings (address, user,
# password, API key); none of them is a print setting.
SECRET_FIELD = re.compile(
    r"api_?key|password|passwd|secret|token|access_?code|credential|cookie|auth|^print_?host", re.I)

# Exit codes of the remote command (see SshBambuddy).
SSH_FAILED = 255
NO_API_KEY = 100
CURL_CONNECT_FAILED = 7
CURL_TIMEOUT = 28
CURL_HTTP_ERROR = 22

WINDOWS_DEVICE_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)})
UNSAFE_FILE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


class PullError(Exception):
    """A pull that stopped before writing anything; the message says why."""


class FetchError(PullError):
    """ssh, curl or Bambuddy failed to answer a request."""


class MalformedAnswerError(PullError):
    def __init__(self, path, what):
        super().__init__(f"unexpected answer from Bambuddy for GET {path}: {what}")


class NameCollisionError(PullError):
    def __init__(self, first, second, relpath):
        super().__init__(f"{first!r} and {second!r} would both be written to {relpath}; rename one of them")


class SshBambuddy:
    """Bambuddy's API, reached with read-only GETs through ssh to its host."""

    def __init__(self, host=DEFAULT_HOST, ssh_cmd=SSH_CMD, timeout=TIMEOUT_SECONDS):
        self.host = host
        self.ssh_cmd = list(ssh_cmd)
        self.timeout = timeout

    def get(self, path):
        """GET path (e.g. /api/v1/orca-cloud/profiles) and return the parsed JSON."""
        remote = (
            f'key=$(cat {API_KEY_FILE} 2>/dev/null) && [ -n "$key" ] || exit {NO_API_KEY}; '
            f'printf "Authorization: Bearer %s" "$key" | '
            f"curl -sS --fail-with-body --max-time {self.timeout} -H @- {shlex.quote(BAMBUDDY_URL + path)}"
        )
        try:
            result = subprocess.run([*self.ssh_cmd, self.host, remote], capture_output=True,
                                    text=True, timeout=self.timeout)
        except subprocess.TimeoutExpired:
            raise FetchError(f"no answer from {self.host} within {self.timeout} s for GET {path}") from None
        except OSError as e:
            raise FetchError(f"could not run {self.ssh_cmd[0]}: {e.strerror}") from e
        if result.returncode != 0:
            raise self._failure(path, result)
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            raise MalformedAnswerError(path, "not JSON") from None

    def _failure(self, path, result):
        stderr = result.stderr.strip()
        code = result.returncode
        if code == SSH_FAILED:
            return FetchError(f"could not ssh to {self.host}: {stderr}")
        if code == NO_API_KEY:
            return FetchError(f"no Bambuddy API key in {API_KEY_FILE} on {self.host}")
        if code == CURL_CONNECT_FAILED:
            return FetchError(f"could not reach Bambuddy at {BAMBUDDY_URL} on {self.host}: {stderr}")
        if code == CURL_TIMEOUT:
            return FetchError(f"Bambuddy did not answer GET {path} within {self.timeout} s")
        if code == CURL_HTTP_ERROR:
            status = re.search(r"error: (\d{3})", stderr)
            return FetchError(f"Bambuddy refused GET {path} (HTTP {status.group(1) if status else '?'}): "
                              f"{_error_detail(result.stdout) or stderr}")
        return FetchError(f"GET {path} through {self.host} failed (exit {code}): {stderr}")


def _error_detail(body):
    """Bambuddy's reason from an error answer: its "detail", else the body."""
    try:
        detail = json.loads(body).get("detail")
    except (json.JSONDecodeError, AttributeError):
        return body.strip()
    return detail if isinstance(detail, str) else body.strip()


@dataclass
class Snapshot:
    """Everything one pull will write: relative path -> file content, and
    per relative path the secret-looking fields left out."""
    files: dict = field(default_factory=dict)
    stripped: dict = field(default_factory=dict)


@dataclass
class WriteResult:
    written: list = field(default_factory=list)
    removed: list = field(default_factory=list)


def pull(client):
    """Fetch every preset and K-profile and return what to write.

    Raises PullError (FetchError, MalformedAnswerError, NameCollisionError)
    before anything is written."""
    snapshot = Snapshot()
    owners = {}  # lower-cased relative path -> (relative path, name), to catch collisions
    for relpath, name, content in _fetch_presets(client):
        _add(snapshot, owners, relpath, name, content)
    for relpath, name, content in _fetch_kprofiles(client):
        _add(snapshot, owners, relpath, name, content)
    return snapshot


def _fetch_presets(client):
    path = "/api/v1/orca-cloud/profiles"
    listing = client.get(path)
    for kind in PRESET_TYPES:
        entries = listing.get(kind) if isinstance(listing, dict) else None
        if not isinstance(entries, list):
            raise MalformedAnswerError(path, f"no list of {kind} profiles")
        for entry in entries:
            if not (isinstance(entry, dict) and isinstance(entry.get("setting_id"), str)
                    and isinstance(entry.get("name"), str)):
                raise MalformedAnswerError(path, f"a {kind} profile without a setting_id or name")
            detail_path = f"{path}/{quote(entry['setting_id'], safe='')}"
            detail = client.get(detail_path)
            setting = detail.get("setting") if isinstance(detail, dict) else None
            if not isinstance(setting, dict) or not setting:
                raise MalformedAnswerError(detail_path, "no settings in the answer")
            content = {k: v for k, v in setting.items() if k not in VOLATILE_PRESET_FIELDS}
            yield PurePosixPath(kind, safe_file_name(entry["name"])), entry["name"], content


def _fetch_kprofiles(client):
    for size in NOZZLE_SIZES:
        path = f"/api/v1/printers/{PRINTER_ID}/kprofiles/?nozzle_diameter={quote(size)}"
        answer = client.get(path)
        profiles = answer.get("profiles") if isinstance(answer, dict) else None
        if not isinstance(profiles, list):
            raise MalformedAnswerError(path, "no list of K-profiles")
        for profile in profiles:
            if not (isinstance(profile, dict) and isinstance(profile.get("name"), str)):
                raise MalformedAnswerError(path, "a K-profile without a name")
            content = {k: v for k, v in profile.items() if k not in VOLATILE_KPROFILE_FIELDS}
            yield PurePosixPath(KPROFILE_DIR, size, safe_file_name(profile["name"])), profile["name"], content


def _add(snapshot, owners, relpath, name, content):
    key = relpath.as_posix().casefold()
    if key in owners:
        first_path, first_name = owners[key]
        raise NameCollisionError(first_name, name, first_path)
    owners[key] = (relpath.as_posix(), name)
    clean, stripped = strip_secrets(content)
    snapshot.files[relpath.as_posix()] = clean
    if stripped:
        snapshot.stripped[relpath.as_posix()] = stripped


def strip_secrets(content, prefix=""):
    """Return content without secret-looking fields (also in nested
    objects), and the dotted names of the fields left out, sorted."""
    clean, stripped = {}, []
    for key, value in content.items():
        if SECRET_FIELD.search(key):
            stripped.append(prefix + key)
        elif isinstance(value, dict):
            clean[key], inner = strip_secrets(value, f"{prefix}{key}.")
            stripped.extend(inner)
        else:
            clean[key] = value
    return clean, sorted(stripped)


def safe_file_name(name):
    """A file name for a preset name that works on Linux, macOS and Windows."""
    safe = UNSAFE_FILE_CHARS.sub("_", name).strip().rstrip(".")
    if safe.startswith("."):
        safe = "_" + safe[1:]
    if not safe:
        safe = "_"
    if safe.split(".")[0].upper() in WINDOWS_DEVICE_NAMES:
        safe += "_"
    return safe + ".json"


def write_snapshot(snapshot, out_dir):
    """Write the snapshot under out_dir and remove the preset files there
    that it no longer holds. Only *.json files in the type folders are
    touched; type folders left empty are removed."""
    out_dir = Path(out_dir)
    result = WriteResult()
    for relpath, content in sorted(snapshot.files.items()):
        target = out_dir / relpath
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(content, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
                          encoding="utf-8")
        result.written.append(relpath)
    for folder in (*PRESET_TYPES, KPROFILE_DIR):
        root = out_dir / folder
        if not root.is_dir():
            continue
        for file in sorted(root.rglob("*.json")):
            relpath = file.relative_to(out_dir).as_posix()
            if relpath not in snapshot.files:
                file.unlink()
                result.removed.append(relpath)
        for directory in sorted((d for d in [root, *root.rglob("*")] if d.is_dir()), reverse=True):
            if not any(directory.iterdir()):
                directory.rmdir()
    return result


def _summary(snapshot, result, out_dir):
    counts = {kind: 0 for kind in (*PRESET_TYPES, KPROFILE_DIR)}
    for relpath in result.written:
        counts[relpath.split("/")[0]] += 1
    lines = [f"Wrote {len(result.written)} files to {out_dir}: {counts['printer']} printer, "
             f"{counts['filament']} filament, {counts['process']} process, {counts[KPROFILE_DIR]} K-profiles"]
    lines += [f"Removed {relpath}" for relpath in result.removed]
    lines += [f"Left out secret-looking fields in {relpath}: {', '.join(fields)}"
              for relpath, fields in sorted(snapshot.stripped.items())]
    return "\n".join(lines) + "\n"


def main(argv=None, client=None):
    parser = argparse.ArgumentParser(prog="pull-presets", description=__doc__.split("\n\n")[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT,
                        help=f"folder to write the presets to (default: {DEFAULT_OUT})")
    parser.add_argument("--host", default=DEFAULT_HOST,
                        help=f"ssh host that runs Bambuddy (default: {DEFAULT_HOST})")
    parser.add_argument("--allow-removed", action="append", default=[], metavar="NAME",
                        help="a preset that was removed from the account on purpose, so its file may go "
                             "(give it once per preset)")
    args = parser.parse_args(argv)
    client = client or SshBambuddy(args.host)
    try:
        snapshot = pull(client)
    except PullError as e:
        sys.stderr.write(f"pull-presets: {e}\nNothing was written.\n")
        return 1
    result = write_snapshot(snapshot, args.out)
    sys.stdout.write(_summary(snapshot, result, args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
