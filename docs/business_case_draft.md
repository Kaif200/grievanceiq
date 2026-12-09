# GrievanceIQ business case: DRAFT for the Stage 1 deck

Every figure below is an **assumption**, not a measured result. Replace the rates with your own or the utility's numbers.
The same arithmetic is in the app's Impact page (`POST /api/impact/cost`), so judges can change the inputs.

## Who pays, and how
- **Payer:** a DISCOM's consumer-service or IT department. Cost is a yearly licence/support fee plus a one-time integration fee.
- **Cash flow:** the one-time integration cost is paid in year 0. Savings come from year 1 as officer time and avoided penalties.
- **Data and hosting:** runs on the utility's own servers on masked data. No consumer data leaves the utility.

## Shared assumptions (3-year horizon, rupees)
| Item | Value |
|---|---|
| Officer cost | ₹250 per hour |
| Manual triage time | 3 min per complaint |
| Complaints automated (High-confidence tier) | 15–25% (**replace with the measured figure from the Model Lab once the final run completes**) |
| Misrouted complaints today | 5–6%; the system fixes 30–40% of them; each rework takes 30 min |
| Penalty or compensation per breached complaint | ₹300 (**verify against the regulator's standards of performance**) |
| Complaints with a penalty avoided | 0–1% |

## Scenarios (arithmetic on the assumptions above)
| Scenario | Complaints/yr | Annual saving | Annual cost | One-time cost | Net/yr | 3-yr ROI | Payback | IRR | Cost per 1,000 complaints |
|---|---|---|---|---|---|---|---|---|---|
| Pilot, 1 circle, conservative (no penalty benefit) | 1.5 lakh | ₹5.6 lakh | ₹9.0 lakh | ₹8 lakh | -₹3.4 lakh | -52% | none | n/a | ₹6,000 |
| Pilot, 1 circle, base | 1.5 lakh | ₹10.5 lakh | ₹9.0 lakh | ₹8 lakh | ₹1.5 lakh | -10% | about 64 months | -24% | ₹6,000 |
| DISCOM-wide, conservative | 10 lakh | ₹37.5 lakh | ₹19.0 lakh | ₹12 lakh | ₹18.5 lakh | 63% | about 8 months | 143% | ₹1,900 |
| DISCOM-wide, base | 10 lakh | ₹91.2 lakh | ₹24.0 lakh | ₹12 lakh | ₹67.2 lakh | 226% | about 2 months | 558% | ₹2,400 |

Annual cost = servers ₹3 lakh + support ₹6 lakh + licence (₹0 in the pilot, ₹10 lakh conservative, ₹15 lakh base).

## What this says
- **A one-circle pilot does not pay for itself.** Present the pilot as a subsidised MVP: ₹8 lakh setup plus ₹9 lakh a year, offered at cost.
- **The case rests on scale.** It works across a whole DISCOM.
- **The IRR is dominated by a small setup cost.** Quote the ROI, payback and cost per 1,000 complaints. Use the IRR only with the caveat that it depends on the assumptions.
- **Penalties are the least certain benefit,** because the data holds no penalty or escalation records. Show the conservative case first.

## Suggested deck wording
- **MVP scope:** one division, 8–10 weeks, human approval on every recommendation, shadow mode first.
- **MVP cost:** ₹8 lakh one-time (integration with the complaint system, security review, training).
- **Headline:** "DISCOM-wide: ₹19–24 lakh a year to run, ₹37–91 lakh a year saved on stated assumptions; payback 2–8 months."
- **Footnote:** "Assumption-based, to be validated in the pilot."
