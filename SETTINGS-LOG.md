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
| 2026-12-20 | P1S 0.4 HF | nozzle type / nozzle HRC | stock P1S 0.4 → brass / 3 | Matches the fitted Revo nozzle | — |
| 2026-12-21 | High Speed Matte PETG - 0.4 HF | nozzle temperature (first and other layers) | 220 → 245 °C | Middle of the spool label's range for 100–300 mm/s; 235–245 looked about the same, 255 and up degrades | temperature tower 265–230 °C, 2026-12-20 |
| 2026-12-21 | High Speed Matte PETG - 0.4 HF | max volumetric speed | 16 → 27 mm³/s | Faults start at about 25 mm height = 32.5 mm³/s; about 15 % margin | max flow tests 5–25 (no faults) and 20–40 mm³/s, 2026-12-21 |
| 2026-12-21 | High Speed Matte PETG - 0.4 HF | pressure advance | off → on, 0.02 | 0.02 has a clean, closed tip; faint dents at 0.025 and clear splits from 0.03. Set in the filament preset, so it overrides the printer's stored K-profile | pressure advance pattern 0–0.06 step 0.005, 2026-12-21 |
| 2026-12-21 | High Speed Matte PETG - 0.4 HF | flow ratio | 0.95 → 0.93 | Smoothest top without gaps; 0.92 and 0.91 are slightly smoother but leave small gaps along the border | flow ratio test (Orca YOLO, 0.90–1.00 step 0.01), 2026-12-21 |
| 2026-12-22 | High Speed Matte PETG - 0.4 HF | retraction length | 0.4 mm, kept (stock) | No strings from 0.1 to 2.0 mm, only a wisp at 0 mm. Not lowered: the test towers print at 10 mm/s, and faster prints can string more | retraction test 0–2 mm step 0.1, 2026-12-21; a normal-speed print (pending) |
| 2026-12-22 | P1S 0.4 HF | machine end G-code, notes | Bambu stock → `end/end.gcode`, notes line `steinwipe_at_end` added | A string hung from the nozzle after every print: the stock code only turns the heater off after unloading, so the nozzle oozes while it cools. Now fan on and SteinWipe at once while hot, again at 35 and 75 °C below print temperature | overhang print, 2026-12-23: the long string is gone, but a curl stayed on the nozzle |
| 2026-12-23 | P1S 0.4 HF, High Speed Matte PETG - 0.4 HF | where they are kept | only in the home server's Orca, copied to `presets/calibration/` → the Orca account, as presets of their own beside the older `P1S - 0.4 HF`; the copies are removed | The account is what every Orca and Bambuddy read; no value changed. Pressure advance 0.02 is no longer written out, since it is Orca's default | compared value by value with the calibrated files; the sync was tried first with `TEST 2026-12-23-2 Bambu PLA Matte - HF nozzle` and `TEST 2026-12-23-3 Sync trial`, both removed |
| 2026-12-23 | P1S 0.4 HF | machine end G-code (`end/end.gcode`) | fan and first wipe after the unload, wipes at print temperature, −35 and −75 °C → fan on and −35 °C right after the cut, shake over the chute, one wipe while soft, one at −75 °C | About 20 s at full heat without fan during the unload let strings run out, and the first wipe folded them onto the nozzle | bridge test 1, 2026-12-23, printed with `TEST 2026-12-23-4 P1S 0.4 HF`: nozzle much cleaner. The printer accepts the lower temperature during the unload |
| 2026-12-23 | 0.20mm High Speed Matte PETG - 0.4 HF (new, based on `0.20mm Standard @BBL X1C`) | overhang speed 1/4, 2/4, 3/4, 4/4 | 0 / 50 / 30 / 10 → 100 / 25 / 15 / 5 mm/s, inner wall first kept | Cleanest underside, by a small margin over stock; outer wall first left more loose threads in both rows | overhang test 40–80°, 2026-12-22; tried in `TEST 2026-12-23-6 0.20mm High Speed Matte PETG - 0.4 HF`, removed |
| 2026-12-23 | 0.20mm High Speed Matte PETG - 0.4 HF | thick bridges, bridge flow | off, 1.0 → off, 0.9 | 0.9 was cleanest with and without thick bridges; 1.0 left holes in the 50 mm bridge, 0.8 was worst with thick bridges. The place on the plate may have played in: the middle copies came out best in both bridge tests | bridge test 1 (10–50 mm gaps), 2026-12-23, filament `TEST 2026-12-23-5 High Speed Matte PETG - 0.4 HF` |
| 2026-12-23 | 0.20mm High Speed Matte PETG - 0.4 HF, High Speed Matte PETG - 0.4 HF | bridge speed, overhang fan | 50 mm/s and 90 %, kept (stock) | 10, 20, 30, 75 and 100 mm/s with the fan at 100 % gave nothing better than 50 mm/s at 90 %; the lowest bridge lines hang a little either way | bridge test 2, 2026-12-23, filament `TEST 2026-12-23-5 High Speed Matte PETG - 0.4 HF` with the fan at 100 %; the test copies -4, -5 and -6 are removed |
