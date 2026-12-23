#!/usr/bin/env python3
"""Compare the Orca presets in the three places that hold them, and make
test copies of them.

    tools/orca_presets.py status
    tools/orca_presets.py new-test "<preset name>"

The three places are the Orca account (read through Bambuddy, as
pull_presets.py does), the OrcaSlicer window orca-gui on the same ssh host
(~/orca-gui/config/user/<account id>/) and presets/current/ in this repo.
A value that a preset leaves out in one of them counts as the one it
inherits, for which status reads Orca's built-in presets from the container
orca-slicer-api on that host.
"""
import argparse
import subprocess
import sys
import traceback
from datetime import date
from pathlib import Path

from account_presets import BambuddyError, NotFoundError, SshBambuddy, list_presets, read_preset
from compare import ACCOUNT, GIT, IN_A_SENTENCE, ORCA_GUI, PLACES, difference_lines, differences
from inheritance import BuiltInPresets, ancestors, parent_of
from orca_gui import NameTakenError, OrcaGuiError, OrcaGuiRunningError, SshOrcaGui, UnclearWriteError
from presets import (NAME_FIELDS, PRESET_TYPES, Preset, in_order, is_test_copy, parse_object, preset_name,
                     test_copy_name, test_copy_numbers)

REPO = Path(__file__).resolve().parent.parent

# No settings, and never in every place: the account and git name each
# preset's type, and Orca's files say whether it is the user's own.
NOT_COMPARED = frozenset({"type", "from"})

MAYBE_WRITTEN = "The copy may have been written all the same: see status."


class RepoError(Exception):
    """The repo's presets or history couldn't be read; the message says why."""


class SameNameError(Exception):
    def __init__(self, kind, name, place):
        super().__init__(f"{IN_A_SENTENCE[place]} has two {kind} presets called {name!r}; remove one of them")


class RefusedError(Exception):
    """No test copy can be made of that preset; the message says why."""


def status(client, orca_gui, repo):
    """The report on every preset, and whether one differs between places."""
    orca_presets = orca_gui.read()
    in_account, just_deleted = _read_account(client)
    places = {
        ACCOUNT: _by_name(ACCOUNT, in_account),
        ORCA_GUI: _by_name(ORCA_GUI, [Preset.from_content(p.kind, p.name, p.content)
                                      for p in orca_presets if p.content is not None]),
        GIT: _by_name(GIT, _presets_in_git(repo)),
    }
    waiting = {}
    for preset in orca_presets:
        if preset.waiting:
            waiting.setdefault((preset.kind, preset.name), []).append(preset.waiting)

    every = sorted(set().union(*places.values(), waiting), key=lambda key: in_order(*key))
    real = [key for key in every if not is_test_copy(key[1])]
    copies = [key for key in every if is_test_copy(key[1])]
    compared = [key for key in real if any(key in place for place in places.values())]
    found, built_in = _all_differences(places, compared + copies, orca_gui)
    reports = {key: _preset_lines(places, key, found[key]) for key in compared}
    differing = [key for key in compared if reports[key]]
    problems = {problem for in_preset in found.values() for difference in in_preset for problem in difference.problems}

    lines = [f"Presets that differ between the account, orca-gui and presets/current: "
             f"{len(differing) or 'none'} of {len(compared)}"]
    for key in differing:
        lines += ["", _label(key), *_indented(reports[key])]
    lines += _section("Waiting for upload in orca-gui:",
                      [f"{_label(key)}: {', '.join(waiting[key])}" for key in real if key in waiting])
    lines += _section("Test copies:", [line for key in copies
                                       for line in _copy_lines(places, key, found[key], waiting)])
    lines += _section("Just deleted from the account, though Bambuddy's list still names them (for up to 5 minutes):",
                      [_label(key) for key in just_deleted if key not in places[ACCOUNT]])
    lines += _section("Built-in values that are unknown, so a value that is not set may be the same:", sorted(problems))
    lines += _section("Built-in values that may not be orca-gui's, since they were read from orca-slicer-api:",
                      built_in.version_notes)
    lines += _section("Not compared, since they look like secrets:", _secret_lines(places, every))
    return "\n".join(lines) + "\n", bool(differing)


def _read_account(client):
    """The presets in the account, and the (type, name) of those that were
    deleted from it so lately that they are still listed."""
    presets, just_deleted = [], []
    for listed in list_presets(client):
        try:
            presets.append(read_preset(client, listed))
        except NotFoundError:
            just_deleted.append((listed.kind, listed.name))
    return presets, just_deleted


def _by_name(place, presets):
    by_name = {}
    for preset in presets:
        key = preset.kind, preset.name
        if key in by_name:
            raise SameNameError(preset.kind, preset.name, place)
        by_name[key] = preset
    return by_name


def _presets_in_git(repo):
    presets = []
    for kind in PRESET_TYPES:
        shown = f"presets/current/{kind}"
        try:
            files = sorted((repo / shown).iterdir())
        except FileNotFoundError:  # no preset of this type
            continue
        except OSError as e:
            raise RepoError(f"could not read {shown}: {e.strerror}") from e
        for file in files:
            if file.suffix == ".json":
                presets.append(_preset_in_git(kind, file, f"{shown}/{file.name}"))
    return presets


def _preset_in_git(kind, file, shown):
    try:
        content = parse_object(file.read_bytes())
    except OSError as e:
        raise RepoError(f"could not read {shown}: {e.strerror}") from e
    if content is None:
        raise RepoError(f"{shown} is not a JSON object")
    return Preset.from_content(kind, preset_name(content, file), content)


def _settings_by_place(places, key):
    return {place: {field: value for field, value in places[place][key].settings.items()
                    if field not in NOT_COMPARED}
            for place in PLACES if key in places[place]}


def _all_differences(places, keys, orca_gui):
    """For each key the Differences of that preset, and the built-in presets
    they were told with.

    Only a preset that isn't written the same in every place can differ, so
    just for those the built-in ones they inherit from are read, all in one
    trip to the host."""
    settings = {key: _settings_by_place(places, key) for key in keys}
    unlike = [key for key in keys if differences(settings[key], dict.fromkeys(settings[key]))]
    roots = {(key[0], ancestors(*key, places[place])[1]) for key in unlike for place in settings[key]}
    built_in = _read_built_in(orca_gui, [(kind, root) for kind, root in roots if root])
    found = {key: [] for key in keys}
    for key in unlike:
        parents = {place: parent_of(*key, places[place], built_in) for place in settings[key]}
        found[key] = differences(settings[key], parents)
    return found, built_in


def _read_built_in(orca_gui, wanted):
    if not wanted:
        return BuiltInPresets()
    wanted.sort(key=lambda preset: in_order(*preset))
    try:
        return orca_gui.read_built_in(wanted)
    except OrcaGuiError as e:  # the presets can be compared without them
        return BuiltInPresets(problems={preset: str(e) for preset in wanted})


def _preset_lines(places, key, found):
    """What differs for a real preset; nothing when it is the same everywhere."""
    lines = [f"missing in {IN_A_SENTENCE[place]}" for place in PLACES if key not in places[place]]
    for difference in found:
        lines += difference_lines(difference)
    return lines


def _copy_lines(places, key, found, waiting):
    """A test copy is on its way in or out, so where it is missing is no
    difference; a value that differs is shown, since it is what is tested."""
    present = [place for place in PLACES if key in places[place]]
    parts = [", ".join(present)] if present else []
    if key in waiting:
        parts.append(f"waiting for upload: {', '.join(waiting[key])}")
    lines = [f"{_label(key)}: {'; '.join(parts)}"]
    for difference in found:
        lines += _indented(difference_lines(difference))
    return lines


def _secret_lines(places, keys):
    lines = []
    for key in keys:
        fields = {field for place in places.values() if key in place for field in place[key].secret_fields}
        if fields:
            lines.append(f"{_label(key)}: {', '.join(sorted(fields))}")
    return lines


def _label(key):
    kind, name = key
    return f"{kind} {name!r}"


def _indented(lines):
    return [f"  {line}" for line in lines]


def _section(title, lines):
    return ["", title, *_indented(lines)] if lines else []


def new_test(name, client, orca_gui, repo, today):
    """Write a test copy of orca-gui's preset to orca-gui; returns its type
    and name."""
    if is_test_copy(name):
        raise RefusedError(f"{name!r} is a test copy itself; give the preset it was made from")
    orca_presets = orca_gui.read()
    original = _find(name, orca_presets)
    if not original.content.get("version"):
        raise RefusedError(f"orca-gui's {original.kind} {name!r} has no version, and Orca refuses a preset "
                           "without one")
    # A name deleted from the account can't be used for a new preset, so no
    # number may come back. Once a copy is gone from the account, only git
    # and the settings log still know of it.
    names = [preset.name for preset in (*orca_presets, *list_presets(client))]
    used = test_copy_numbers(today, "\n".join([*names, _settings_log(repo), _git_history(repo)]))
    number = next(n for n in range(1, len(used) + 2) if n not in used)
    copy = test_copy_name(today, number, name)
    orca_gui.create(original.kind, copy, _renamed(original, copy))
    return original.kind, copy


def _find(name, orca_presets):
    found = _by_name(ORCA_GUI, [p for p in orca_presets if p.name == name and p.content is not None])
    if not found:
        raise RefusedError(f"orca-gui has no preset {name!r}")
    if len(found) > 1:
        kinds = [f"a {kind}" for kind, _ in sorted(found, key=lambda key: in_order(*key))]
        raise RefusedError(f"orca-gui has {', '.join(kinds[:-1])} and {kinds[-1]} called {name!r}; "
                           "rename one of them")
    return next(iter(found.values()))


def _renamed(original, name):
    """The preset's content under another name, in the same shape."""
    content = {**original.content, "name": name}
    name_field = NAME_FIELDS[original.kind]
    if name_field in content:
        content[name_field] = [name] if isinstance(content[name_field], list) else name
    return content


def _settings_log(repo):
    """SETTINGS-LOG.md as it is now, for a copy named in a line that isn't
    committed yet."""
    try:
        return (repo / "SETTINGS-LOG.md").read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""
    except OSError as e:
        raise RepoError(f"could not read SETTINGS-LOG.md: {e.strerror}") from e


def _git_history(repo):
    """Every commit's message and change on every branch, file names and
    removed lines included."""
    command = ["git", "-C", str(repo), "log", "--all", "-p", "--cc", "--text", "--no-ext-diff", "--no-textconv",
               "--no-color", "--format=%B"]
    try:
        result = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                encoding="utf-8", errors="replace")
    except OSError as e:
        raise RepoError(f"could not run git: {e.strerror}") from e
    if result.returncode != 0:
        raise RepoError(f"could not read the git history of {repo}: {result.stderr.strip()}")
    return result.stdout


def main(argv=None, client=None, orca_gui=None, repo=REPO, today=None):
    """client: account_presets.SshBambuddy; orca_gui: SshOrcaGui; repo: the
    folder holding presets/current/ and the git history; today: a date.

    Returns the exit code. status: 0 all agree, 1 a difference, 2 something
    couldn't be read. new-test: 0 written, 1 refused, 2 something couldn't
    be read or written. An error nobody foresaw is a 2 as well, since
    Python's own code for one, 1, has a meaning here."""
    parser = argparse.ArgumentParser(prog="orca-presets", description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True, metavar="COMMAND")
    commands.add_parser("status", help="show every preset that isn't the same in the account, orca-gui and "
                                       "presets/current, what orca-gui still has to upload, and the test copies")
    new_test_parser = commands.add_parser(
        "new-test", help="copy one of orca-gui's presets to \"TEST <date>-<n> <preset name>\" there, while "
                         "orca-gui is stopped")
    new_test_parser.add_argument("name", metavar="NAME", help="the preset to copy")
    args = parser.parse_args(argv)
    client = client or SshBambuddy()
    orca_gui = orca_gui or SshOrcaGui()

    if args.command == "status":
        try:
            report, differs = status(client, orca_gui, repo)
            sys.stdout.write(report)
        except (BambuddyError, OrcaGuiError, RepoError, SameNameError) as e:
            return _stopped(2, e, "Nothing was compared.")
        except Exception as e:
            return _stopped(2, _unforeseen(e), "Nothing was compared.")
        return 1 if differs else 0

    try:
        kind, copy = new_test(args.name, client, orca_gui, repo, today or date.today())
    except (RefusedError, OrcaGuiRunningError, NameTakenError) as e:
        return _stopped(1, e, "Nothing was written.")
    except UnclearWriteError as e:
        return _stopped(2, e, MAYBE_WRITTEN)
    except (BambuddyError, OrcaGuiError, RepoError, SameNameError) as e:
        return _stopped(2, e, "Nothing was written.")
    except Exception as e:
        return _stopped(2, _unforeseen(e), MAYBE_WRITTEN)
    sys.stdout.write(f"Wrote {kind} {copy!r} to orca-gui. Orca uploads it to the account at its next start.\n")
    return 0


def _unforeseen(error):
    traceback.print_exc()
    return f"unforeseen error: {type(error).__name__}: {error}"


def _stopped(code, error, outcome):
    sys.stderr.write(f"orca-presets: {error}\n{outcome}\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
