# Calibration results

The tuned values per nozzle and filament, from the calibration prints.
One row per nozzle × filament; fill in a value when its test is done and
log the matching preset change in `SETTINGS-LOG.md`. Leave a cell empty
until its test has been printed.

- **Temperature**: nozzle temperature from the temperature tower (°C).
- **Max volumetric speed**: from the max flow test (mm³/s).
- **Pressure advance**: K value from the pressure advance test.
- **Flow ratio**: from the flow ratio test.
- **Retraction**: length (mm) and speed (mm/s) from the retraction test.
- **Z offset / first layer**: textured plate offset in the start G-code
  and first layer result.

| Nozzle | Filament | Temperature | Max volumetric speed | Pressure advance | Flow ratio | Retraction | Z offset / first layer | Date | Notes |
|---|---|---|---|---|---|---|---|---|---|
| 0.4 HF | High Speed Matte PETG (white, AMS slot 1) | 245 | 27 | 0.02 | 0.93 | 0.4 mm, 30 mm/s (stock) | | 2026-12-22 | Print with `0.20mm High Speed Matte PETG - 0.4 HF` (overhangs, bridges). Strength, fit and supports not tested |
