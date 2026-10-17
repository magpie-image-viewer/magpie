# Weight refit of the sharpness score on the pair picks: design, evidence, pilot (eagle, 2026-10-18)

Labels: **human** = the owner's own Pair Rating picks (the only ground truth here). **agent** = scene content tags made by
eagle from the set READMEs and the 5ae contact-sheet tally (used only to group rows, never as a target). The retired 854
set is not used anywhere (its weights are inside the shipped logit, which is the comparison arm only).

Prototypes (PROTOTYPE, not runtime code): `notes/eagle/proto/2026-10-18-refit-pilot.py` (pair table, per-algorithm
agreement, pairwise refits, leave one scene out), `-pilot-b.py` (reproduction check, owner repeat consistency, difficulty
bands, Burst-Relative Refit, absolute-level pilot on set R), `-pilot-c.py` (absolute-level pilot on the stacks; result: not
feasible with the current per-frame px precision). Outputs in `<magpie-data>/_scratch/refit-2026-10-18/` (`pilot-1.txt`,
`pilot-b*.txt`, `pilot-c.txt`, `val/`, `valR/` score caches).

## 0. Recommendation

1. Refit the within-burst ranking, not the absolute level, on the pairs: a pairwise (Bradley-Terry) logistic on per-frame
   feature differences, leave one scene out, entered as **burst-centred terms** on top of the shipped absolute logit (the
   form x_rel and bl_term already have). Pilot (form F4, LOSO, 2382 decided pairs, 65 scene clusters): agreement 85.3 % vs
   74.1 % shipped, paired **+11.2 [+4.3, +15.9]** points; H +22.7 [+18.5, +25.5], C-full +13.3 [+7.0, +22.1], held-out
   C+P +5.4 [-0.3, +10.8], field set R -0.6 [-3.0, +2.1], ISO < 1600 +0.8 [-2.6, +4.7]. Sharp-end pairs (C+P sharp) -0.9
   [-6.6, +4.5]: no gain where it matters most for strict culling.
2. Two cheap no-fit fixes come first and carry half of the gain: (a) drop `lum_r2post` from the logit (no fit: all +9.2
   [+2.8, +13.9], H +20.0, C-full +14.8; but R -2.3 [-4.2, -0.3], ISO < 1600 -1.5 [-3.1, -0.3]); (b) remove the clips of the
   burst terms (bl_term [-0.6, 0.5], x_rel [-2, 1]) and the Band Ladder noise gate: all +5.7 [+1.7, +8.4], H +12.4, C-full
   +6.2, R -1.3 [-2.8, +0.1]. Both lose a little on field bursts at low ISO: ship them only through the refit, which keeps
   R and ISO < 1600 at zero.
3. Keep the absolute level (cuts 0.82 / 0.45, Blur Scale 1.5 / 3 / 6 px) on the shipped base logit until the owner rates
   anchored sharp-end data: the pair fit cannot see the intercept or w_N (5ad), the stacks give too few frames with a px
   reading (H se median 3.7 log2), and on set R the shipped logit places frames across bursts best (LOBO Spearman with the
   pair-fit px 0.693 [0.563, 0.800]; two-part score 0.652 [0.492, 0.787]; a pure pairwise strength 0.361).
4. Field bursts (set R) are the unsolved regime: every reading and every refit sits at 64-77 %, and the owner's own repeat
   agreement there is 47 / 61 = 77 % (H 41 / 42, C 117 / 120). More field pairs, the 40-burst validation set and the sharp
   end are what the owner should rate (section 6).

## 1. Data and protocol (measured)

| Set | What | Decided pairs | Bursts | Clusters | ISO | Note |
|---|---|---|---|---|---|---|
| H | high-ISO focus stacks (2026-10-14) | 1108 | 21 | 6 scenes ((n+1)//4) | 6400-51200 | Band Ladder W and the RB tile size were chosen partly on these series: H is not clean for BL |
| C-full | card stacks, classic flow | 128 | 6 | 2 scenes (burst clusters used) | 2000, 2500, 25600 | never used in a fit |
| C-range / C-sharp | card stacks, 6-answer gap mode | 99 / 96 | 38 | 9 scenes | 100-25600 | pairs chosen by BL (biased toward BL) |
| P | AF-pulse field bursts, gap mode | 24 range + 21 sharp + 2 | 9 | 7 | 400-6400 | owner exclusions applied |
| R | rate-2026-10 field pairs (picks-5, 2026-10-12..14) | 903 | 43 | 43 | 400-12800 | items 23, 26 out; 27 and 2 as sensitivity (no change: all +0.3 pts); Green Detail W 2.19 and BL W 5.27 were fitted on these picks (in-sample for logit_crop) |

Read rules: undo replayed; a `rerate` row supersedes the earlier gap rows of its burst; last answer of a pair wins; T,
anchors and review rows out. Per-frame scores: `analysis-scripts/pairval/validate.py` on the judged 480 px crop with the
runtime functions (version `ps2|t21|merged11z|g15|rgd7`); R frames read from the offload SSD master copy of park1 /
park30sep. bl_rel and x_rel are burst-relative over the judged frames only (the runtime uses every registered frame; a
pair difference is unaffected except through the clip). Check: `merged.logit` rebuilt from the stored inputs reproduces
`logit_base` exactly (800 frames, max error 0). Bootstrap: cluster = scene (burst when a group has < 6 scenes), 2000 draws.
Shuffled-label control of the refit: 50.3 [48.2, 52.0].

## 2. Per-algorithm agreement with the owner (measured, human picks)

Agreement %, [scene-bootstrap 95 % CI], pairs. Higher score read as sharper.

| Reading | H (≥6400 stacks) | C-full | C+P sharp | C+P range | R field | ISO <1600 | 1600-5000 | ≥6400 | all |
|---|---|---|---|---|---|---|---|---|---|
| Fusion on crop (logit_crop, shipped) | 69.0 [66.7, 72.4] | 79.7 [73.1, 83.9] | 86.3 [80.3, 93.4] | 97.6 | 74.8 [70.4, 79.4] | 87.8 [82.7, 93.0] | 80.1 [74.6, 85.3] | 69.6 [67.2, 72.7] | 74.1 [71.1, 78.2] |
| Fusion base (no burst terms) | 50.2 | 67.2 | 84.6 | 88.6 | 71.2 | 86.3 | 76.2 | 54.0 | 62.8 |
| Detail Contrast fa_p | 63.4 | 92.2 | 82.1 | 92.2 | 61.5 | 79.6 | 70.7 | 62.9 | 66.9 |
| fa_tile75 (tile steepness) | 69.0 (n 326) | 92.2 | 81.9 | 96.4 | 70.0 | 85.6 | 79.6 | 66.8 | 74.4 |
| Edge Steepness es_n50 | 45.7 | 92.2 | 82.9 | 99.1 | 68.5 | 84.1 | 80.0 | 51.2 | 61.9 |
| RAW Detail lum_r2post | 48.3 | **40.6** | 80.0 | 72.1 | 72.9 | 78.2 | 74.6 | 51.6 | 58.6 |
| RAW Detail lum_z2_log10 | 63.7 | 80.3 | 80.0 | 91.9 | **77.2** | 86.5 | **83.6** | 65.8 | 71.4 |
| RAW Edge Width x_E | 49.4 | 91.4 | 81.8 | 96.3 | 69.5 | 84.0 | 77.4 | 55.3 | 62.6 |
| Green Detail gd_z | 76.1 | 86.7 | 84.6 | 99.2 | 73.6 | 85.9 | 82.0 | 74.2 | 77.3 |
| Band Ladder bl_rel (RB) | **93.7** [93.0, 94.6] | **94.5** | 87.2 | 100.0 | **64.2** [59.6, 69.0] | 79.4 | 72.6 | 86.6 | 82.5 |

By agent content tag (all sets): BL leads on lines (93.9, n 293), texture (93.9, n 473), flat low-contrast (92.3, n 155,
one scene), outline on sky (95.5, n 112), bird with twigs (93.3, n 135); fa_p / fa_tile75 / es_n50 / x_E reach 93-95 on
outline-on-sky but fall to 34-61 on texture and flat (the noise-limited H scenes); lum_r2post is at or below chance on
lines, texture, outline (45-54). Field animals (R): best single reading lum_z2_log10 77.2, BL 64.2.

Set R by pair difficulty (|du| from the R1 pair fit, log2 px; 884 pairs): at |du| < 0.25 every reading is 53-60 %; at
|du| 1-2 Fusion 79.0, BL 68.2, z2 86.7. BL's field loss is not a near-tie effect.

## 3. The algorithms (one line each; detail goes to the docs outline, section 7)

- **Fusion Score** (merged11z): logistic of 5 inputs with Ln interactions + noise prior + burst terms (x_rel W 2.19; RB bl_term
  W 5.27 gated above Ln 0.60), weights from the retired 854 set. Strong at low ISO and on field bursts (87.8 / 74.8); weak on
  high-ISO stacks (69.0) because the base terms are chance there (50.2) and the BL term is clipped.
- **Box Edges fa_p** (Detail Contrast library p of the RAW box): outline / thin-line content at any ISO <6400; fails on
  texture and in noise; weakest input on field bursts (61.5).
- **fa_tile75**: steepness of the sharpest tiles; good on outlines (94.6), missing on 70 % of H frames (no edge tile: the
  No-Edge Rule), so it is silent at high noise.
- **Edge Steepness es_n50**: RAW-box median-tile steepness; ties fa_tile75 at low ISO and on C, reverses order on noisy
  texture (H texture 33.8): noise steepens it.
- **RAW Detail lum_r2post**: area-diluted spectral ratio; anti-informative on stacks with outlines (C-full 40.6, outline
  45.5), chance at high ISO; only useful on field bursts (72.9). Drop or refit.
- **RAW Detail lum_z2_log10**: the best single reading on field bursts (77.2) and ISO 1600-5000 (83.6); mediocre on H.
- **RAW Edge Width x_E**: G1xG2 edge width; strong on outlines (93.8), chance at ISO ≥6400 (55.3; few sparse edge px, KB 0).
- **Green Detail / Burst Registration x_rel**: in-band G1xG2 detail, burst-relative; robust everywhere (74-88), never best.
- **Band Ladder (RB72)**: five-octave G1xG2 ladder, burst-relative; best on every static stack, every ISO ≥6400 stack and
  every content tag, but 64.2 on field bursts and 79.4 below ISO 1600 (mostly R). Now gated off below Ln 0.60.
- **Ln noise interactions**: the refit keeps a strong Ln x z2 (-0.50) and Ln x es (-0.87) and a positive Ln x bl (+0.49):
  noise shifts weight from edge steepness to the ladder, as expected physically.
- **Absolute Focus subject stage, Diffraction Correction, Blur Meter, Blur Scale**: not readings on the judged crop; untested
  on pairs (Diffraction Correction is inside fa_p / fa_tile75 / r2post; its scaling moved the 854 AUC < 0.001). Blur Scale
  limits 1.5 / 3 / 6 px set the absolute target; the shipped cut 0.82 gives on set R purity (D < 3 px) 0.870, reach 0.667
  (275 frames, 37 bursts; R1 2026-10-14: 0.902 / 0.654 on 347).

## 4. Reweighting ideas, ranked (pilot numbers: LOSO, pooled H+C+P+R, paired vs shipped logit_crop)

| # | Idea | Fit | all | H | C-full | C+P sharp | R | ISO<1600 | Verdict |
|---|---|---|---|---|---|---|---|---|---|
| 1 | **Burst-Relative Refit, F4** (5 z + 5 Ln x z + x_rel + bl + Ln x bl + ln es_n50 + Ln x es, centred per burst, plus the base logit; ridge 1) | pairwise logistic | +11.2 [+4.3, +15.9] | +22.7 | +13.3 | -0.9 | -0.6 [-3.0, +2.1] | +0.8 | **pick**; passes the kill rule |
| 2 | Compact F2 (fa_tile75, ln es, x_rel, bl, each with Ln) | same | +10.9 [+3.7, +15.7] | +23.0 | +13.3 | -0.9 | -1.8 [-4.1, +0.5] | -2.7 [-6.0, +0.4] | fallback if 1 overfits new scenes |
| 3 | No-fit fixes: drop r2post; unclip bl_term / x_rel; BL gate off | none | +9.2 / +5.7 | +20.0 / +12.4 | +14.8 / +6.2 | 0.0 | -2.3 [-4.2, -0.3] / -1.3 | -1.5 / -1.1 | killed alone (R CI < 0); folded into 1 |
| 4 | Per-ISO-band weights (F3, three Ln bands) | same | +10.5 | +23.0 | +13.3 | -2.6 | -2.4 [-4.7, -0.1] | -3.1 [-6.1, -0.3] | **killed**: no gain over 2, loses on R and low ISO |
| 5 | Content / stability gating of BL (BL weight by burst registration score or subject motion) | to design | untested | | | | | | the only lever left for R (BL 64 there); needs a label-free gate |
| - | Ridge centred on the shipped weights | | numerical failure (Newton from the shipped start diverged; -8.4) | | | | | | not a result; rerun with step control if wanted |

All-data F4 weights (raw units): z_fa_p -0.18, z_fa_tile75 +0.76, z_r2post -0.05, z_z2 +1.09, z_x_E -0.55, Ln x fa_p +0.10,
Ln x tile75 -0.01, Ln x r2post 0.00, Ln x z2 -0.50, Ln x x_E +0.37, x_rel +2.78, bl +3.76, Ln x bl +0.49, ln es +1.46,
Ln x ln es -0.87; base logit weight 0.04 (within a burst the base logit carries almost nothing once the other terms are in).

Per idea, what the evaluation sees: wins on static stacks at every ISO (BL-driven), on high-ISO texture / flat content
(+23..+25), on outline-on-sky (+14); predicted losses: field bursts at low ISO (r2post's only home) and the sharp end
(C+P sharp, 117 pairs: no reading separates 1-2 px steps reliably). Kill criterion (all ideas): paired CI entirely below 0
on R, on ISO < 1600, or on C+P sharp, or no pooled gain with CI above 0. A refit ships only after a held-out test on newly
rated bursts (the validation set, section 6) with the same criterion.

How the absolute level is set (derived, 5ad; pilot measured): pairs fix only within-burst weights up to scale. The plan is
a two-part logit: level = calibration of the burst median (stage B: u ~ c0 + c1 base_median + c2 Ln, fitted on anchored
frames: the anchor pairs give the px scale, the near-miss grades N give absolute grades), spread = the refit's centred
term with its own slope c3 fitted on the same u. Cuts then come from u_hat at the Blur Scale limits (sharp: u_hat < log2
1.5 for the strict read, 3 px for the shipped sharp / slight line; the owner prefers strict: keep the purity-0.90 target of
R1). Pilot on set R (275 frames, 37 bursts, LOBO): shipped 0.693, two-part 0.652, centred term alone 0.361; stacks (H, C)
not testable (only 31 frames with se < 1 log2). So the absolute calibration waits for sharp-end anchored ratings.

## 5. ResFiLM salvage verdict

Useful: (1) the exports `nn-train-export` (H: 1108 decided pairs, 23 series, crops `(36,480,480,3)` and G1/G2 planes
`(30,271,271)` per series), `nn-train-export-c2` (C+P: 339 decided pairs, 50 series, crops, planes, `series_map.csv`,
owner exclusions applied): a frozen, replayable copy of exactly what the owner judged, so any new reading can be computed
offline without the SSD; (2) `eagle-beatbl/feat_*.npz`, `rb72.npy`, `rb_exact.npz`: Band Ladder octave and tile features for
1290 frames; (3) `nn-runpairs-eval/hiiso/pair_table.csv`. Not useful: the torch caches (`resfilm-*/*.pt`, 0.6-2.5 GB),
`fake-c` (synthetic), `nn-run2` and `nn-design/bundle*` (agent / machine px labels: keep out of a human loss; usable only as
a synthetic pre-check), every `G` block (retired 854). Caveats: old ResFiLM folds use the wrong H scene rule n // 4; v1 C
export keeps the excluded two-subject bursts; H `features.csv` has gd/mg columns only for series 0-11. The refit needs no
new extraction: the pilot's `val/` + `valR/` score caches are the ready per-crop feature table (all 14 columns, current
version).

## 6. Pairs to rate (prepare required pairs)

1. **Validation set, 40 bursts** (`MAGPIE_RAWS/validation/`, 697 frames, ISO <1600 14 / 1600-5000 11 / ≥6400 15, chosen
   where the old scorers disagree): the held-out acceptance test of the refit. Rate in the 6-answer gap mode plus 3 extra
   sharp pairs; never train on it (its README).
2. **Scene-matched low-ISO ladders** (same scenes as H, from the 2026-10-14 cards, `_scratch/pairs-hiiso-cands.csv`):
   card-1014 scenes 4, 7, 10, 11, 12, 14, 15 at ISO 100 / 800 / 1600 (stacks 30-31, 42-43, 53-55, 58-59, 63-64, 72-73, 77-78,
   81), card-1014b scenes 0, 3, 4, 5, 6 at ISO 100 / 800. Separates the ISO effect from content (today H is ISO ≥6400 only
   and C mixes scenes and ISO). 9 frames around focus each, windows picked with the agent |c| labels (selection only).
3. **Sharp end**: for each of the 38 C and 12 P gap bursts, 3 more pairs among the top 4 (1v4, 2v4, 3v4): about +150 sharp
   pairs (117 now), and redo b373 / b374 (pigeons, the only feathers close-up: 12 pairs).
4. **Field bursts**: R is the weak regime and the noisiest (77 % repeat agreement): 20+ new field bursts at ISO ≥6400 and
   ISO <1600 with the subject box set by the owner, to test idea 5 and to give the absolute stage anchored field frames.
5. Content still missing: motion (only motion-marked frames, 24 rows), flat low-contrast outside H scene 3.

## 7. Outline for `docs/sharpness_algorithms/` (draft, not final prose)

Files: `README.md` (index; ground truth and protocol; ISO bands; content tags; the agreement table of section 2; how to read
a page), `fusion-score.md`, `box-edges-detail-contrast.md` (fa_p), `tile-steepness.md` (fa_tile75, No-Edge Rule),
`edge-steepness.md` (es_n50), `raw-detail.md` (lum_r2post, lum_z2_log10), `raw-edge-width.md` (x_E), `raw-noise-term.md`
(rb_sn, Ln, Noise Ceiling), `green-detail.md` (Green Detail and Burst Registration x_rel), `band-ladder.md` (RB72, gate,
clip), `absolute-focus-subject.md` (subject stage, Subject Veto), `diffraction-correction.md`, `blur-meter.md`,
`blur-scale-and-levels.md` (limits, cuts, strictness), `pair-ratings.md` (sets H, C, P, R, N, read rules, exclusions).
Sections of every algorithm page: what it measures (one paragraph, the physics); inputs and code (module, version
constant); where it enters the score (logit term, weight, gate, clip); strengths; weaknesses; by ISO band (table: <1600,
1600-5000, ≥6400, agreement with CI and n); by content type (lines / outline on sky, feathers-fur texture, flat low-contrast,
busy background / twigs, motion; "untested" where no rows); evidence (protocol, rows, label source, note links); open
questions; history (versions).

## 8. Derived vs measured

Measured (human picks): every agreement, paired difference, repeat-consistency and absolute-pilot number above. Derived:
the identifiability argument (only within-burst weights from pairs, 5ad), the two-part calibration plan. Agent: content
tags, the scene grouping of C. Guess: that a registration / motion gate can recover BL on field bursts (idea 5).

## 9. Follow-up 2026-10-18: RAW Detail, RB vs BL, shot list

Protos `proto/2026-10-18-rawdetail-levels.py`, `proto/2026-10-18-rb-vs-bl.py`, `proto/2026-10-18-valset-afbox.py`
(the validation set scored read-only on the AF box, base logit, no labels used). Outputs `rawdetail.txt`, `rb-vs-bl.txt`,
`valset/afbox.json` in the scratch folder. Shot list: `notes/eagle/2026-10-18-shot-list.md`.

- RAW Detail: removal from the ranking costs nothing (F4 without both +11.4 [+4.5, +16.2]; vs F4 without r2post +0.3 [-0.1,
  +0.6]). Level shares on the validation set: unsure 24.1 % shipped, 8.3 % with both terms neutral (ISO >= 6400: 34.1 -> 1.0 %),
  sharp 50.2 -> 35.0 %; the cut raise alone explains 39 of 168 unsure frames. Recommendation: remove both, then recalibrate the
  intercept, the noise prior and the cuts on the near-miss grades N and the anchored pair px (stage B), with the strict
  purity target. No rework: a burst-relative fine-band reading is what Green Detail and the Band Ladder already are.
- RB vs BL: RB is at least as good everywhere measured (H + C2), +1.5 [+0.7, +2.7] pooled; a mixture loses -0.3 [-0.7, -0.1].
  Keep RB alone. Untested on field bursts (R).
