# Notebooks

The analysis lives in runnable scripts so every number can be reproduced from the command line.
Run them from the repository root with `python -X utf8 -m <module>`.

| Module | What it does |
|---|---|
| `ml.official_baseline` | data loading, the simple baseline and a first LightGBM |
| `ml.official_pipeline experiment` | feature pipeline, type and hours models, offset tuning on validation |
| `ml.official_pipeline final` | refit on Apr - Jan and write the submission CSV |
| `ml.app_build` | build the eval and final bundles, scored files, clusters and `report.json` |
| `ml.fix_intervals` | recalibrate the 80% resolution-time range |
| `ml.upgrade_safety` | dedicated Emergency model and safety threshold |
| `ml.subtype_report` | sub-type and balanced-accuracy detail |
| `ml.safety_exp`, `ml.voltage_exp` | experiments: Emergency model choice, and voltage sub-types (not adopted) |

`ml/synth.py` and the data under `data/synthetic/` are an early prototype with a different schema. They are marked synthetic and are not used for any reported result.
