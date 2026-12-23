# 3d-print-machine-code

Custom G-code and the settings record for a Bambu Lab P1S (AMS, Revo
hotend, brass nozzles 0.15, 0.4 HF, 0.6 HF, 0.8 HF, SteinWipe nozzle
wiper), sliced in OrcaSlicer.

## What lives where

| Path | What | Where it goes in Orca |
|---|---|---|
| `start/015-nz.gcode` | Start G-code for the 0.15 nozzle (Bambu stock 0.2 + SteinWipe) | Printer preset for 0.15 → Machine G-code → Machine start G-code |
| `start/04-hf-nz.gcode` | Start G-code for the 0.4 HF nozzle (stock 0.4 + SteinWipe) | Printer preset for 0.4 HF → Machine start G-code |
| `start/06-hf-nz.gcode` | Start G-code for the 0.6 HF nozzle (stock 0.6 + SteinWipe) | Printer preset for 0.6 HF → Machine start G-code |
| `start/08-hf-nz.gcode` | Start G-code for the 0.8 HF nozzle (stock 0.8 + SteinWipe) | Printer preset for 0.8 HF → Machine start G-code |
| `end/end.gcode` | End G-code for every nozzle (Bambu stock + SteinWipe): cools during the unload, shakes strings off, then wipes, so no string is left hanging | Every printer preset → Machine G-code → Machine end G-code |
| `steinwipe/custom.gcode` | The SteinWipe wipe cycle | Every printer preset → Machine G-code → Template Custom G-code |
| `steinwipe/filament-change.gcode` | Filament change with a wipe after the swap | Every printer preset → Change filament G-code |
| `steinwipe/notes.txt` | The three flag lines that switch SteinWipe on | Every printer preset → Notes, one per line |
| `presets/current/` | The Orca presets and printer K-profiles as they are now, written by `pull-presets` | — |
| `presets/2026-12-old/` | Backup of every preset and K-profile before the fresh start in December 2026 | — |
| `SETTINGS-LOG.md` | One line per changed setting: what, old → new, why, and the test print that showed it | — |
| `CALIBRATION.md` | Calibration results per nozzle and filament | — |

Each start file is Bambu's stock start G-code with only the SteinWipe
block added; its first line names the repo file, so a copy pasted into
Orca shows where it came from. The SteinWipe block only runs when the
printer preset's Notes hold the line `steinwipe_before_abl`; otherwise
the stock nozzle wipe runs.
The end file works the same way, with the Notes line `steinwipe_at_end`.

## pull-presets

`tools/pull_presets.py` fetches the presets in the Orca account and the
K-profiles (pressure advance) stored on the printer through Bambuddy on
the home server, and writes one JSON file per preset. Run it after
changing presets, then `git diff presets/` shows every value that
changed; record each change in `SETTINGS-LOG.md` and commit both.

```sh
tools/pull_presets.py                       # into presets/current/
tools/pull_presets.py --out presets/backup  # into another folder
tools/pull_presets.py --allow-removed "PLA Matte - 0.4 HF"
```

It needs ssh access to the Bambuddy host (`proxmox-ubuntu`, change with
`--host`) and Bambuddy's API key in `~/.config/bambuddy/api-key` on that
host. It only reads (GET requests); the key stays on that host. The
files leave out ids, timestamps and version stamps, so a pull without
changes gives no diff, and any field that looks like a secret. If
anything fails nothing is written. Exit code 0 is a finished pull, 1 a
stopped one.

When a preset that has a file is no longer in the account, the pull stops
and names it: an account that lost presets must not empty the record of
them. For one that was deleted or renamed on purpose, pass its old name
with `--allow-removed`, once per preset; its file is then removed. The file
of a K-profile that is gone from the printer is removed without asking.

For up to 5 minutes after a preset was deleted, Bambuddy still lists it but
can't find it. The pull stops on it in the same way, also when it never had a
file, and the message says "just deleted". Pass `--allow-removed`, or run the
pull again later.

Test copies (below) are left out and named in the summary.

Orca stores only what a preset changes from the preset it inherits from,
so each file holds those changes plus `inherits`; the rest is Bambu's
stock value.

## orca-presets

`tools/orca_presets.py` works on the three places that hold the presets:
the Orca account (read through Bambuddy, as above), `orca-gui` (the
OrcaSlicer window on the home server, in
`~/orca-gui/config/user/<account id>/` there) and `presets/current/`. It
needs the same ssh access.

```sh
tools/orca_presets.py status
tools/orca_presets.py new-test "PLA Matte - 0.4 HF"
```

### status

Names every preset that is missing in a place or has another value there,
with the value in each place, what `orca-gui` still has to upload, and the
test copies. It only reads, and works while `orca-gui` runs.

A preset holds only what it changes from the preset it inherits from. The
account writes some values out all the same, such as retraction overrides
that are off, where `orca-gui` leaves them out. So a value that is left out
counts as the inherited one, from Orca's built-in preset or from a preset of
your own in between, and presets that mean the same are the same. Where such
a value does differ, `status` shows what the left-out one amounts to:

```
  filament_retraction_length
    account: nil,0.6
    orca-gui: not set (inherits nil,0.4)
    presets/current: nil,0.6
```

- `nil` for one nozzle in a file of `orca-gui` is the inherited value for
  that nozzle too: `245,255 (saved as nil,255, where nil is the inherited
  value)`. Only in the filament overrides of the printer's retraction, z-hop,
  wipe and ironing is `nil` a value of its own: the printer's value holds.
- One inherited value counts for every nozzle type (`245` is `245,245`), but
  only in the fields where Orca keeps one per nozzle type. In others, such as
  `nozzle_diameter`, a second value is a difference.
- The list of nozzle types (`filament_extruder_variant` and the like) is never
  inherited, since Orca reads a preset's values by its own list. A file or an
  older upload without the list is therefore a difference.
- `inherits` is compared itself, and each place's left-out values are those
  of the parent it names.
- When the inherited value is unknown, the difference is shown with "inherits
  an unknown value" and the reason below: a parent that is no built-in preset
  (renamed or removed in a newer Orca), or built-in presets that can't be
  read. "Orca's own default" is a value that no preset in the chain sets;
  those defaults are in no file.

The built-in presets are read from the container `orca-slicer-api`
(Bambuddy's slicer), which has them as JSON; `orca-gui` has them only as
binary files. `status` compares the binary files of the two, and says so
under the result when they differ or can't be compared: a value called the
same may then be another one in `orca-gui`. Bring both to the same version of
Orca to be sure.

| Exit code | Meaning |
|---|---|
| 0 | Every preset is the same in all three places. Waiting uploads and test copies don't change that |
| 1 | A preset differs or is missing somewhere |
| 2 | Something couldn't be read, or the tool itself failed, so nothing was compared |

- Bambuddy keeps its list of the account's presets for up to 5 minutes: a
  preset that was just uploaded can still be called missing in the account.
  Run it again later. One that was just deleted is still listed too, but can't
  be found: it is named as just deleted, and counts as missing in the account.
- An upload the account refused is not listed as waiting, since Orca doesn't
  write that down; the values that differ still show it.
- Fields that look like secrets are named but not compared, and their
  values never shown.

### new-test

Copies a preset of `orca-gui` to a new one there, so a value can be tried
without touching the real preset. The copy is called
`TEST <date>-<n> <preset name>`, e.g. `TEST 2026-12-22-1 PLA Matte - 0.4 HF`.
`orca-gui` must be stopped: Orca reads new files only when it starts, and
then uploads the copy to the account.

| Exit code | Meaning |
|---|---|
| 0 | The copy was written |
| 1 | Refused: `orca-gui` runs, or it has no such preset, or that one can't be copied; the message says which |
| 2 | Something couldn't be read or written, or the tool itself failed; the message says whether the copy may be there all the same |

It never writes over a file. `<n>` is the first number not used that day,
because the account doesn't take a new preset under a name that was deleted
from it. While a copy exists its number is known from the account and
`orca-gui`; after that only from its name in a commit (message or change, on
any branch) or in `SETTINGS-LOG.md`. So write the full name of every copy in
one of them before deleting it, also of a copy that failed.

## Tests

Python 3, standard library only:

```sh
tools/tests/run_parallel.py                                # the whole suite, on every core
python3 -m unittest discover -s tools -k allowed           # some of it by name, one at a time
```
