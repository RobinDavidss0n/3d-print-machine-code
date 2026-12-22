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
import sys
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from account_presets import BambuddyError, MalformedAnswerError, SshBambuddy, list_presets, read_preset
from presets import PRESET_TYPES, settings_of
from ssh_host import DEFAULT_HOST

DEFAULT_OUT = Path(__file__).resolve().parent.parent / "presets" / "current"

PRINTER_ID = 1
NOZZLE_SIZES = ("0.2", "0.4", "0.6", "0.8")
KPROFILE_DIR = "kprofiles"

# slot_id is the printer's storage slot, setting_id a cloud preset id and
# nozzle_sn a serial number: none is part of the calibration.
VOLATILE_KPROFILE_FIELDS = frozenset({"slot_id", "setting_id", "nozzle_sn"})

WINDOWS_DEVICE_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"} | {f"COM{i}" for i in range(1, 10)} | {f"LPT{i}" for i in range(1, 10)})
UNSAFE_FILE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')


class PullError(Exception):
    """What was fetched can't be written; the message says why."""


class NameCollisionError(PullError):
    def __init__(self, first, second, relpath):
        super().__init__(f"{first!r} and {second!r} would both be written to {relpath}; rename one of them")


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

    Raises BambuddyError or NameCollisionError before anything is written."""
    snapshot = Snapshot()
    owners = {}  # lower-cased relative path -> (relative path, name), to catch collisions
    for listed in list_presets(client):
        preset = read_preset(client, listed)
        relpath = PurePosixPath(preset.kind, safe_file_name(preset.name))
        _add(snapshot, owners, relpath, preset.name, preset.settings, preset.secret_fields)
    for relpath, name, content in _fetch_kprofiles(client):
        _add(snapshot, owners, relpath, name, *settings_of(content, VOLATILE_KPROFILE_FIELDS))
    return snapshot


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
            yield PurePosixPath(KPROFILE_DIR, size, safe_file_name(profile["name"])), profile["name"], profile


def _add(snapshot, owners, relpath, name, settings, secret_fields):
    key = relpath.as_posix().casefold()
    if key in owners:
        first_path, first_name = owners[key]
        raise NameCollisionError(first_name, name, first_path)
    owners[key] = (relpath.as_posix(), name)
    snapshot.files[relpath.as_posix()] = settings
    if secret_fields:
        snapshot.stripped[relpath.as_posix()] = secret_fields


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
    except (BambuddyError, PullError) as e:
        sys.stderr.write(f"pull-presets: {e}\nNothing was written.\n")
        return 1
    result = write_snapshot(snapshot, args.out)
    sys.stdout.write(_summary(snapshot, result, args.out))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
