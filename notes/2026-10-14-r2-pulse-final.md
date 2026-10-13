# R2 final: focus pulses inside a burst, and what the AF settings change (eagle, 2026-10-14)

Final run on the full Pair Rating set: `picks-4.csv`, 2767 rows, 47 burst keys. These are the user's own judgements
(**human**). Method, terms and thresholds are unchanged from `notes/2026-10-13-r2-pulse-interim.md` (sections 2 and 4).
The scripts are the same. The final run adds a partial-burst status and a supervised 2-state HMM.

## 1. Answer first

- Classified items: 39 of 46. The rule is the significance rule plus the per-burst null.
  - hunting 9;
  - pulse-large 5, pulse 2;
  - drift 1, drift+pulse 2 (1 without item 27);
  - miss-all 1 (#8 park30sep b35: user motion frames);
  - stable 4, plus 15 items whose flags do not beat the null.
  - Without item 27 only its own drift+pulse goes. Nothing else changes.
- Non-stable: 20 of 39 items (51 %). Hunting is the most common confirmed class.
- Not classified, 7 items:
  - #1 park30sep b45: 5 rows, all pr2-png, which is untrusted.
  - #26 park30sep b139: 5 rows, then the user marked it unratable at calibration. It is also excluded.
  - #37 park1 b2: partial, 8 rows, only 1 frame judged.
  - #3, #21, #29: within-burst se above 1 log2.
  - #23: excluded.
- The b34 re-rate is not in picks-4.csv. The b34 key still has only its 94 pr4 rows, so #2 is the same fit as in the
  interim.
- Detector for a departed frame (81 positives in 376 frames, 39 items, 33 items with a positive; burst-bootstrap 95 % CI):
  - es_dev (the cheap AF-box reading es_rel): AUC 0.79 [0.72, 0.86];
  - leave-one-burst-out logistic on es_dev: 0.78 [0.72, 0.85];
  - adding metadata: 0.76-0.78, no gain;
  - metadata only: 0.48 [0.41, 0.55].
  - Without item 27: es_dev 0.79 [0.72, 0.86], LOBO 0.78 [0.72, 0.85].
- 2-state HMM: tried, because the data now hold 57 departure runs. It is worse than es_dev frame by frame.
  - Paired difference -0.046 [-0.077, -0.017]; without item 27, -0.040 [-0.066, -0.014].
  - Departures are mostly single frames: P(off to off) 0.33. So smoothing in time removes signal.
- AF settings: the conclusions are unchanged. The rated rates show no setting effect.
  - TS+2 6/13 vs TS-2 10/20 non-stable: Fisher p 1.0.
  - AD 0 2/7 vs AD +2 18/32: p 0.24.
  - TS 0 4/5 vs the rest 16/34: p 0.34.
  - TS 0 is mostly park30sep at dusk, and AD 0 is one park1 hour. Set 8 capture is still the only clean test.

## 2. Inputs and checks

- Partial or skipped keys:
  - park30sep/R52_1084+3 (#1): pr2-png only. The user rated it before the trusted pipeline; it was not re-rated.
  - park30sep/R52_1818+12 (#26): 5 rows, then an `unratable` mark (note 'calibration'). It is excluded in any case.
  - 100EOSR5/R52_6487+12 (#37): 8 rows, partial.
  - park30sep/R52_0854+2 is not a set item (a pr4 test pair) and is not used.
- Item 40 (park1 b167): the user rated a static dry leaf near the perch. It is treated like item 15: valid for the
  AF / timeline truth, not for subject focus. Class: pulse, p_null 0.026, 3 flagged frames, base D 5.6 px.
  - The leaf may sit in front of the bird's plane, so the large base D is not a subject miss.
- Motion: the user's marks in the picks (items 30, 31) plus the near-miss 'motion' grades. Motion frames are left out.
- Agreement with the near-miss user grades (**human**; same frames as the interim): soft 3/4 flagged, slight 6/18, sharp
  3/50.

## 3. Per-item classes, items 31-46 (items 1-30 as in the interim)

Item 2-30 classes are identical to the interim. The rule is deterministic and items 1-30 have no new rows, except #37's
key, which is new.

- #31 park30sep b99: 1 flag, not above the null (p 0.22).
- #32 park1 b313: drift+pulse under the rule (change -2.2 log2), p 0.42, counted as not above the null.
- #33 park1 b59: hunting, p 0.005.
- #34 park1 b319 (TS+2 AD0): drift+pulse under the rule, p 0.45, counted as not above the null.
- #35 park1 b16: hunting, p 0.004.
- #36 cam0929-card1 b6 (TS-1): 1 flag, not above the null.
- #38 park1 b259: 5 of 12 frames judged, 1 flag, not above the null.
- #39 park1 b268 (TS-2 AD0): pulse-large under the rule, p 0.11, counted as not above the null.
- #40 park1 b167 (leaf): pulse, p 0.026.
- #41 park1 b282: hunting, p < 0.001.
- #42 park1 b147: pulse-large, p 0.026.
- #43 park1 b28: drift+pulse under the rule, p 0.08, counted as not above the null.
- #44 park1 b231: hunting, p < 0.001 (picked for the set as "levels change within the window").
- #45 park1 b272 (TS-2 AD0): the point rule says miss; the significance rule says drift+pulse, p 0.35, counted as not
  above the null.
  - The fitted change is -3.2 log2 over the window: the burst starts soft and recovers.
  - The drift test failed after motion and se were weighed.
- #46 park1 b288: hunting, p 0.002.

A caveat on the drift labels:
- Under the null, a "drift+pulse" whose flags do not beat the null counts as stable here.
- Items 32, 34 and 43 change by 1.3-2.2 log2 over 0.37 s, but their slope test passed only together with flags.
- A drift-only null (refit with the flags removed) would be the fair test. It is not done; it could only raise the
  drift counts.
- On the plots, items 25, 32, 34, 43 and 45 are clear monotone changes of 1.3-3.2 log2, and each passed the slope test.
  If those are kept as drift, the counts become: drift 6, drift+pulse 2, and not above the null 10 instead of 15.
  Non-stable is then 25 of 39.

## 4. Resolution and the null

- Within-burst se per item: median 0.31 log2, range 0.14-0.82. So a single frame is flagged only at about 0.5 log2
  (D x 1.4) or more.
- The null: a per-frame z rule alone calls 19-89 % of pure-noise bursts non-stable (median 43 %). The per-burst null
  draws remain required.

## 5. Metadata against the defocus

- Label flag_sig, item 27 in, AUCs with burst-bootstrap 95 % CIs:
  - fd_dev 0.49 [0.41, 0.56]; fd_step 0.57 [0.49, 0.64]; fd_px 0.53 [0.45, 0.61];
  - fd_px_prev 0.55 [0.47, 0.62]; fd_px_next 0.58 [0.50, 0.65];
  - af_move 0.48 [0.42, 0.54]; dt 0.43 [0.37, 0.50].
- fd_px_next is borderline (CI touches 0.50). A one-frame lag of the tag is possible, but not shown.
- Within-burst Spearman of u (median over items): fd_px -0.05 (mean -0.05 +- 0.08, 37 items); af_move -0.02; es_dev
  0.60 (mean 0.53 +- 0.07).
- Focus-distance tag:
  - inside a burst it varies by 0.41 % (median sd);
  - on a still subject that would be a thin-lens disc of 1.6 px (median) and 8.3 px (p90);
  - most of those frames are sharp in the picks.
  - So at the px level the tag is not the focus at the exposure.
- Point-rule labels (137 positives): es_dev 0.73 [0.65, 0.80], LOBO 0.72 [0.65, 0.80], metadata 0.46-0.53.

## 6. HMM (`notes/eagle/proto/2026-10-14-r2-hmm.py`)

- Model: 2 states (on trend, departed); Gaussian emission of es_dev per state; start and transition probabilities counted
  from the flag sequences.
  - Supervised and leave-one-burst-out. The held-out burst gets the forward-backward posterior.
- All-data fit:
  - es_dev mean -0.03 (sd 0.12) on trend, +0.13 (sd 0.19) departed;
  - P(on to departed) 0.18, P(departed to departed) 0.33.
- 39 items, 374 frames, 80 positives, 57 runs:
  - es_dev frame by frame 0.791 [0.724, 0.855];
  - HMM 0.745 [0.672, 0.815];
  - paired -0.046 [-0.077, -0.017].
- Without item 27: 0.792 vs 0.753, paired -0.040 [-0.066, -0.014].
- Verdict: killed. The departed state does not persist, so the time prior blurs single-frame pulses into their neighbours.

## 7. AF settings (inventory unchanged; rated rates updated)

- The inventory of all 9,310 field CR3 is unchanged (interim section 5): `magpie-data/_scratch/r2-pulse/inventory-final/`.
- Confirmed non-stable rate by setting, classified items:
  - TS+2 AD+2 6/12; TS+2 AD0 0/1;
  - TS-2 AD+2 8/14; TS-2 AD0 2/6;
  - TS+0 AD+2 4/5; TS-1 1 item, 0/1;
  - Spot AF 8/18; Flexible Zone 1 11/20.
- No difference is resolvable. The Fisher p values are in section 1.
- The confounds stand:
  - TS 0 = park30sep dusk plus one park1 hour;
  - AD 0 = one park1 hour, TS-2 only (plus one TS+2 item);
  - TS+2 leans to Spot AF.
- Set 8 (`notes/eagle/2026-10-13-capture-set-servo-ts.md`) remains the test.

## 8. Files

- Timelines (PNG):
  - all items: `magpie-data/_scratch/r2-pulse/final/timelines_all.png`;
  - per item: `magpie-data/_scratch/r2-pulse/final/timeline_<NN>_<id>.png`.
- Tables: `magpie-data/_scratch/r2-pulse/final/{frames.csv, bursts.csv, detector.txt, hmm.txt}`; log
  `magpie-data/_scratch/r2-pulse/final.log`.
- Scripts:
  - `notes/eagle/proto/2026-10-13-r2-pulse.py`: picks path as argument; adds a 'partial' status for fewer than 3
    judged frames, and the item 40 note;
  - `notes/eagle/proto/2026-10-14-r2-hmm.py`: frames.csv as argument, `--no27`;
  - `notes/eagle/proto/2026-10-13-r2-af-inventory.py`.

## 9. Derived, checked, guessed

- Checked on the data: all numbers above.
- Guessed and not fitted: the label thresholds, as in the interim.
- Not separated: motion against defocus. An unmarked motion frame reads as a departure.
- Open: a drift-only null (section 3).
- Open: es_rel is an older cache reading. The current Fusion p or RAW Box readings may detect better; not tested.

## 10. picks-5 update (2026-10-14)

Input: `picks-5.csv`. Item 2 (park30sep b34) now has 43 pr6-png picks on top of its 94 pr4 rows. The pr6 anchors are the
burst's own high ladder (1.5-8.5 px); the pr4 anchors are legacy items. No other item changed. The user rates item 2 as
semi-unreliable (README): use its class only for large departures. Below, the numbers are given with and without item 2.

Run: `magpie-data/_scratch/r2-pulse/final5/` (log `final5.log`).

New timelines: `magpie-data/_scratch/r2-pulse/final5/timelines_all.png`.

Drift check and leave-item-out detector: `notes/eagle/proto/2026-10-14-r2-drift-null.py`, output
`final5/drift_null.txt`.

### Item 2

- Class: pulse-large again, p_null 0.016 (was 0.017). The 3 flagged frames are again 0968-0970.
- 0968 / 0969 / 0970 now read D 69 / 49 / 44 px (u 6.1 / 5.6 / 5.5 log2). Before they read 24-35 px.
- The px are still extrapolated far past the largest anchor (8.5 px). Only "much softer than the rest" holds.
- The other frames read 0.8-2.0 px.
- Within-burst se rises to a median of 0.86 log2 (was 0.71), close to the 1.0 gate.
- Base D 1.37 px (was 1.49). Change over the window +0.37 log2 (was +0.75).
- 0966, 0967 and 0972 pass the point rule but not the significance rule. They are graded sharp in the near-miss grades.
- Use: a large departure (one 3-frame soft run, then a return) is supported. Nothing smaller in item 2 is.

### Drift check (the check proposed in section 3)

- Per classified item:
  1. Fit a weighted line in time.
  2. Drop the frames above the line by more than max(0.14, 1.645 se).
  3. Refit the line on the rest (at least 4 frames). C is its change over the window.
  4. Null: no drift, u = const + N(0, se^2 s2), with s2 the overdispersion of the residuals around the refit line (at
     least 1). This keeps unexplained scatter, so the check is conservative.
  5. p = P(|C_null| >= |C|) over 4000 draws. Drift is confirmed at p < 0.05 and |C| >= 0.28 log2.
- The five candidates are all confirmed as drift:
  - #25: C -1.75, p 0.006;
  - #32: C -2.64, p < 0.001;
  - #34: C -1.98, p < 0.001;
  - #43: C +1.14, p < 0.001;
  - #45: C -3.22, p < 0.001.
- Two more items flip from "not above the null" to drift:
  - #28 park30sep b30: C -1.28, p 0.0003. Only 4 frames are left after the drop, so it is fragile.
  - #39 park1 b268: C +1.50, p 0.027. Borderline.
- Already drift, and confirmed: #18 (C +1.52, p 0.009), #20 and #27 (drift+pulse, p < 0.001).
- Not relabelled:
  - #8: miss-all stays, although its base drifts +1.1 log2 (p 0.015).
  - #33 and #41: hunting stays, although the line is significant (C -0.80 and +1.15).
- The rule order puts miss-all and hunting before drift.

### Settled counts (significance rule, the pulse null, then the drift check)

- All 39 items, non-stable 27:
  - hunting 9;
  - drift 8, drift+pulse 2;
  - pulse-large 5, pulse 2;
  - miss-all 1;
  - stable 4, plus 8 not above the null.
- Without item 2 (38 items, non-stable 26): the same, except pulse-large 4.
- Without item 27: drift+pulse 1, non-stable 26.
- Without items 2 and 27 (37 items, non-stable 25): pulse-large 4, drift+pulse 1, the rest as above.
- Drift is now the second most common class after hunting. A 12-frame window is about 0.37 s, so a change of 1-3 log2
  in that time is a fast drift (the AF lagging a moving subject, or recovering after a jump), not a slow creep.

### Detector (departed frame, flag_sig; es_dev; burst-bootstrap 95 % CI)

- All: 374 frames, 80 positives; es_dev AUC 0.791 [0.724, 0.855], LOBO logistic 0.783 [0.717, 0.848]. Unchanged from
  section 1.
- Without item 2: 362 frames, 77 positives; 0.784 [0.712, 0.847], LOBO 0.775 [0.704, 0.838].
- Without items 2 and 27: 350 frames, 74 positives; 0.785 [0.718, 0.847], LOBO 0.776 [0.709, 0.839].
- Metadata AUCs moved by 0.01 at most (`final5/detector.txt`). The metadata conclusion stands: no tracking.
- Point-rule labels: es_dev 0.726, LOBO 0.721, as before.

### AF settings

- No change. The drift recount moves items between classes within each setting group. The rated sample is still too
  small and too confounded to show a setting effect (section 7).
