# Results: validated, weakened and refuted

This page summarises the results with their validation status. Every number comes from the report linked in the Source column. The canonical list of screen-test findings is `../../notes/AF-FINDINGS.md` (F1–F29), and this page does not replace it. Where a number was re-run with the tools in `core/` for this documentation, the page says so.

Status words:
- **confirmed**: an independent validator re-derived the claim.
- **confirmed\***: confirmed with corrected numbers.
- **weakened**: the direction holds but the claim is not solid, or it is confounded.
- **refuted**: wrong as first stated.
- **lead**: exploratory and unconfirmed.
- **null**: no effect found, with the stated power.

Rater provenance: every blind rater in the park work (R1–R4, S1–S4, Q1–Q4, T1–T3, V) is a Claude agent. Their ratings are **agent ratings**, not human ground truth. `../../notes/FIELD-SHARPNESS-GT.md` once called them "human"; it now carries a correction. The only human ratings are the user's own anchor set in `../../notes/SHARPNESS-V2.md`.

## 1. How the camera fails (screen tests)

| # | Finding | Key numbers | Status | Source |
|---|---|---|---|---|
| F1 | The limit is subject tracking, not the Servo settings | Box trails the bird by 24–50 ms (61–64 ms flat screen); later freezes in 30–88 % of takeoffs; leaves the bird at ~275–335 ms | confirmed\* | `../../notes/AF-FINDINGS.md`, `../../notes/AF-VALIDATION.md` |
| F2 | The frozen box is real | Lens moves a median 7.5 mm while the head moves 80 mm; onset slope 1.01 against time since takeoff; 3 of 253 recover | confirmed\* | same |
| F3 | The lens focuses on the box, not the bird | Focus − box 0 to −9 mm in every series. Exception: sharp depth reversals (see F24) | confirmed | same |
| F4 | The miss changes sign with direction | Approaching: focus 19–32 mm behind the head; receding: 23–50 mm in front. A fixed time lag | confirmed\* | same |
| F5 | The bird goes soft within ~150–290 ms of takeoff | 148–221 ms by first soft still, 167–287 ms by two in a row; ~140 ms fast, ~350 ms slow | confirmed\* | same |
| F6 | Takeoff type matters far more than any setting | In focus at 200–400 ms: slow 62–84 %, fast 0–5 % | confirmed | same |
| F7 | A head box keeps focus better than a body box | Receding: head 57 % vs body 31 % in focus at 100–300 ms | confirmed | same |
| F8 | Frozen boxes cause the late soft stills | During a freeze, focus is a median 81 mm from the head | confirmed | same |

## 2. What the settings do (screen tests)

| # | Finding | Key numbers | Status | Source |
|---|---|---|---|---|
| F9–F12, F14, F16 | Presets, A/D (flying away, TS 0) and Case Auto show no effect on clean takeoffs | A/D +2 − −2: +4 points [−23, +33]; all preset p ≥ 0.08; the batch 6 A/D +1 → +2 gain (+11 points, p 0.14) was noise | confirmed (low power, ±25 points) | `../../notes/AF-FINDINGS.md` |
| F13 | "Higher TS drops the bird at a twig" (batch 7: 6/16 vs 0/16) | TS was shot in time order; old data alone p = 0.20 | **refuted** (not replicated, F25) | `../../notes/AF-VALIDATION.md`, `../../notes/AF-BATCH15-VALIDATION.md` |
| F15 | Twigs cost tracking at every TS | 0–6 of 16–18 crossings kept vs ~10 predicted | weakened | `../../notes/AF-FINDINGS.md` |
| F17 | TS +1 / A/D +2 is not "erratic" on screen | Perched jitter 0.008 vs 0.027 body heights per still | confirmed | same |
| F23 | On erratic flight A/D −2 and +2 give the same sharpness (batch 13) | In focus, box on: +2 − −2 = −0.0 points, 90 % CI [−3.9, +4.3]; mean \|err\| −1.9 mm, 90 % CI [−3.9, −0.2]; equivalent within ±5 points / ±5 mm. The earlier "A/D −2 is 8 points better" was a DOF artefact. The mid-air-stop overshoot lead did not replicate (+2.6 mm [−3.4, +9.0]) | confirmed; "same" narrowed to these two measures | `../../notes/AF-BATCH13-ANALYSIS.md`, `../../notes/AF-BATCH13-VALIDATION.md` §1–2 |
| F24 | A/D −2 lets the lens hang back longer after a sharp near-side depth reversal | See the table below | **lead** | `../../notes/AF-FINDINGS.md`, `../../notes/AF-BATCH14-ANALYSIS.md`, `../../notes/AF-BATCH14-VALIDATION.md` |
| F25 | TS −2 and +2 hold the bird through a same-plane twig equally (batch 15, interleaved, pre-declared) | TS −2 27/38 (71 %) vs TS +2 26/42 (62 %); MH RD +7.0 points [−11.5, +25.5]; exact stratified p 0.599; OR 1.47 [0.46, 4.82]; excludes effects above ~25 points; launch box on the bird 80/80 | confirmed | `../../notes/AF-BATCH15-ANALYSIS.md` §3, `../../notes/AF-BATCH15-VALIDATION.md` §1 |

**F24 in numbers** (focus − head along the new direction, 100–400 ms after each near-side turn, per takeoff; + means +2 is closer to the bird):

| Batch | Contrast | Dot strip | Lens distance (tag 0x4058) |
|---|---|---|---|
| 14 | +2 vs −2 | +18.5 mm [+2.5, +33.6] (block permutation p = 0.125) | +16.6 [+2.2, +30.0] |
| 13 | +2 vs −2 | +16 [−3, +38] | +10.9 [−6.3, +32.5] |
| 11 | +2 vs 0 | +10 [−5, +23] | +4.3 [−15.4, +21.2] |

- **Stall rate, batch 14** (pre-registered rule P): A/D −2 14/44 vs +2 7/45.
  - RD −16.3 points, Newcombe [−32.9, +1.5]; Fisher p 0.085.
  - Exact block permutation (48,620 assignments) p 0.197.
  - The validator's gap-bridged edge-floor variant gives 14 vs 8, p 0.146. Posterior P(−2 worse) ≈ 0.9 (`../../notes/AF-BATCH14-VALIDATION.md` §1).
- **Far-side turns** show nothing: +0.7 mm [−6.3, +7.5].
- **Status:** a lead. It is measured on the same flights that raised the question. It fits Canon's description of A/D, and no screen metric shows a cost for +2.

**Reproduced for this documentation.** The tools in `core/` were re-run on the stored `bird_frames.csv` files, with the report's seeds:
- `af_reversal.py` gives the batch 14 strip value +18.5 [+2.5, +33.6] and all three lens values exactly.
- On the edge-fixed CSVs with `--accept-edge` it gives the point estimates +15.9 (batch 13) and +9.7 (batch 11), which the table above rounds to +16 and +10.
- `af_stall.py` gives the batch 14 table of `analysis-scripts/opus14/primary14.txt` exactly (the analyst's version: S_floor 14 vs 9).
- `af_stall.py` on batch 13 with A/D −2 vs +2 gives P 4/26 vs 0/18, Fisher p 0.133, on the pre-fix CSV, and 2/26 vs 0/18, p 0.505, on `bird_edgefix_frames.csv`. This matches `../../notes/AF-BATCH14-VALIDATION.md` §3.
- `af_twig.py` gives the batch 15 primary above exactly.
- `af_depth.py` gives every line of `analysis-scripts/opus13/a13.txt`.

The commands are in [RUNBOOK-TS-AD.md](RUNBOOK-TS-AD.md).

## 3. Setup, method and tools

| # | Finding | Key numbers | Status | Source |
|---|---|---|---|---|
| F19 | Strip focus follows the lens-reported distance with a constant offset | r = 0.90, −67 mm; "agrees within 5 cm steps" refuted | confirmed\* | `../../notes/AF-VALIDATION.md` (F17 there) |
| F21, F22 | Approaching layout gives mostly body boxes; second bird never took the box on the turned monitor | Head box 12–39 % approaching vs 86–100 % receding; second bird 0–2 % | confirmed | `../../notes/AF-FINDINGS.md` |
| F26 | In-flight lens wobble is real lens motion, not moiré or glare | Perched: no wobble (0 zig-zags in 720 windows). In flight: episodes in 31–62 % of takeoffs, ~0.36 per second; lens tag alternates in 63 % [56, 72] of fast zig-zag windows vs 11 % elsewhere; onset hazard lower in focus 0.51 [0.40, 0.66]. No TS or A/D effect | confirmed (claim 3, box-flip coincidence, weakened to +10 points over chance) | `../../notes/AF-WOBBLE-OUTLIERS.md`, `../../notes/AF-WOBBLE-VALIDATION.md` |
| F27 | Tag 0x4058 is the lens focus distance with ~1 mm steps | r ≈ 0.99 with the strip; lags 2.5 stills (bracket 2.0) in every batch, CR3 = JPEG | confirmed | `../../notes/AF-WOBBLE-VALIDATION.md` §8 |
| F28 | In-camera M JPEGs are good enough | Strip ok 96.3 %, perched SD 2.2–2.5 mm; 6.9 MB vs ~25 MB | confirmed (cross-session only) | `../../notes/AF-BATCH15-VALIDATION.md` |
| F29 | `af_field.py` works on box and lens data; its sharpness score only works within a burst | Screen AUC 0.93 (0.97 within a takeoff); head/body 97.7 %; frozen recall 0.78, precision 0.39–0.64; 65–85 files/s at `-j16` | confirmed; the within-burst claim is validated at ISO 800–2000 only | `../../notes/AF-FIELD-TOOLS.md`, `../../notes/SHARPNESS-AUDIT.md` |

## 4. Park field session (2026-09-24, RF100-500)

All ratings below are agent ratings.

| Topic | Result | Status | Source |
|---|---|---|---|
| TS primary (phase B): head-sharp share t0…t0+14, TS +2 − TS −2 | +2.6 points [−24.9, +27.8], p 0.857; 18 vs 8 takeoffs, 7 vs 3 runs; MDE ≈ 39 points (validator ≈ 42). Rating noise attenuates differences by √κ ≈ 0.5–0.75. A TS −2 advantage > ~25 points is excluded, a TS +2 advantage up to ~30–40 points is not | numbers confirmed exactly; conclusion = underpowered null | `../../notes/FIELD-PARK1-ANALYSIS.md` §8, `../../notes/FIELD-PARK1-PHASEB-VALIDATION.md` |
| Box endpoint, TS | −0.179 [−0.372, +0.018], p 0.081; carried by one run with the 1.4× extender | "not established either way" | same |
| Perched baseline E1 | Head sharp with the box on the bird: 0.727 [0.676, 0.775] (114 bursts / 18 runs); head box 0.772, body box 0.642 | confirmed | `../../notes/FIELD-PARK1-PERCHED.md` §6, `../../notes/FIELD-PARK1-PERCHED-VALIDATION.md` |
| Perched TS contrast C5 | −4.7 points [−18.4, +10.1], exact p 0.58 | null (low power) | same |
| Box off vs on, perched (E3) | −0.360 → validator −0.296 [−0.510, −0.033], within-burst p 0.10 | weakened to a lead | same |
| Lens steady on perched birds | Median SD 0.21 DOF; ≥ 1 DOF off in 6 % [3, 9] of frames; excursions leave the bird (0.75 "away") | confirmed | `../../notes/FIELD-PARK1-LENS.md`, `../../notes/FIELD-PARK1-LENS-VALIDATION.md` |
| Lens TS contrast | +0.06 /s [−0.47, +0.56], p 0.84; scene-stratified −0.12 /s, p 0.55 | null | same |
| Box detection and failure | Detection 95 % [91, 99]; square box on eye 45 %, head 25 %; box survival S3 0.58 → S14 0.25 | confirmed | `../../notes/FIELD-PARK1-BOX.md`, `../../notes/FIELD-PARK1-BOX-VALIDATION.md` |
| Box flicker 4.1 /s in flight | 2.84 /s with the exact-square rule; perched = flight | **refuted** (tool bug, below) | same |
| A/D and lens hunting (phase A) | A/D 0 − A/D +2 = +0.41 [−0.58, +1.66], p 0.37; one run | lead, not supported | `../../notes/FIELD-PARK1-ANALYSIS.md` §3 |

**Tool bug found by the park validation.** `field/burst.py` `box_kind` counts boxes with |w − h| ≤ 2 % as head boxes. Canon's head box is exactly square, so 207 near-square body boxes were miscounted and in-flight flicker was inflated by ~45 % (`../../notes/FIELD-PARK1-BOX-VALIDATION.md`).

## 5. Sharpness measures (field tool)

| Result | Numbers | Source |
|---|---|---|
| `es` against park agent ratings | AUC 0.752 [0.701, 0.800]; drops from 0.841 (ISO ≤ 1600) to 0.652 (ISO ≥ 6400) | `../../notes/FIELD-SHARPNESS-GT.md` |
| `es` against the user's own ratings (anchor2, 112 frames) | es 0.828 [0.738, 0.905] vs edge-width `w_at25` 0.716 [0.620, 0.813]; es cut 0.187 gives balanced accuracy 0.77 [0.69, 0.86] | `../../notes/SHARPNESS-V2.md` |
| Strip robustness to noise | 95th-percentile \|focus error\| 0.40–0.66 mm with noise up to 12 grey levels | `../../notes/SHARPNESS-AUDIT.md` |

## 6. EVF (viewfinder) behaviour

From `../../notes/FINDINGS.md` (2026-09-23, phone at 240 fps on a 240 Hz clock page):
- The EVF runs at 120.2 Hz idle and during AF-ON.
- It runs at 60 Hz during any still capture and with pre-capture armed.
- Blackout-free off adds a start blackout of 38–54 ms.
- Preview exposure is about 1/120 s idle and about 1/240 s while capturing, whatever the shutter setting.

## 7. Recommendations as they stand

From `../../notes/AF-FINDINGS.md` (Recommendations):
1. **TS: no preference from the screen tests.** Its documented job, ignoring an obstacle at a different distance, is untested.
2. **A/D: 0 to +2; avoid −2 for birds that jink.** This is a cheap hedge based on the F24 lead, not a demonstrated effect.
3. **Case Auto Standard is a reasonable default** for clean takeoffs.
4. **Expect a fast launch to be lost within ~150 ms and a slow one within ~300+ ms,** whatever the settings. More depth of field buys margin.
