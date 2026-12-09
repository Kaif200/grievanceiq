"""Central configuration for the GrievanceIQ ML pipeline."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data"
SYN_DIR = DATA_DIR / "synthetic"
RULES_DIR = DATA_DIR / "rules"
PROCESSED_DIR = DATA_DIR / "processed"
MODEL_DIR = ROOT / "models"
REPORT_DIR = MODEL_DIR / "reports"

SEED = 42

# Temporal split mandated by the challenge (month-aligned, end-exclusive).
TRAIN_START = "2025-04-01"
VAL_START = "2025-12-01"
TEST_START = "2026-02-01"
DATA_END = "2026-04-01"
# Last moment the dataset "knows" about. Complaints without a completion time at this
# moment are right-censored (unresolved), NOT completed observations.
OBS_CUTOFF = "2026-03-31 23:59:59"

# Canonical column names used everywhere downstream.
CANON = [
    "complaint_id", "channel", "submitted_at", "circle", "division", "subdivision",
    "section", "area_type", "tariff", "complaint_type", "complaint_sub_type",
    "status", "completed_at", "resolving_office",
]
INTAKE_COLS = ["complaint_id", "channel", "submitted_at", "circle", "division",
               "subdivision", "section", "area_type", "tariff"]
CAT_COLS = ["channel", "circle", "division", "subdivision", "section", "area_type", "tariff"]
LABEL_COLS = ["complaint_type", "complaint_sub_type", "status", "completed_at", "resolving_office"]

# Official column headers are inspected with `python -m ml.quality` and mapped here.
# Matching is case/space/underscore-insensitive. EXTEND THIS when the real headers differ.
COLUMN_ALIASES = {
    "complaint_id": ["complaint_id", "complaintid", "masked_complaint_id", "complaint_no", "id", "ticket_id"],
    "channel": ["channel", "complaint_channel", "mode", "source"],
    "submitted_at": ["submitted_at", "complaint_datetime", "date_time", "datetime", "created_at",
                     "registration_datetime", "complaint_date_time", "complaint_date"],
    "circle": ["circle", "circle_code", "circle_name"],
    "division": ["division", "division_code", "division_name"],
    "subdivision": ["subdivision", "sub_division", "subdivision_code", "sub_division_code", "subdivision_name"],
    "section": ["section", "section_code", "section_name"],
    "area_type": ["area_type", "rural_urban", "rural/urban", "ruralurban", "area", "rural_or_urban"],
    "tariff": ["tariff", "tariff_category", "consumer_category", "category_of_consumer", "tariff_cat"],
    "complaint_type": ["complaint_type", "type", "complainttype", "category", "complaint_category"],
    "complaint_sub_type": ["complaint_sub_type", "complaint_subtype", "sub_type", "subtype", "sub_category"],
    "status": ["status", "complaint_status"],
    "completed_at": ["completed_at", "completion_time", "completion_datetime", "closed_at",
                     "resolved_at", "completion_date", "completion_date_time"],
    "resolving_office": ["resolving_office", "office", "resolved_by_office", "resolver_office", "assigned_office"],
}
RULE_ALIASES = {
    "complaint_type": COLUMN_ALIASES["complaint_type"],
    "complaint_sub_type": COLUMN_ALIASES["complaint_sub_type"],
    "allowed_hours": ["allowed_hours", "response_time_hours", "sla_hours", "allowed_time_hours", "time_limit_hours",
                      "response_time", "allowed_time"],
    "is_safety_critical": ["is_safety_critical", "safety_critical", "safety", "is_safety"],
}

# Operational policy knobs (documented, adjustable, never presented as statutory).
RISK_BINS = [0.15, 0.35, 0.60]            # calibrated P(breach) -> Low/Medium/High/Critical
RISK_LABELS = ["Low", "Medium", "High", "Critical"]
AUTO_ACCURACY_TARGET = 0.95
MEDIUM_ACCURACY_TARGET = 0.80
SAFETY_RECALL_TARGET = 0.95
BREACH_RECALL_TARGET = 0.80
TOP_K = 3
