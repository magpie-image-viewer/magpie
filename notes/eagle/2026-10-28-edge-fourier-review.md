# Review: the collaborator's edge / Fourier findings (2026-10-28)

Reviewer: eagle. Subject: `notes/eagle/2026-10-28-edge-fourier-findings.md`, `proto/2026-10-28-*.py`,
`proto/2026-10-28-step2-rawedge-report.md` and the result sheets in `magpie-data/_scratch/efbrief-step3/` (uncommitted,
treated as untrusted). Baseline: main at merged35 (101c582). My re-checks are in `magpie-data/edge-fourier-brief/review/`
(`scripts/r1..r5`, outputs beside them). Labels: the H/C/P and low-noise pairs are **owner** picks; ladder peaks, stack 25 and
card3 are **agent** labels; eye boxes and N are owner grades; diag cases are acceptance only.

## 1. What it claims (one page)

| Area | Claim | Proposed change |
|---|---|---|
| Cutting the U, level side | Gate G1: drop RAW Edge Width when `raw_cut < 0.08` cy/px and (no Box Edges tile or sn_ref < S0); PIN guard: leave the cutoff out when `raw_cut` is at the 1/128 pin and c_zc < 0.5. Far ladder Sharps 45 -> 3, pairs +5 (+6/-1), top-5 +2 (+3/-1), level checks unchanged | `levelv3.py` |
| Cutting the U, estimator side | H1-a: subtract the selected-noise excess (slope "c^2 = 2.971") and gate `z_ew >= 3`; rejects stack 25 frames 3-10. S2: a fourth scale (6.0) with a "convexity switch" makes stack 25 monotone (6.19-7.05 px at frames 7-10) | `rawedge.py` + sharplib |
| Fourier | Replace z2 by log10 z_f (tdf) and r2 by log2(raw_cut/0.25): U-turns 18/39 -> 5/39 and 37/39 -> 9/39, Spearman 0.139 -> 0.909 | `rawdetail.py` |
| Spectral Cutoff | F1: bridge one sub-threshold bin (z_j >= 2.5, next two >= 4.0, pooled >= 4.5); rescues eye R52_0044 (0.059 -> 0.098 cy/px); +1 pair | `cutofflib.cut_of` (+ sharplib) |
| Case 8 | F2 "B2_clean": in boxes with >= 32 blocks, se >= 0.18, 1.15 <= ew_s <= 1.60, raw_cut >= 0.08, pool the sharpest 50 % of blocks by L1, result clamped to >= 0.405 px; Case 8 passes, 0 pair flips | `rawedge.py` |
| Low-noise order | F3: inflate CUT2 scatter x2 for unpinned cutoffs at Ln < 0; soften the ew min (u = u2 - 0.70..0.78 (u2 - ue)); blend rb_es_c50 (x1.0943, w 0.5) into Box Edges. 1287 low-noise pairs 924 -> 944.5/954 | `levelv3.py`, `merged.py` |
| Smear cross-check | F4: veto the smear cap (keep the Soft floor) when blur_px < 30, raw_cut >= 0.18, ew_s <= 0.75; 0 pair flips, 4 shoot frames uncapped | `merged.motion_smear` |
| Border taper | F5: separable Tukey weight (alpha 0.25-0.35, floor 0.15) on edge pixels / tiles; fixes 0504 > 0505 on ew_s, Box Edges and S; +1 pair, 0 NaN tiles | `rawedge.py`, sharplib tiles |

## 2. Checks

**Data and parity.** Level-only arms (G1, PIN, F3, F4) are rescores of stored features through a copy of `level_of`; that is a
valid test for a score-time change, and I confirmed parity: shipped `level_of` on `own-render/full/frames.json` features plus
the merged35 `fa_tile75` reproduces the merged35 S on 869/869 pair frames (r1), and the ladder S on all 2840 rows with the
Airy backed out of the stored u_lim (r5). F2 and F5 change measurements but were scored from stored block / tile tables
(`eagle-ew-floor`, `tiles_*.json`), not from the RAWs through the shipped kernels: not a recompute.

**G1 + PIN (recomputed, r1/r4/r5).**
- PIN alone changes **0** of the 869 pair frames (no pair moves). The findings table 2.2 rows "PIN Guard 1142 (+4, -0)" and
  "G1 (selective) 1140 (+2, -1)" appear in none of the collaborator's own sheets (`step3_results.json` has G1 = 1143.5,
  +6/-1) and are wrong: **all** of the +5 comes from G1.
- G1's +5 is 10 frames: 8 texture-only H frames at sn 8.4-13 (ISO 25600-51200; R52_6370 alone moves 3 top-5 pairs) and 2
  deep-soft C frames (S 5.5 -> 2.4) that sit at sn 2.094-2.097, just under S0 = 2.10. The one wrong move is a top-5 H pair at
  ISO 51200 (R52_6603 vs R52_6608; 6608 drops 40 -> 12).
- Restricting G1 to texture-only targets (no Box Edges tile; drop the "sn < S0" leg): pairs +3 (+4/-1), top-5 +3/-1; ladders
  identical to the full G1 (far Sharps 45 -> 3 with PIN; texture |di| <= 1 Sharp 176 -> 174/231, the 2 lost are PIN's, as in
  KNOWLEDGE 00.6 item 9). The "sn < S0" leg buys only the 2 deep-soft C pairs, and its only stated purpose was to keep G1 off
  owner-sharp eye R52_0044 (an acceptance frame) after G1_all failed there: post hoc. G1_all + PIN: +6 (+15/-9), 36 frames.
- Threshold 0.08 is not tuned: it is the lower edge of the fine band that z_f (tdf) and the ew gate already use
  (`field/emptytarget.py:32`). G1 enforces a consistency both readings should satisfy (fine band detected => the radial
  cutoff lies at or above it). It is the brief's direction 2 with a physics threshold. One-shot: yes. Hidden credit: none (it
  only removes a bound). Units: cy/sensor px both sides.
- Statistics: 6 of 7 discordant pairs favour G1 (sign test p 0.13 two-sided); the pair sets cannot confirm it, they only fail to
  refute it. The real evidence is the agent-labelled ladders (8 ew leaks -> 2) plus the physics argument.

**Step 2 (H1-a, S2): contradicted by its own data.**
- The findings say stack 25 frames 3-10 have z_ew in [-0.22, 1.85] and are rejected; `step2_verification_results.json` and the
  step 2 report have z_ew 2811-7544 and PASS for the same frames. The findings say baseline ew_s fell 4.76 -> 0.76 at frames
  7-10; the step 2 table says 1.36-1.47. The findings quote scales {0.65, 1.30, 2.60} px; the code is (0.6, 1.5, 3.0) half px
  (`field/rawedge.py:51`).
- The bias constant is wrong by a square. 2.97 is the regression **slope** c = (2 d^2 / (s^2 + d^2))^2 of the s = 0.6 gradient on
  the d = 1.5 detection gradient, not c^2. The cross energy of two independent planes, selected on each plane's own gradient,
  carries c^2: about 8.8 at SF (8.0 measured on a discrete white-noise check, r2_slope) and 0.026 at SC (not 0.160). The
  subtraction in H1-a is about 2.7x too small at SF; its measured pure-noise E_f/E_m of 4-9.7 fits 8, not 2.97. The noise
  rejections it reports rest on 2-6 core pixels: trivial.
- S2 jumps 1.39 -> 5.08 px between stack frames 4 and 5 (adjacent focus steps that moved 0.93 -> 1.28 -> 1.39 before) and
  multiplies the coarse solution by 2.0: a regime switch with a fudge factor, not a measurement. The direction (a fourth
  scale, brief direction 7) stays open.

**Fourier (z2, r2 -> tdf, cutoff).** Restates the brief's direction 8: the replacements are readings already in the level (z_f
gate, Spectral Cutoff). Nothing new to ship in S; it supports retiring the Fourier rows as level evidence. Fine.

**F1 notch.** The mechanism is better read as noise than "destructive interference": a bin with true z about 5 falls below 3
about 2 % of the time, and a box has some 10 such bins. Bridging a lone dip is sound in principle. But the constants were picked
from a 27-cell sweep scored on the 1478 owner pairs (range -3 to +6), and the winning cell moves 1 pair: in-sample, and the pairs
cannot see it. The cut rule lives in sharplib too (`cutofflib.py:161`: "by the library's rule"), so a change is two-repo.

**F2 block pooling.** Scoped by four constants (>= 32 blocks, se >= 0.18, 1.15-1.60 px, raw_cut >= 0.08) that bracket Case 8's
R52_0031 (55 blocks, se 0.210, 1.450 px): fitted to a diagnostic case, against owner rule 12. Picking the 50 % of blocks with the
largest noisy L1 is the H1 selection bias again at block level. The clamp max(s, 0.405) puts the result just off the floor to
get the strong bound (see the floor cliff below): a hidden credit. 0 pair flips: the evaluation cannot see it.

**Floor cliff (real; the collaborator's mechanism is slightly off).** Shipped level v3 is not monotone in ew_s at the floor:
off the floor u = min(u2, max(ue, uf)); at ew_s <= 0.40 only a censored term with sd 0.62/0.458 = 1.36 log2 enters. Synthetic
check (r3, sn 1.5, Airy 1.0): Box Edges 0.10, cutoff 0.12 gives S 17.2 at ew_s 0.400 and S 91.9 at 0.405 (and at any ew_s up to
about 1.1 px); with weak readings S 6.0 vs 91.9. A narrower edge reading gives a lower S. It is not a lower bound max(u2, uf)
as the findings say, but the cliff is as large as they found.

**F3 low-noise posterior.** k = 2, alpha 0.70-0.78 and the 1.0943 / w 0.5 blend were chosen on the 1287 low-noise owner pairs and
reported on the same pairs: in-sample. Top-5 worse flips 3-4 (owner: top-5 flips are not acceptable). The text puts S0 at 1.70;
the code (and level v3) use S0 = 2.10 (`field/levelv3.py:74`); 1.70 is the retired JPEG switch. C2 replaces the D3 min by a
weight, C3 adds a reading to Box Edges: weight changes, which the owner asked us to stop (rule 8). Set size 1287 vs our 1285.

**F4 smear veto.** Motion blur is directional: edges along the motion stay sharp, so the radially pooled cutoff can stay
>= 0.18 and the edge width (which reads every orientation's edges) <= 0.75 px under real slight motion. The veto would let such
frames read Sharp, against owner rule 5 ("Probably sharp at most"). "Static" card3 and card frames are assumed, not shown (the
owner calls the 1/120 card mostly motion-soft). 0 pair flips: unseen. A RAW-side directional test (cutoff along vs across the
smear direction) is the right form of this idea.

**F5 border taper.** Already our item 00.6-1(b). Evidence: one named debug pair (0504/0505) that also set alpha, and +1 pair on
H/C/P, which are mostly static stacks without edge capture. Tile scoring re-weights stored tile quantiles, not sharplib's q75.
"0 NaN tiles" holds by construction (w_min > 0). Still needs the ~10 moving-subject bursts with owner pairs on AF-box rows.

## 3. Verdicts

| Claim | Verdict |
|---|---|
| PIN guard (cutoff left out at the 1/128 pin with c_zc < 0.5) | **Solid** (ours, item 9); confirmed: 36 -> 0 pin leaks, 0 pair frames move, 2/176 near-peak Sharps lost |
| G1, texture-only scope (no Box Edges tile, raw_cut < 0.08 -> no RAW Edge Width) | **Solid enough to ship** with PIN; physics threshold, one-shot, no credit |
| G1 "sn < S0" leg | **Weak**: post hoc, buys 2 deep-soft pairs; drop it |
| Pair attribution in findings table 2.2 (PIN +4, G1 +1.5) | **Wrong**: PIN 0, G1 +5 (its own sheet agrees with me) |
| H1-a bias subtraction + z_ew gate | **Wrong as written** (c vs c^2; self-contradictory stack 25 numbers); the idea (direction 3) stays open |
| S2 fourth scale with convexity switch | **Weak**: discontinuous switch and x2.0 factor; direction 7 stays open |
| Fourier: z2/r2 replaced by tdf / cutoff | **Solid but not new**; no S change |
| F1 strict notch | **Weak**: plausible statistics, constants tuned on owner pairs, 1-pair effect, two-repo change |
| F2 block pooling for Case 8 | **Wrong to ship**: fitted to a diag case, selection bias, 0.405 clamp is a hidden credit |
| Floor cliff in level v3 | **Solid finding** (mechanism corrected); needs a design fix, not F2's dodge |
| F3 low-noise posterior | **Weak**: in-sample, top-5 losses, weight fight; S0 mislabelled |
| F4 smear cap veto | **Wrong** under owner rule 5 as stated; recast as a RAW directional smear test |
| F5 border taper | **Plausible, untested**: keep as item 1(b) with its data requirement |

## 4. What could ship as a small change

**merged36 = PIN guard + G1 (texture-only scope)** in `field/levelv3.py`, score time only: merged `MODEL_V` merged35 ->
merged36; `CACHE_V` and `GATE_V` unchanged (no stored reading moves). Expected, from stored features (to be confirmed with
`mh_truth.py gate`, recomputed from the RAWs):
- pairs 1138.5 -> 1141.5 (+4/-1), top-5 +3/-1 (the -1 is the ISO 51200 pair above);
- merged35 gate leaks on the ladders: 45 far Sharps -> 3 (36 pin -> 0, 8 RAW Edge Width -> 2, 1 tile stays); texture near-peak
  Sharp 176 -> 174/231; pinned blur-evidenced texture frames read Unsure (no reading) instead of Sharp;
- eye / card / diag / N: no move in the collaborator's sheet for G1 (G1_all moved R52_0044); confirm with `mh_truth.py levels`;
- shoot shares: PIN moves none of the 9 merged35 newcomers; G1 untested on the shoots.
Docs: STATUS (version table, merged36 numbers, the Texture Width Gate line), ALGORITHMS (RAW Edge Width and Spectral Cutoff
rows), KNOWLEDGE 00.6 items 9-10.

Not small, not now: F1 (two-repo, unseen), F2 (no), F3 (needs a held-out split, e.g. fit on L/R, test on C/P/V), F4 (owner rule),
F5 (data first), H1-a/S2 (C++ export, redo the derivation), the floor cliff (design decision: either the floor reading also
takes the hard min, which re-exposes the H1 pins unless G1 or an independent mask cuts them first, or the off-floor min becomes a
soft censored term too, which moves many frames).

## 5. Decision for the owner

Ship the PIN guard plus the texture-only cutoff gate on RAW Edge Width as merged36, accepting one wrong top-5 move at ISO 51200
and that pinned, blur-evidenced texture frames read Unsure instead of Sharp?

## 6. KNOWLEDGE 00.6 item 10 (to paste; the main checkout was write-blocked for this run)

10. Collaborator (Gemini) edge / Fourier findings, eagle review 2026-10-28 (`notes/eagle/2026-10-28-edge-fourier-review.md`;
   recomputed from stored features with S parity 869/869 pair frames, 2840/2840 ladder rows). PIN guard alone moves 0 pair
   frames. Cutoff gate G1 (raw_cut < 0.08 cy/px, the fine band's lower edge -> drop ew_s) on texture-only targets (no Box Edges
   tile): pairs +3 (+4/-1, owner), top-5 +3/-1 (the -1 an ISO 51200 H pair); with PIN, ladder far Sharps 45 -> 3 (agent
   labels), texture |di| <= 1 Sharp 176 -> 174/231. Its "sn < S0" leg adds only 2 deep-soft C pairs and was scoped post hoc
   around eye R52_0044. Recommended merged36 = PIN + G1 texture-only (MODEL_V only). Floor cliff in level v3 (D3): at
   ew_s <= 0.40 only a censored term (sd 1.36 log2 in u) enters, off the floor the hard min(u2, max(ue, uf)) binds: synthetic
   S 17 at 0.400 vs 92 at 0.405 (and up to ~1.1 px at Airy 1.0); non-monotone, open design question. Selected-noise excess in
   rawedge: 2.97 is the slope c = (2d^2/(s^2+d^2))^2 at SF; the G1xG2 energy carries c^2 (~8.8 theory, 8.0 discrete; SC 0.026).
   Rejected: F2 Case 8 block pooling (fitted to the diag case; 0.405 clamp = hidden credit), F3 (in-sample on the low-noise
   pairs, top-5 losses), F4 smear cap veto (rule 5: directional motion keeps the radial cutoff and ew). Open: F1 one-bin notch
   bridging (sound, pair-tuned), F5 border taper (item 1(b)), a fourth scale.
