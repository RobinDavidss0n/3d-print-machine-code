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
| `end/end.gcode` | End G-code for every nozzle (Bambu stock + SteinWipe): wipes while hot and while cooling, so no string is left hanging | Every printer preset → Machine G-code → Machine end G-code |
| `steinwipe/custom.gcode` | The SteinWipe wipe cycle | Every printer preset → Machine G-code → Template Custom G-code |
| `steinwipe/filament-change.gcode` | Filament change with a wipe after the swap | Every printer preset → Change filament G-code |
| `steinwipe/notes.txt` | The three flag lines that switch SteinWipe on | Every printer preset → Notes, one per line |
| `presets/current/` | The Orca presets and printer K-profiles as they are now, written by `pull-presets` | — |
| `presets/calibration/` | The presets the calibration prints are sliced with, copied from the Orca on the home server; `pull-presets` doesn't touch them | — |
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

Test copies (`TEST <date>-<n> <preset name>`) are left out and named in the summary.

Orca stores only what a preset changes from the preset it inherits from,
so each file holds those changes plus `inherits`; the rest is Bambu's
stock value.

## Tests

Python 3, standard library only:

```sh
python3 -m unittest discover -s tools
```
