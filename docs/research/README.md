# AF research documentation

These documents cover the Canon EOS R5 Mark II Servo AF research: the screen tests with the bird-simulation pages, the park field session and the EVF measurements. They summarise the reports in `docs/` as of 2026-09-25 and explain how to continue the work. The CR3 viewer is documented separately (`../viewer/README.md`, `../VIEWER-HANDOFF.md`). Installation is in [`../INSTALL.md`](../INSTALL.md).

**About the raters.** The blind raters in the field work (stage 1 R1–R4, stage 2 S1–S4, perched Q1–Q4, re-rate T1–T3) were all Claude agents, not people. Their ratings are agent ratings and are never human ground truth. The only human ratings are the user's own (the anchor set in `../SHARPNESS-V2.md` and the viewer's `ratings_user.csv`). Some older reports said "human ratings" for agent ratings; `../FIELD-SHARPNESS-GT.md` has been corrected, and any other such wording is wrong.

## Reading order

| # | Document | What it gives you |
|---|---|---|
| 1 | [OVERVIEW.md](OVERVIEW.md) | The question, the three strands (screen, field, EVF), the pipeline and the state of knowledge in one page |
| 2 | [RESULTS.md](RESULTS.md) | Every finding, marked confirmed, weakened or refuted, with exact numbers and the report each comes from. It also lists which numbers were re-run for this documentation |
| 3 | [METHOD.md](METHOD.md) | Rig, test pages, how the screen gives ground truth, the metrics and the statistics practice (the lessons learned the hard way), plus a power guide |
| 4 | [RUNBOOK-TS-AD.md](RUNBOOK-TS-AD.md) | Step by step for the next TS and A/D tests, with every command checked in a fresh environment |
| 5 | [TOOLS.md](TOOLS.md) | What each script in `core/` does, its options and how it was checked against the original scripts |
| 6 | [DATA.md](DATA.md) | Where the data is, every column of `bird_frames.csv` and the lens CSV, known data defects and the batch inventory |

To run a new TS or A/D test, read OVERVIEW, RUNBOOK and TOOLS, and use METHOD §5 when you plan the statistics.

## The original reports

The documents above are summaries. The reports stay the record, and where a summary and a report disagree, the validation report wins.

**Screen tests**
- `../AF-TESTS.md`: test design and the shooting protocol.
- `../AF-FINDINGS.md` and `../AF-VALIDATION.md`: the main findings and recommendations, and their validation.
- `../AF-THEORIES.md`: the theories tested.
- `../AF-WOBBLE-OUTLIERS.md` and `../AF-WOBBLE-VALIDATION.md`: focus wobble, glare and moiré, outliers.
- `../AF-FABLE-REVIEW.md`: review of the A/D "no effect" claim.
- `../AF-BATCH13-ANALYSIS.md` and `-VALIDATION.md`: A/D on erratic flight.
- `../AF-BATCH14-ANALYSIS.md` and `-VALIDATION.md`: A/D dart stalls.
- `../AF-BATCH15-ANALYSIS.md` and `-VALIDATION.md`: TS twig replication.
- `../AF-SPEEDUP.md`: `af_bird.py` performance.
- `../CANON-AF-GUIDE-NOTES.md`: Canon's AF guide against the evidence.

**Field and sharpness**
- `../FIELD-TEST-1.md`: the park test plan.
- `../FIELD-PARK1-*.md` and their validations: the park session analyses (these use agent ratings).
- `../AF-FIELD-TOOLS.md`: `af_field.py`.
- `../SHARPNESS-V2.md`, `../SHARPNESS-AUDIT.md` and `../FIELD-SHARPNESS-GT.md`: the sharpness measures.

**EVF**
- `../FINDINGS.md`: EVF frame-rate behaviour.

**Handoffs**
- `../HANDOFF.md`: the research log.
- `../VIEWER-HANDOFF.md`: the viewer.

`analysis-scripts/` holds the one-off scripts and their text outputs, one folder per report. `core/` holds the maintained tools.
