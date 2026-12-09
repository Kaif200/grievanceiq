# Model card and evaluation report: GrievanceIQ

**All results are on the validation months (Dec 2025 - Jan 2026).** Models were trained on Apr - Nov 2025.
Offsets and thresholds were fitted on odd days and reported on even days. Hidden-test (Feb - Mar 2026) performance is unknown, because only the organisers hold those answers.
The models that score the hidden months are refit on Apr - Jan.

## Intended use
Decision support for complaint-desk officers: suggest a type, office, priority and expected time, and warn about deadline risk, safety cases, repeats and possible local outages.
Not for automatic dispatch, disciplinary use or any decision about an individual consumer.

## Data
Official masked complaints for Apr 2025 - Mar 2026 (742,132 train, 91,685 validation, 122,466 test rows), with the response-time rules reference file.
Inputs: channel, date and time, circle, division, sub-division, section, rural or urban, tariff category. There is no complaint text and no coordinates.
The data is under NDA, stays outside git and must be deleted by 31 Jan 2027.

## Models
| Task | Model | Notes |
|---|---|---|
| Complaint type (7 classes) | LightGBM multiclass, square-root class weights | per-class log-offsets tuned for macro-F1 |
| Sub-type (11 classes) | LightGBM multiclass | nested under type |
| Office | type → office mapping | office is fixed by type in the training data |
| Resolution hours | LightGBM, L1 loss on log1p(hours) | 80% range from log-residual quantiles per predicted type |
| Deadline breach | LightGBM binary per sub-type deadline, isotonic-calibrated | deadlines from the rules file through a provisional sub-type mapping; Emergency has none |
| Dynamic risk | conditional-survival estimate anchored to the calibrated probability | rises as the deadline approaches |
| Safety (Emergency) | dedicated LightGBM binary + top-pick union | threshold from odd validation days |
| Duplicates | same section, earlier complaint within 6 h, same predicted type, time-decayed score | linked, never merged or deleted |
| Outage clusters | DBSCAN on time and coded sub-division position, Poisson-surprise score | always "suspected, unverified" |
| Escalation risk | transparent heuristic | the data has no escalation labels |
| Explanations | TreeSHAP in plain words | associations, not causes |

**Features (73), all from the past only:** rolling complaint counts per section, sub-division and division at 15 minutes to 90 days; same-channel counts; gaps since the previous complaint; surge and trend ratios; calendar fields; smoothed label history from earlier months only. Unit tests check that appending a future row changes nothing and that a label from the same or a later month never leaks in.

## Results (validation, even days)
| Measure | Model | Baseline |
|---|---|---|
| Type macro-F1 | 0.470 | 0.300 (most common type per channel x area x category) |
| Type accuracy | 67.9% | 57.8% |
| Type balanced accuracy | 46.9% | |
| Sub-type accuracy / macro-F1 | 66.5% / 0.314 | 57.2% / 0.191 |
| Sub-type balanced accuracy | 31.3% | |
| Routing (office) accuracy | 98.6% | |
| Emergency recall, safety flag | 81.6% at 8.3% of complaints flagged | 0% for the baseline |
| Emergency recall, top pick only | 29.1% | |
| Safe automation | 23.3% of complaints at 94.8% accuracy (confidence >= 0.768) | |
| Breach flagged in advance | 81% recall, 50% false-flag rate, AUC 0.72 | |
| Resolution time | MAE 89.8 h, median error 20.6 h | 105.2 h (global median) |
| 80% interval coverage | 79% | |
| Duplicate flags | 19.9% of validation complaints flagged; 77% of flagged pairs share a true sub-type | no duplicate ground truth |
| Outage clusters | 1,481 suspected clusters on validation; 52% of complaints inside them are true Area outages, against 18% outside | no outage ground truth |

## Limitations and risks
- **Safety:** Emergency is about 0.2% of complaints. Recall comes from flagging about 8% of complaints for human review, and the validation check has only 103 Emergency cases, so expect a few points of noise.
- **Voltage sub-types** (Low Voltage, Voltage Fluctuation, High Voltage) are no better than always guessing Low Voltage. Officers must confirm them.
- **Safe automation** reaches 94.8%, just under the 95% target. It is not claimed as 95%.
- **Resolution time** is heavy-tailed (median about 25 h, 90th percentile about 700 h). Averages are dominated by a few very long cases.
- **Deadlines** use a provisional mapping of the official rules. Verify before real use.
- **Drift:** complaint volume halves from Nov 2025. Retrain and re-check thresholds on fresh months before any deployment.
- **Not measurable offline:** resolution-time reduction, fewer duplicates or escalations, and officer time saved. These need a pilot.

## Human control, security and privacy
- Every output is a recommendation. Officer overrides go into a four-eyes review queue and are exported for retraining only after a second person approves.
- Passwords are hashed with bcrypt. Sessions are revocable. Failed logins are throttled. Every login, prediction, feedback and review is written to an audit log. Role checks are enforced on the server.
- Masked data only. There is no attempt to identify consumers, and the whole stack runs on the utility's own servers.
- Never claim hidden-test accuracy from these numbers.
