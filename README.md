# GrievanceIQ: Consumer Grievance Intelligence

Decision support for DISCOM complaint desks (Odisha Energy Innovation Hackathon 2027, Problem 6, team Xlerate).
From a complaint's intake details only (channel, time, location, rural/urban, tariff category) it predicts:

- what the complaint is about, and the office that should resolve it
- how long it will take, with an 80% range
- the chance it misses its response-time deadline, and how that risk grows as time passes
- whether it is safety-critical
- possible duplicates and suspected local outage clusters

**Humans stay in control.** Every output is a recommendation. Nothing is dispatched, merged or reassigned automatically.
Officer corrections go to a four-eyes review queue and are exported for retraining only after a second person approves.

## Measured results (validation only; hidden-test results are not claimed)
Offsets and thresholds were tuned on odd validation days and reported on even days. Validation is Dec 2025 - Jan 2026.

| Metric | Result | Reference |
|---|---|---|
| Type macro-F1 | 0.470 | 0.300 for the most-common-type-per-channel/area/category baseline |
| Routing accuracy | 98.6% | office is fixed by type in the data, so routing = type + mapping |
| Safe automation | 23.3% of complaints at 94.8% accuracy | threshold 0.768; just under the 95% target |
| Deadline breach flagged | 81% recall, 50% false-flag rate | AUC 0.72; deadlines use a provisional mapping of the official rules |
| Emergency recall | 82% with the safety flag (8.3% of complaints flagged for review); 66% at 5% load; 29% on the model's top pick alone | dedicated Emergency model; only 103 Emergency cases in the even-day check, so expect a few points of noise |
| Resolution time | MAE 89.8 h, median error 20.6 h | 105.2 h MAE for the global-median baseline |
| 80% interval coverage | 79% (on days not used to fit it) | ranges are wide because durations are heavy-tailed |

Detailed docs: [model card and evaluation](docs/MODEL_CARD.md) · [API reference](docs/API.md) · [business case draft](docs/business_case_draft.md) · [scripts](notebooks/README.md)

## Quick start
```powershell
# 1. Put the official files under data/official/statement_6 (never commit them), then build models and scored data (about 1 hour)
python -X utf8 -m ml.app_build
# 2. Backend (needs GIQ_DEMO_PASSWORD in .env; see .env.example)
python -m uvicorn backend.app.main:app --port 8000
# 3. Frontend
cd frontend; npm install; npm run dev        # http://localhost:5173
# Tests
python -m pytest tests
```
Docker (`docker compose up --build`, PostgreSQL + API + nginx) is provided but has not been run on the development machine.
Roles: `admin`, `supervisor`, `officer`, `analyst`; the demo accounts use the password from `.env`.

## Architecture
```mermaid
flowchart LR
  A[Intake details] --> B[Features: causal volume counts, gaps, label-history priors]
  B --> C[LightGBM type model + sub-type model]
  B --> D[Hours regressor + breach model]
  C --> E[Office mapping, safety flag, confidence tier]
  D --> F[Deadline rules, dynamic breach risk]
  C & D --> G[Explanations via TreeSHAP]
  E & F & G --> H[FastAPI + JWT/RBAC + audit log]
  H --> I[React dashboards]
  I --> J[Officer override] --> K[Four-eyes review] --> L[Approved feedback export]
```

| Folder | Contents |
|---|---|
| `ml/` | feature pipeline, training, scoring, rules, clustering and duplicate detection |
| `backend/` | FastAPI app, security, database models, routers |
| `frontend/` | React + TypeScript + Tailwind + Recharts dashboards |
| `database/`, `docker/` | PostgreSQL schema, Dockerfiles, nginx |
| `tests/` | unit tests (causality, no label leakage, rules, risk) and API tests (auth, RBAC, throttling, predict, feedback) |
| `docs/` | business case draft |

## Model card
- **Type model:** LightGBM multiclass with square-root class weights, plus per-class log-offsets tuned for macro-F1. Features come from past data only: rolling complaint counts at 15 minutes to 90 days, gap since the previous complaint, and label history from earlier months. No future information is used.
- **Safety model:** a dedicated LightGBM Emergency-vs-rest model. A complaint is flagged if the model's top pick is Emergency or its Emergency score passes a threshold set on odd validation days.
- **Hours model:** LightGBM L1 on log1p of the duration. Intervals use log-residual quantiles per predicted type, fitted on odd validation days.
- **Breach model:** deadlines come from the official response-time rules file through a provisional sub-type mapping. Probabilities are isotonic-calibrated. Dynamic risk is a conditional-survival estimate anchored to that probability. Emergency has no rule, so it gets priority handling instead of a deadline.
- **Clusters and duplicates:** DBSCAN on time and sub-division position, with a Poisson-surprise score. Clusters are always "suspected, unverified". A duplicate is a same-section, same-type repeat within 6 hours, and it is linked, never deleted.
- **Escalation risk** is a transparent heuristic, because the data has no escalation labels.
- **Explanations** are TreeSHAP contributions in plain words. They are associations, not causes.

## Limitations
- No complaint text and no coordinates exist in the data, so there is no language task and the geographic view uses coded areas.
- Office is almost fully determined by type, so routing accuracy mostly reflects the type model.
- Emergency is rare and weakly predictable from intake details. Recall comes from a review-load policy (about 8% of complaints flagged), and a person reviews every flagged case.
- Deadline mapping from sub-type to hours is provisional. Verify it against the regulator's rules before any real use.
- Reduction in resolution time, duplicates, escalations and officer time cannot be measured offline and needs a pilot.
- The three voltage sub-types (Low Voltage, Voltage Fluctuation, High Voltage) are essentially unpredictable from intake details: the model is no better than always guessing Low Voltage (about 58% accuracy). A dedicated classifier with section history added only about 0.02 balanced accuracy, within noise, so it was not adopted. Treat these predictions as suggestions for an officer to confirm.
- Hidden-test performance is unknown. The organisers hold the answers.
- Docker setup is untested locally. Demo passwords are for local use only.

## Data handling
The official data is masked and under NDA. Use it only for the Challenge. It, the derived models, scored files and predictions are git-ignored.
Delete them by 31 Jan 2027. The synthetic generator in `ml/synth.py` is a legacy prototype with a different schema; its output is marked synthetic.

## 3-minute demo script
1. **Command centre (30 s):** replay the validation months with the simulated clock. Point at open complaints, high-risk open, safety flags, and the 23.7% automation share.
2. **Prediction Workspace (60 s):** enter a Call Centre complaint for a section at an evening time and press Predict. Show type and confidence, office, hours with interval, breach risk and the dynamic-risk curve, the duplicate check, the explanation, and the "officer confirmation required" panel. Then "Predict & log to dashboard".
3. **Safety and Complaint Intelligence (30 s):** safety-flagged queue, confidence tiers, the complaint drawer with its explanation.
4. **Review (30 s):** an officer corrects a type, a supervisor approves it (four-eyes), and the entry appears in the approved export. Show the audit log as admin.
5. **Model Lab and Impact (30 s):** metrics against baselines with the caveats, then the cost calculator: every input is an editable assumption.
