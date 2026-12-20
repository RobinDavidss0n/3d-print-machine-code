# Settings log

Every setting changed from the stock starting point, newest last, so
it's always clear what was changed, from what, and why.

## How to use it

- One line per changed setting, added when the change is made.
- **Preset**: the Orca preset name (or "start G-code" / "printer" for a
  change made in a file here or on the printer itself).
- **Old → new**: the value before and after. Stock values count as old
  values too.
- **Why**: what the change is meant to fix or improve.
- **Shown by**: the test print or print that showed the change was
  needed or that it works (its name, date, and a photo or notes if any).
  "pending" until a print has checked it.
- After changing presets in Orca, run `tools/pull_presets.py` and commit
  the log line together with the `presets/current/` diff.

## Log

| Date | Preset | Setting | Old → new | Why | Shown by |
|---|---|---|---|---|---|
| 2026-12-20 | all (Orca account) | all presets and printer K-profiles | backed up to `presets/2026-12-old/` | Start over from Bambu's system presets; the old presets held undocumented changes | — |
| 2026-12-20 | start G-code, all nozzles | machine start G-code | old custom files (2023-11-07 stock base plus changes) → `start/*.gcode`: Bambu stock (2025-10-31, OrcaSlicer 2.5.3) plus only the SteinWipe block | Known starting point; Bambu's newer stock changes come along | first start per nozzle, watched (pending) |
| 2026-12-20 | start G-code, all nozzles | textured plate offset (`G29.1 Z`) | 0.15: −0.07, 0.4 HF: −0.07, 0.6 HF: −0.09, 0.8 HF: −0.11 → −0.04 (stock) | Back to stock; retune from the first-layer test instead of carrying old values | first-layer test, 0.4 HF (pending) |
