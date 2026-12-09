"""SYNTHETIC taxonomy + response-time rules used only to generate the demo dataset.

!!! These categories, hours and safety flags are ILLUSTRATIVE. The official taxonomy and the
official response-time rules file supplied by the challenge must replace them
(see `data/rules/`, `ml/data_io.load_rules`). Nothing here is a statutory deadline.
"""
import pandas as pd

# type -> list of (sub_type, allowed_hours, is_safety, sampling_weight, median_ratio_of_allowed_time)
TAXONOMY = {
    "Supply Interruption": [
        ("No power in area", 8, 0, 5.0, 0.55), ("No power - single consumer", 12, 0, 3.0, 0.60),
        ("Frequent tripping", 24, 0, 1.2, 0.90), ("Single phase supply", 12, 0, 1.0, 0.70),
        ("Planned outage query", 24, 0, 0.5, 0.30)],
    "Voltage Problem": [
        ("Low voltage", 48, 0, 3.0, 1.00), ("High voltage / fluctuation", 48, 0, 1.5, 0.90)],
    "Billing": [
        ("Excess bill", 168, 0, 3.0, 0.80), ("Bill not received", 168, 0, 2.0, 0.50),
        ("Wrong tariff applied", 240, 0, 0.8, 1.00), ("Payment not updated", 120, 0, 1.5, 0.70)],
    "Metering": [
        ("Meter faulty", 120, 0, 2.0, 1.00), ("Meter stopped / not working", 120, 0, 1.5, 0.90),
        ("Meter reading dispute", 168, 0, 1.0, 0.80), ("Meter replacement request", 240, 0, 1.0, 1.10)],
    "Distribution Equipment": [
        ("Transformer failure", 48, 0, 2.0, 1.10), ("Transformer overload", 72, 0, 1.5, 1.20),
        ("Line sagging / damaged conductor", 72, 0, 1.5, 1.00)],
    "Safety Hazard": [
        ("Fallen / broken live wire", 2, 1, 2.0, 0.50), ("Sparking at pole or transformer", 4, 1, 1.8, 0.60),
        ("Leaning / damaged pole", 8, 1, 1.5, 0.80), ("Electric shock / earthing hazard", 4, 1, 1.0, 0.70)],
    "Street Light": [
        ("Street light not working", 72, 0, 3.0, 0.90), ("Street light burning in daytime", 72, 0, 1.0, 0.70)],
    "New Connection / Load": [
        ("New connection delay", 360, 0, 2.0, 1.00), ("Load enhancement", 360, 0, 1.2, 1.10),
        ("Name / ownership change", 360, 0, 1.2, 0.90)],
    "Service & Conduct": [
        ("Staff conduct", 168, 0, 1.0, 0.60), ("Delay in service by office", 120, 0, 1.5, 0.80)],
    "General Enquiry": [
        ("Information request", 72, 0, 2.0, 0.40), ("Other", 120, 0, 1.5, 0.80)],
}
TYPE_BASE = {"Supply Interruption": .27, "Voltage Problem": .10, "Billing": .17, "Metering": .10,
             "Distribution Equipment": .08, "Safety Hazard": .04, "New Connection / Load": .08,
             "Street Light": .06, "Service & Conduct": .04, "General Enquiry": .06}
TYPES = list(TAXONOMY)
INFRA_TYPES = {"Supply Interruption", "Distribution Equipment", "Safety Hazard", "Street Light", "Voltage Problem"}

CHANNELS = ["Toll-free 1912", "Web Portal", "Mobile App", "WhatsApp", "Office Walk-in", "Email"]
TARIFFS = ["Domestic", "Commercial", "Industrial (LT)", "HT Industrial", "Agriculture", "Public Utility"]


def rules_frame() -> pd.DataFrame:
    rows = []
    for t, subs in TAXONOMY.items():
        for s, h, saf, _w, _r in subs:
            rows.append({"complaint_type": t, "complaint_sub_type": s, "allowed_hours": h, "is_safety_critical": saf})
    return pd.DataFrame(rows)
