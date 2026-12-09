# API reference

Base path `/api`. Interactive docs: `http://localhost:8000/docs` (FastAPI).
All routes except login need `Authorization: Bearer <token>`. Roles: `admin`, `supervisor`, `officer`, `analyst`.
Most dashboard routes take `period=val|test|live`. `val` replays the validation months with a simulated clock (`asof`). `test` shows predictions only. `live` shows officer-entered demo complaints.

| Method and path | Who | Purpose |
|---|---|---|
| `POST /auth/login` | anyone | Username and password → token. Five failures per 15 minutes lock that user and address out (HTTP 429). |
| `POST /auth/logout` | signed in | Revokes the server-side session. |
| `GET /auth/me` | signed in | Current user and role. |
| `GET /meta` | signed in | Channels, categories, segments, complaint types and the circle → division → sub-division → section tree. |
| `POST /predict` | officer, supervisor, admin | Scores one complaint from intake details. Returns type, confidence, sub-type, office, hours with an 80% range, deadline, breach probability and dynamic-risk curve, safety flag, priority, duplicate and cluster checks, explanations and the reasons a human must approve. `submit=true` also saves it as an officer-entered complaint. |
| `GET /dashboard/summary` | signed in | Command Centre figures (open at the simulated clock, high-risk open, overdue, safety flagged, automation share). |
| `GET /dashboard/trends`, `/categories`, `/heatmap`, `/efficiency` | signed in | Chart data. |
| `GET /complaints` | signed in | Filterable, paged list. |
| `GET /complaints/{id}` | signed in | One complaint with its explanation. |
| `GET /safety` | signed in | Safety-flagged and high-risk open queues, and recall versus review load. |
| `GET /geo`, `/offices`, `/clusters` | signed in | Coded-area view, office performance, suspected outage clusters. |
| `GET /models/report` | signed in | Validation report used by the Model Lab. |
| `GET /impact` | signed in | Measured results and what cannot be measured offline. |
| `POST /impact/cost` | signed in | Cost, ROI and payback arithmetic on **your** assumptions. |
| `POST /feedback` | officer, supervisor, admin | Officer correction or confirmation: accept, correct type, change office, override priority, confirm duplicate or cluster, record outcome. |
| `GET /feedback` | signed in | Feedback entries and their review status (`status` filter). |
| `POST /feedback/{id}/review` | supervisor, admin | Approve or reject. Four-eyes rule: the creator cannot review their own entry. |
| `GET /feedback/export-approved` | supervisor, admin | Approved corrections for retraining. |
| `GET /audit` | admin | Audit log of logins, predictions, feedback and reviews. |

Responses never contain consumer names or addresses, because the data is masked.
Nothing in the API dispatches, reassigns or closes a complaint.
