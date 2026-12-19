# eagle knowledge base: RAW and JPEG sharpness, noise, SNR

Condensed digest of the Magpie noise and sharpness record. Facts, numbers with protocol and row counts, causes, open
questions. Every result is labelled with its label source: **human** (the user's own grades or picks) or **agent**
(Claude agents acting as raters, or automatic proxies). First built 2026-10-07.

Units: "sensor px" = full-resolution photosite pitch; "half px" = one Bayer-plane sample (2 sensor px); frequencies in
cycles per half px unless stated.

## 00. Current state, owner rules and working assumptions (as of 2026-10-27, merged33 on branch retire-jpeg; read first)

Rebuilt by magpie from the owner's own messages of 2026-10-14..26 and the shipped code. When an older section disagrees,
this one wins; sections 1 and 6 are kept as history. Owner quotes are verbatim.

### 00.1 The shipped level (field/levelv3.py, default since merged30; merged31 EpK; merged32 two-pass Box Edges; merged35 uncap; merged36 input guards)

- u in log2 sensor px (equal-disc diameter). Readings per frame, on the user's box or mask only:
  - Box Edges: `fa_tile75` = 2^mean(log2 q75) of the 120 and 240 px tiles (sharplib `sharp_measure_tile`; `rb_es_q75_2p`). Since merged33 (owner 2026-10-27: "Alright, retire the JPEG path.") the RAW Box at every noise level; the JPEG Box Switch, JPEG Tone Gate and noise route are retired, the embedded JPEG box feeds J5 only (non-CR3 / no RAW Box). The BE offsets o_jpeg, o_jpeg1 stay in the dict but no CR3 frame applies them; BE's a, b are identified by the RAW rows alone (free JPEG intercept and slope in the Tobit fit), so no refit is needed for them; the RAW line's low-noise end (sn < 1.70) has no u_geo RAW rows (fit rows ISO >= 800 were JPEG below 1.70) and is an extrapolation at Ln <= 0 (drift term 0 there).
  - Spectral Cutoff (`raw_cut`, G1xG2), censored at the green Nyquist pin 2.0; its forward line carries the content term g (c_zc - C_REF) (D2).
  - RAW Edge Width `ew_s` (Gaussian edge sigma, px), only when the fine band is detected (z_f = 10^tdf >= 3); censored at u_floor = log2 hypot(D_PIX, KD airy), KD 0.6; at the table floor (ew_s <= 0.40) it enters the posterior as a censored term, no min (D3, merged31).
- Posterior over u on a grid (flat prior), median = u2; u = min(u2, max(u_ew, u_floor)) off the floor.
- Limit (D6): u_lim = log2 hypot(D_PIX 0.9, KD_LIM 0.42 * airy) + BETA Ln. KD_LIM = 0.80/1.9, derived (physical diffraction scale), not fitted. S = 100 * 2^-max(0, u - u_lim). Bands: sharp >= 74, likely >= 45, soft >= 28.
- Smear (D4): a smear-detected frame is held between Soft and Probably sharp. Unmeasurable (D5: z_f < 3, no smear, no cutoff): no level, no rank, shown as "No edge". Noise-limited (z_f < 3 and sn_ref > SN_CLIP): no S.
- Input guards (merged36, `levelv3.gate`, before D1-D6; item 00.6-10): PIN guard, a cutoff at its lowest-bin floor 1/128 c/px (cutofflib state 'floor') with c_zc < 0.5 or None is no reading (so D5 can fire although Box Edges is present: card-101 R52_3281, Box Edges alone would give S ~75-89; D5 ignores Box Edges by design, same as a too-small cutoff window); Texture Width Gate G1, no Box Edges tile and raw_cut < 0.08 c/px -> ew_s dropped. merged35 (texture uncap): capped = smear only.
- Burst rank = competition rank of the shown S (ties share, no tiebreak). There is no other rank formula.
- Numbers at merged32 (validate.py recomputed from the RAWs, 1478 H/C/P pairs, ties 0.5): 1139.5/1478 (77.10 %), no set/band CI below 0 vs merged31; eyes 21/26 within one level (PASS), owner-sharp eyes Soft or worse 0/15; diag Cases 2-7 and 9 pass, Case 8 fails (known); shares on six rated shoots 44.6 / 14.3 / 19.9 / 21.2; N AUC 0.774. The m27-1 order had 87.08 %; the drop to ~77 % is the accepted cost of rank = S.

### 00.2 Algorithms: in, advisory, retired

- **In the level:** Box Edges (two-pass), Spectral Cutoff, RAW Edge Width (gated, censored bound), the fine-band Detail SNR `tdf` (as the z_f gate), Frame Noise / `sn_ref` (limit and drift only), the smear detector (cap).
- **Advisory only (shown, never in S or rank):** Green Detail, Burst Octaves ("GD/BO - advisory, I insist", 10-19: a bird flying diagonally at the camera with flapping wings gives them no shared detail); Edge Steepness ("edge steepness can stay an advisory", 10-25); Burst Smear (parked 10-24).
- **Retired / killed:** Band Ratio level (5bq, 5br); RAW Detail as a level input (back since merged38 on plain targets only, item 00.6-14); the RAW Edge Width posterior and Line Width variants (10-25); the merged28 gate ("retire and don't bother"); user fusion sliders (10-26); ResFiLM; Defocus Map; DOF-quantile Box Edges, RAW Edge Areas, edge-anchored Box Edges, EA_c (5cd, 5ce); the ew table extension (5cf). Detail Contrast p and Stage A survive only on the `MAGPIE_LEVEL=off` debug path.

### 00.3 Owner rules (hard; a design that breaks one is rejected)

1. **One-shot.** "Single shot algos only. 100% for all frames is acceptable. That's what a burst being fully in focus is." (10-25). "Burst relativity should have never been added to the fusion score due to AF points instability" (10-22/24). Burst-relative *smear detection* is allowed (10-24), but it is parked.
2. **Rank = score.** "Ranking vs scoring ... no, we must not [use different formulas]" (10-25).
3. **Sensor + lens physics.** "Sharpness must only be based on what the lens + sensor can deliver" (10-25). No fixed credits or bonuses; lens, diffraction (past the DLA, from pitch and f-number) and noise are separate terms; px constants scale with the body ("we don't want Canon R6 (20Mp) users to have all their frames rated as soft", 10-17).
4. **Noise sets the ceiling, it is not a penalty.** "it should limit the max sharpness that's considered 100%, but not affect the score directly" (10-24). The switch factor is a noise value (sn_ref), not EXIF ISO (10-19).
5. **Motion always counts.** "I don't want frames that are motion blurred reading as sharp, Probably sharp at most" (10-23); heavy smear may drop to Soft: "treat smear on the same scale as sharpness" (10-24).
6. **Target ROI.** Every algorithm runs on the box or mask the user provides; no AF-box-vs-subject branches; no-target frames stay unrated (10-16, 10-17).
7. **Strict, not lenient.** "It has to be just right" (10-23); "Stricter limit it is" (10-26). Shares follow the physics limit; the old 5/15/35/45 target is superseded.
8. **Algorithms, not weights.** "we're only fighting with the weights, and not algos themselves ... nail sharp v soft determination, from there we'll work on the sharpness falloff" (10-24). Run each algorithm individually and find where it peaks before fusing anything.
9. **Bias towards sharpness inside the crop.** "if the segment of the crop is completely blurred - it gets rejected, and we focus on where the actual texture/edges lie" (10-19).
10. **High ISO.** "I'd prefer confidence at lower ISO's, I think 25600+ are pretty much lost for most algos and we should not try to stretch them this far" (10-25); favour Spectral Cutoff at high ISO; noise-limited boundary option A (sn_ref 8.94): "if 25600 is shot in a sunny day there might be enough detail to resolve".
11. **Display fixes never touch scores** ("fix them for the visual layer only to avoid affecting the scores", 10-24).
12. **Diagnostic cases** are acceptance checks; never fit or sweep a constant against them. Case 6 tie OK; Case 2 strict 0609 > 0608 ("0609 is indeed cleaner").
13. **Unsure for every can't-rate state** ("Unsure for all can't-rate states.", 10-27): no edge, noise-limited, no reading, errored, no target, no subject and no data all show Unsure, with the reason and the remedy in the note and the tip; never fall back to the retired library box-only level (merged34u gives noise-limited and no-reading frames mg_level unsure). Empty Target and multi-point no-target frames keep mg_level '' but get fa_level nodata / level lost in af_field.rescore_merged, score_target.rescore and burst.verdicts, so they never show a library level. Noise-limited is sn_ref > 8.94 (set by ISO, not exposure) with z_f < 3: blur and noise cannot be told apart (eagle review, 10-27).

### 00.4 Ground truth and how to read it

- Pair sets H (high-ISO stacks), C (card stacks), P (AF-pulse bursts): 1478 owner pairs; the only order ground truth. Validate with `analysis-scripts/pairval/validate.py`, recomputed from the RAWs at the commit under test (runner `.claude/skills/magpie-harness/scripts/mh_truth.py pairs` (or `gate` for base vs new)), and the Ground Truth Order Stability table of docs/RULES.md. Top-5 flips are not acceptable to the owner.
- Level evidence (`analysis-scripts/levelcheck`, runner `.claude/skills/magpie-harness/scripts/mh_truth.py levels`): eye boxes (26, owner grades; owner: "I'm not certain about the absolute sharpness ratings, but sharp vs soft should be accurate"), card peaks (binary split only), diag cases 2-9, N near-miss grades (info). An owner eye database is coming: validate against it when it lands.
- u_geo through-focus stacks: the sharp reference for single-shot sharp vs soft. Owner reading rules:
  - On the new stack card the sharpest frames are 1-2, not 0: "perhaps Canon focus stacking does a step back of the autofocus before the stack begins"; some peaks land on frames 0-3.
  - Skip stacks below ISO 800 (hand-held motion smear).
  - Double-peak stacks are invalid: C3 ISO 25600 and 10000, C6 25600, C8 4000, H3 6400/12800/25600, all of H4, H5, H6.
  - Burst Octaves is an accepted frame of reference on static stacks ("I agree with Band Octaves in all if not most of these stacks").
- Owner caveats on other labels: small low-res crops disagree with Band Octaves; the 1/120 card is mostly motion-soft (not usable as sharp references); fast shutter does not rule out motion ("I whipped the camera pretty hard"). The 854 set is retired (supplementary only).

### 00.5 Working assumptions (believed, not proven; re-test when evidence arrives)

- Box Edges under-reads in-focus eyes at f/2.8 and wider (5cd): content or lens, unresolved. The owner's hypothesis: "Wider aperture - less DOF - less sharp areas in the frame". A face-print through-focus stack would settle it.
- Edge Capture (5ch): a fixed AF box catches a high-contrast outline (jaw on shirt) when the subject moves, so Box Edges and RAW Edge Width read it instead of the eye. 23 % of a 145-frame sample are border-sensitive. The owner sees motion smear as making lashes "look thinner".
- The RAW Edge Width reading floor is about 0.45 px; its step table ends at 0.40 px. Readings at the floor are censored, not exact.
- The Spectral Cutoff drifts with noise. The drift line comes from the card ISO ladder (5bz).
- S is uncalibrated at high noise, while the rank is not (5by).
- Underexposed frames (R52_2706): the JPEG is rejected (tone range 5) and a 4-tile RAW Box reads 0.233 → 100 Sharp. Not yet confirmed by eye. The owner suggested exposure normalisation (+3 EV showed detail).

### 00.6 Recommendations and open questions (ranked)

1. Edge Capture fix: (a) register the box on the same subject content within a burst. The owner must say whether this fits the one-shot rule (registration only, no burst terms). (b) Border Taper in sharplib, which needs ~10 moving-subject bursts with ~6 owner pairs each on AF-box rows to test.
2. Content classifier (owner, 10-24: "we need a classifier for these three [edge / texture / unreadable], so we can pick the algos that work best on that type of content"): Content Router v2 (5bt) is the start; unreadable → no level.
3. H set weak cell (74 %); Case 8 (eye pooled with softer hair in a 212 px box).
4. Sharpness falloff (the level between Sharp and Very soft) is the next stage after sharp vs soft. The thresholds are deferred: "focus on the numerical rating, we can set the sharpness thresholds later" (10-24).
5. Speed: the two-pass Box Edges costs +25 % of the first pass.
6. JPEG Box Switch (5cj, 2026-10-27): at merged32 the Camera JPEG box is no better than the RAW Box below sn 1.70 (Box Edges S - J
   +0.8 [-1.1, +2.8], 1285 owner pairs); owner decided to retire it (merged33). Gate vs merged32 (H/C/P, owner pairs, recomputed):
   1135.5/1478 (-4), 11 flips (+3/-8), top-5 10 flips (+3/-7), all on C/P pairs below ISO 1600 (125 pairs: -3.2, scene CI
   [-6.6, -0.4], burst CI touches 0; exact sign test on the 11 discordant pairs p = 0.23 two-sided); eye 21/26 both, diag
   identical, N AUC 0.774 -> 0.770; shares sharp 44.6 -> 46.6, frames at S 100 877 -> 1076. Open: the card rule was not run (SSD
   unmounted); check the RAW line on the ISO 800-1250 u_geo stacks' RAW Box readings (mean residual within +-0.1 log2).
7. Box Edges Noise Range Floor (be-darkgate, merged34 candidate, eagle review 2026-10-27; `notes/2026-10-27-box-edges-noise-floor.md`):
   floor max(40, 8 x sd_lut), sd_lut from synthetic flat patches through the box pipeline. Real-frame check (eagle probe, far-defocused
   boxes, unclipped 11x11 windows, range/sd_lut): lossless ISO 6400-25600 (H, 5 frames) q50 5.5-6.2, q99 8.2-9.7 vs synthetic 4.9/7.5
   (model 15-25 % low; NRF passes 0-8 % of samples vs 96-100 % at the fixed 40); C-RAW ISO 100-2500 (card3, 7 frames) q50 2.7-5.2
   (model up to 1.8x high on tone-lifted boxes, effective K 9-14 real sd). In-focus lossless high-ISO boxes (7 frames): x +0.00..+0.03
   log2, tiles kept. Agent probe, no labels. Gate: pairs +3 (5 flips +4/-1, top-5 +1/-0), eye/diag/N unchanged; st24/25 deviation.
8. Box Edges Tone Anchor REFUTED (eagle proposal 5.5; branch be-gainanchor, `notes/2026-10-27-box-edges-gain-anchor.md`, card3,
   agent labels): gain 0.79/p99 or min(0.18/median, 0.79/p99) for the Box Edges grey. Cause confirmed (same luma, only gain:
   st27/28/20/21/15 20/20 -> 0/20) but every arm also drops all readings on the S6/S7 black-object scene at every exposure
   (st23 ISO 100, st29-32 well exposed; R52_5080 Sharp -> Probably sharp), breaks st18's focus curve (capbe); p99 arms move
   flat far_res -0.06..-0.21; synthetic noise-only box reads equally in every arm at sd >= 12 grey (anchor needs bright
   content in the box). Reason: any exposure-invariant tone + fixed 40-grey range gate = a fixed scene-contrast threshold;
   st23 vs st28 (same scene, 2 EV) differ only in SNR, so only a noise-referenced floor (item 7) separates them. Combo
   capbe + nrf: presence is monotone in the floor (legacy_es_q75 tile test is absolute: c >= min_cand, need(c) monotone;
   two-pass = OR), so on card3 combo <= capbe on S6/S7 and = nrf on flat: dominated by nrf.
9. Texture uncap (merged35, owner 2026-10-28 "uncap the texture only frames, let them rise to sharp"): capped = smear only.
   Ladder rescore through read_frame + merged.explain (agent labels, valid peaks, flat texture) reproduces Part 2: S >= 74 at
   step 0/1/2/3/4-8 = 82/79/67/46/8 % (n 68/136/119/87/356), u bit-identical on 754 frames. Far frames |di| >= 5 reading Sharp:
   45/1368; 8 RAW Edge Width gate leaks (brief 5.2 + leaf edge run 6); 36 a hidden credit of the CUT2 content term: raw_cut at
   the 1/128 pin with c_zc < 0.5, blur-evidenced, g -1.91 extrapolated below the fit support puts u2 at -0.3..+0.1 (S 100) where
   CUT1 reads 6.67. Guard 'pin and c_zc < 0.5 -> cutoff left out' removes 36/45 far Sharp at a cost of 2/176 near-peak Sharp
   (threshold from the ladders; check against the CUT2 fit rows' min c_zc first). Gate: pairs 0 flips, eye/card/N/diag
   unchanged, 9 of 4172 shoot frames to Sharp (none at the pin). Shipped as merged36 with item 10's G1 (owner 2026-10-28).
10. Collaborator (Gemini) edge / Fourier findings, eagle review 2026-10-28 (`notes/eagle/2026-10-28-edge-fourier-review.md`;
   recomputed from stored features with S parity 869/869 pair frames, 2840/2840 ladder rows). PIN guard alone moves 0 pair
   frames. Cutoff gate G1 (raw_cut < 0.08 cy/px, the fine band's lower edge -> drop ew_s) on texture-only targets (no Box Edges
   tile): pairs +3 (+4/-1, owner), top-5 +3/-1 (the -1 an ISO 51200 H pair); with PIN, ladder far Sharps 45 -> 3 (agent
   labels), texture |di| <= 1 Sharp 176 -> 174/231. Its "sn < S0" leg adds only 2 deep-soft C pairs and was scoped post hoc
   around eye R52_0044. Floor cliff in level v3 (D3): at ew_s <= 0.40 only a censored term (sd 1.36 log2 in u) enters, off the
   floor the hard min(u2, max(ue, uf)) binds: synthetic S 17 at 0.400 vs 92 at 0.405 (and up to ~1.1 px at Airy 1.0);
   non-monotone, open design question. Selected-noise excess in rawedge: 2.97 is the slope c = (2d^2/(s^2+d^2))^2 at SF; the
   G1xG2 energy carries c^2 (~8.8 theory, 8.0 discrete; SC 0.026). Rejected: F2 Case 8 block pooling (fitted to the diag case;
   0.405 clamp = hidden credit), F3 (in-sample on the low-noise pairs, top-5 losses), F4 smear cap veto (rule 5: directional
   motion keeps the radial cutoff and ew). Open: F1 one-bin notch bridging (sound, pair-tuned), F5 border taper (item 1(b)),
   a fourth scale. SHIPPED merged36 (owner 2026-10-28: "51200 ISO flips - eh, if lower ISO frames turn out better - worth it.
   As I stated, we limit the workable range between 12800 and 25600, that's roughly where the detail turns to mush."):
   levelv3.gate = PIN guard (part content; c_zc 0.5 lies below the CUT2 fit support, min c_zc 1.254 on the 447 u_geo rows,
   0 fit rows pinned with c_zc < 0.5) + G1 texture-only, no sn leg (part ew). MODEL_V only.
11. merged37 (owner 2026-10-28 "Implement Floor cliff, H1-a, F5", eagle-reviewed): floor cliff removed (opt_a2). At ew_s <= 0.40,
   u = min(posterior with the censored floor term, max(u_ew, u_floor)); monotone by construction (the censored term only lowers the
   median). Gate vs merged36 from the RAWs: pairs unchanged, 0 flips; eye 21/26, AUC 0.794 -> 0.809, owner-sharp R52_0529/0630/0698
   -> 100; N AUC 0.726 -> 0.733; diag unchanged (Case 2 0608 99.1 < 0609 100). Ladders + card3: 7/2867 moved, all at or next to the
   peak; far ew_s 0.40 pins are held out by z_f >= 3. opt_a alone inverted Case 2.
   H1-a refuted (numpy reference, branch m37-h1a, not merged): subtracting n_core sqrt(v1 v2) nu_core(t) (nu from 240 unit-noise
   draws, nu_f / nu_m 8.86 = c^2) books the noise-only excess to signal-selected core pixels: weak real synthetic edges all go
   lowsnr, s 1.0 at amp 30 reads 2.34; RAWs: eye R52_0044 100 -> 15.8, R52_0759 99 -> 21.9, Case 7 81 -> 47.6, Case 5 81 -> 63. The
   band sums carry most of the excess (nu_band 4.37 vs nu_core 0.73 per core px at SF). Far-frame protection rests on the z_f gate.
12. F5 Border Taper ported (merged37 item 3, off by default, MAGPIE_BORDER_TAPER, '+tp' keys): Tukey taper (alpha 0.25, w_min 0.15,
   set on 0504/0505, not derived) on the RAW Edge Width detection z and block weights and on the Box Edges selection key. On vs
   merged36 from the RAWs: pairs 1146/1478 (+15/-10), top-5 +8/-7, eye 19/26 FAIL, Case 5 81 -> 64, N AUC 0.735, bif 27/31 movers
   down. Pending: moving-subject AF-box bursts without burst 156, against an off baseline read through the numpy reference too.
13. RAW Detail on plain targets (merged37 item 4, owner "re-add raw details ... plain non textured subjects"), level part rd, OFF
   by default: line x = -log10 z2 = -1.213 + 0.058 u, sg 0.226 (sd_u 3.9 log2 px), only with no Box Edges reading, c_zc < 1.25,
   z2 >= 5.82 (3 null sd), never alone. Ladders (agent labels, 747 plain reads): detection informative (29-36 % near focus vs 2 %
   at 3+ log2 px), size not (LOGO 2.97 vs 3.19 log2 px, 7 %, under the 10 % kill; 42 reads, 2-3 targets). The line fitted on
   detected reads only turns a weak detection into blur (u ~ 7.7 at threshold; peak frame 89.8 -> 73.3); owner sets see nothing
   (0 frames move). Next: a detection-probability term with Ln, and owner pairs on plain targets.
14. merged38 (owner 2026-10-28 "Turn on the rest of the rd improvements, turn it on in the main score"): rd ON by default, RD refit
   as a Tobit on ALL 747 plain valid-peak ladder reads (agent labels), x = -log10 z2 = -0.816 + 0.125 u + 0.207 max(0,Ln), sg 0.466;
   detected (z2 >= 5.82) -> Gaussian density, not detected -> censored log P(x > -RD_Z | u, Ln) (levelv3.rd_ll). Pre-registered
   logistic P(det | u, Ln) failed its kill (b CI [-0.83, 0.43], LOTO = Ln-only: low-noise detections all far, 6 targets); Tobit
   (added after, named the forking path): LOTO 0.2296 vs 0.2434 without u, b CI [-0.023, 0.184] (kill fires narrowly), shipped as
   the unbiased form on the owner's direction. Gate vs merged37 from the RAWs: pairs/eye/card/N/diag/shares unchanged (0 flips; 0 of
   5075 shoot frames); owner card peak R52_3875 (sharp) 78.7 -> 96.7. Ladders: 553 plain reads move (mean -0.3..-1.2 S), merged37's
   dropped peak 98.1, 6 leave Sharp (1 near-peak not-detected 0.36 log2 px off, 5 far), within-run Spearman 0.732 -> 0.731.
   notes/2026-10-28-merged38.md.
   eagle review (10-28, same ladder data, agent labels, 6 targets): (a) 120 of the 747 fit reads (17 of 42 detections, all
   s3e-leaf) have no raw_cut, so posterior() never applies rd to them; s3e-leaf alone holds 22/42 detections and 10/13 near-focus
   ones. On the 627 raw_cut reads the threshold Tobit's u fails both kill legs (LOTO 0.1655 with u vs 0.1599 Ln-only; b
   lower CI bound -0.02, 200-rep target bootstrap; notes/eagle/proto/2026-10-28-rd-tobit-censor-review.py). Also u-only LOTO 0.2040 beat u+Ln 0.2296 on all 747. (b) Censoring at the detection test is a cliff: z2 5.7
   vs 5.9 moves the posterior median 0.03-0.16 log2 px (synthetic cut posterior sd 0.4-0.8, Ln 0-2; larger at high Ln), and the
   ladder peak s3g-cardboard|6|1|2 sits at log10 z2 0.79 vs threshold 0.766. (c) Censoring at the stored floor (Z_FLOOR 0.3,
   x >= 0.523; 285/747 floored) uses every sub-threshold value and is near-continuous (Mills ratio): raw_cut reads a -0.301,
   b 0.048, c 0.043, sg 0.483, b CI [0.010, 0.111], LOTO 0.7120 vs 0.7166 Ln-only (both legs pass, barely; sd_u ~10 log2 px,
   near-zero weight). Third forking path, eagle's, post hoc. (d) z2 does not follow 1/sn_ref^2 (physics c = 0.602 per Ln;
   fitted 0.04-0.40, fixed 0.602 worse LOTO): on the ladders z2 is not a clean fine-detail SNR; open why.
   SHIPPED form (magpie after the review, merged38 final): floor censoring (c) on the exact population the level applies rd to
   (plain, c_zc present, raw_cut left after the PIN guard: 439 reads, 277 above the floor), Ln clamped to [0, 2.0] (RD_LN_MAX) in fit
   and level: a -0.289, b 0.069, c 0.094, sg 0.729 (sd_u 10.6 log2 px), LOTO 1.0412 vs 1.0429 Ln-only, b CI [-0.003, 0.172] (touches
   0: kill fires narrowly; eagle's 627-read version passes narrowly). Gate vs merged37 from the RAWs: pairs/eye/card/N/diag/shares
   unchanged (0 of 5075 shoot frames); R52_3875 (owner sharp, z2 13.3 detected, Ln 2.0) 78.7 -> 84.6. Ladders (in-sample): 596
   move, |dS| <= 5.6; peak s3g-cardboard|6|1|2 89.8 -> 93.0 (no penalty), near-peak s2b-drawing|5|0|2 78.1 -> 78.7, 1 far read
   (3.9 log2 px off) 73.9 -> 75.6 enters Sharp; within-run Spearman 0.732 -> 0.730 [-0.007, +0.003]. The threshold form above
   (first paragraph) was the first commit of the branch, not shipped.
15. Anchor Tracker (branch anchor-revive, eagle review 10-28): H3 carry of a textured anchor in the user's box, box translated. Its boxes feed S
    through the Subject zones like the Detector Tracker's (subject_target.rows). Prior record (human point labels, 19 runs / 8 bird bursts,
    spike3/4): H3 hit@3 56.8 % [35.7, 75.7], first loss median 15 frames, never lost 42 %. Lost-score AUC: NCC 0.559, log peak ratio 0.711,
    H3-vs-M2 disagreement 0.839 [0.573, 0.971]. Built after review: disagreement > 3 % width -> 'coast', MAX_COAST in a row -> 'lost'.
    DECIDED 10-28, option C (owner: "Anchor tracker should go through the same processing as the subject tracker from the sharpness ranking perspective. Looks like the C option to me."): anchor frames feed S, level and rank like the
    Detector Tracker's; Anchor coast frames are Unsure (zone_hold, rawgate.ANCHOR_COAST_WHY) and out of the rank. Detector coast unchanged.

16. Spectral Cutoff content term (eagle 2026-11-11, `notes/eagle/2026-11-11-cutoff-two-limit.md`; owner 11-11: Burst Octaves is the
    reference at extreme levels on static stacks). The u1 -> u2 rank loss on H is the content term alone (u2 with g = 0 = u1 within
    -0.1; H u2-u1 -6.1 [-8.5, -3.7], owner pairs). Cause: c_zc is NOT exogenous to blur. Within-stack slope -0.133 log10 per log2 px
    at u >= 3 (u_geo rows), -0.010 at u < 2; disc-MTF physics predicts -0.088 and -0.001 (coarse band f < 0.03 c/px; disc MTF(0.03) 0.52
    at D 23 px, 0.22 at D 32). Within H bursts Spearman(c_zc, Burst Octaves score) +0.87. Bins 2-4 or a cutoff-tied band are worse
    (slopes -0.37/-0.32 at u >= 3); bins 0-1 less (-0.08) but DC-dominated. Any content credit rewards the blurrier frame; the forward
    nll on u_geo rewards c as a blur proxy, so LOSO nll is the wrong criterion for c-dependent forms (use within-stack order).
    Two-limit TL4 (soft max of x_snr(c), x_blur(u), p 4): LOSO 0.679 vs CUT2 0.974, CUT1 1.018, but within-stack concordance 0.880
    vs CUT1 0.953; KILLED (H S -0.1, H 12800 -1.6 [-3.2, -0.3]; eye FAIL, Case 2 tie). Content off: H S +2.9 [+0.5, +5.5] but eye
    FAIL (R52_1018 Very soft), LOSO fails. G06 (content only when raw_cut >= 0.06 c/px, derived): pairs 1171.5/1478 (+48/-18), top-5
    1 flip, H S +2.5 [+0.4, +5.0], u +3.7, diag PASS, eye FAIL on R52_1018 only (owner sharp: raw_cut 0.0556, c_zc 1.48, BE 0.191,
    Ln 0.87: low cutoff from plain content). One-shot (raw_cut, c_zc) cannot separate plain content from blur-lost content. Next:
    joint p(x, c | u) with c = c0 - kappa(u) (kappa from the disc MTF), c0 prior from in-focus u_geo rows; BE arbitrates. U_GRID
    lower edge -0.5 acts as a prior (-1.0 costs C S -1.5 [-3.2, -0.3]; u_floor bound costs C u -2.2): keep it, state it. H peaks on
    the Burst Octaves reference read 0/8 Sharp in every form (S 28-64): a separate question.
17. Joint cutoff model JM (eagle 2026-11-11 round 2, same note section 9; the last round on the content term). c = c0 - kappa(u),
    kappa from the disc MTF (disc LSF sd = D/4 checked; amplitude regime; physics slope -0.071 vs observed -0.133 log10/log2 px at
    u 3-6.5, 1.9x gap left unfitted), c0 prior from in-focus u_geo rows (m0 2.637, beta -0.062 per Ln: c_zc nearly noise-free, an
    amplitude SNR would give -0.301). K3 PASS (LOSO within-stack 0.948, inversion median 0.523; the c marginal is what holds order,
    0.869 without). K1 PASS (owner pairs 1173/1478 vs ship 1141.5, H +2.5 [+0.2, +5.2], top-5 13 flips +7/-6). K4 PASS (far Sharp
    0/199, C peaks 20/23; round-1 "ship far Sharp 1" was a peak-selection bug, ship is 0). **K2 FAIL**: eye 20/26, R52_1018 Very soft
    (S 16), Case 2 tie. Mechanism: coarse-band content does not predict the fine-band SNR (eye boxes: low c, fine lashes), so every
    two-limit form softens near-focus frames; the "BE arbitrates" prediction was wrong. Stop rule fired; decision is magpie's (ship
    nothing, or G06 to the owner with the R52_1018 cost). H peaks: 2/8 truly soft by geometry (H2 6400, 25600); 6/8 in focus (u_t
    0.22-0.86) but BE, cutoff and Edge Width all read u 0.9-1.5 with u_lim 0.16-0.37 and the cutoff at its SNR limit. Open: a noise
    de-biased edge reading or a steeper limit noise term (BETA·Ln 0.12) for ISO >= 6400; untested.
18. Maths-audit spikes (eagle 2026-11-11, `notes/eagle/2026-11-11-audit-spikes.md`). (a) EW as credible bound u = min(u2,
    max(u_ew + sd_ew, u_floor)), sd_ew = sigma(sg, Ln)/b (1.36 log2 px): KILLED. Owner pairs (human) 1139/1478 vs ship 1141.5,
    H 6400 -1.1 [-2.3, -0.3] scene CI below 0, P +2.1 [+0.0, +6.8] not above 0 (K1); eye 20/26 FAIL, R52_0580 owner-sharp Sharp ->
    Soft, Cases 5 and 7 FAIL (K2); far Sharp 0/199 (K4 pass). The hard EW minimum is what keeps in-focus eyes and diag frames Sharp
    (ue far below u2 there): the bound stays as shipped. Bound off (u = u2): 1147/1478, P +7.4, but H 51200 CI below 0. (b) Box
    Edges noise range inflation (synthetic only): the kernel's RG is the 11x11 max-min of the 2x2-binned grey Yb (not the blurred
    Ybs), gated by the fixed 40-level floor AND the NRF map. Real kernel, 0.7 px edge ISO 12800: log2 steepness bias -0.44 at 8 sd,
    -0.10 at 31 sd (max feasible on 8 bit at grey 118; 64 sd infeasible above ISO 3200), i.e. about 1.15 log2 px of u between weak
    and strong edges through b 0.296. Range side dominates (-0.17 to -0.58); gradient selection ~0 at >= 12 sd. Edge-window noise
    excess c = 3.7-4.7 sd (numpy emulation, kernel parity 0.014). Correction m/(RG - c) flattens >= 12 sd to +0.0..+0.12, over-reads
    8 sd edges +0.24..+0.38 (selection bias). ISO 100 edges of 3-24 levels all fall under the 40 floor: unmeasured. Next: real
    ladders at ISO >= 6400 (audit fix 6), a kernel export, then the eye/diag/pair gates.
19. Empty Target noise-only SD with level moments (magpie c1f5e37, GATE_V g27; eagle review 2026-11-11). sigma^2_eff =
    sqrt(a^2 s4 + 2ab m4 + b^2), m4, s4 the w^4-weighted moments of the 8x8 plane-px level: derived exact for independent G1/G2
    noise var = a l + b (band-sum variance carries sum w^4 sigma^4). Synthetic Monte Carlo (300 draws, ISO 12800 line): empirical
    SD / new formula 0.94-1.01 on flat, half dark/bright and blob layouts (old formula 0.92-1.75); native = numpy to 5e-15 incl.
    masks and odd sizes. Owner pairs (human): 869 crops, z_old/z_new median 1.059 (p90 1.32, max 2.07; 11 % of frames z up to
    +11 %, dark-centre windows), 0 Empty Target state changes, 15 frames cross z_f 3 downward (14 at ISO >= 6400), pairs 1142/1478.

20. Sub-limit spread of S = 100 ties (owner 2026-12-19: "can we tighten up the scoring for these? So the frames get a lower
    rating while keeping their levels?"; eagle, notes/eagle/2026-12-19-sublimit-spread.md, pre-registered). Recomputed at main
    287f18b (pairs 1142.0/1478, parity 789/789 crop frames). Only 41/789 pair-crop frames read S 100 (e median -0.074 log2 px);
    owner pairs (human) with both frames at 100: 16/1478 (H 1, C-full 0, C-gap 12, P 3; 7 scenes): stop rule (< 20) fired, no
    verdict. Descriptive: 11 agree / 3 disagree / 2 clamp ties (sign p 0.057, 10 bursts, 12/16 C-gap): suggestive, underpowered.
    |de| median 0.05 log2 px vs combined posterior sd ~0.64 (0/16 exceed it): the level v3 sd is cross-scene calibration
    scatter, mostly shared within a burst, so it is the wrong sigma for a within-burst margin. Two frames with the RAW Edge Width bound at u_floor tie on u exactly and differ
    in e only by BETA dLn (noise jitter): any spread must keep them tied. A monotone S(u) cannot spread sub-limit frames below 100
    while u = u_lim keeps 100 (rank inversion); only compressing the 74-100 range of today's above-limit frames (levels kept) is
    order-consistent. Open: an owner pick session on tied pairs.
21. Edge crispness card (Info panel, display only; owner 2026-12-19 "Fix it in both"; eagle prototype
    notes/eagle/proto/2026-12-19-edge-card.py, in the web-ulim-1 worktree). The old card banded merged-era z of fa_p/fa_tile75: on 789 rated pair crops
    (main, owner-pair bursts) it matched the level on 327/789, 79/193 Sharp/Probably sharp frames. Any single reading in u is
    too noisy for the bands (sd/b: Box Edges ~1.1, RAW Edge Width ~1.36, cutoff ~1.2 log2 px vs a band 0.72); Box Edges alone at
    the level cuts matched 253/328. E1: band pre-cap e = u - u_lim at 0.434/1.152/1.837 log2 px, worded by breakdown binding
    (ew / Box Edges w >= 0.5 / mixed / texture-only): 762/789 match, all 27 others smear-capped.

### 00.7 How eagle works with magpie now (2026-10-26)

- magpie writes all code itself (skill `magpie-change`; the sparrow agent is retired) and runs checkpoints itself (skill `checkpoint`; the jay agent is retired). eagle stays an agent for an independent read.
- eagle is now the **required second reviewer for every model, level or measurement change**. magpie sends the diff range and the numbers. Check: units, the one-shot rule, hidden credits, constants tuned to a named frame, whether the test could see the change (recomputed vs frozen), and in-sample numbers presented as held out. Report findings; do not rewrite the code.

## 0. The green-pair rule (read before any RAW measurement)

The R5 Mark II (and every RGGB Bayer body) has two green samples in each 2x2 cell: G1 at sensor (2i, 2j+1) and G2 at
(2i+1, 2j). They see the same scene one sensor px apart along the diagonal, and their noise is independent. Most Magpie
RAW measurements rest on this:
1. Products and cross-spectra of G1 and G2 (G1 x G2) carry the signal only: the noise term has zero expectation, so the
   reading is noise-unbiased (RAW Detail cross spectrum, RAW Edge Width cross-gradients).
2. Zero bias is not low variance: a per-pixel G1 x G2 product has variance about sigma1^2 sigma2^2, so it must be
   integrated over many samples (many Fourier bins or hundreds of edge px). Few sparse edge pixels at ISO >= 6400
   explode the variance (Spike S1's failure).
3. The two planes sit half a plane px apart in each axis: shift G2 onto G1 positions (Fourier phase shift, or the
   quincunx neighbours) before comparing them. Never average G1 and G2 at the same index: that mixes samples one sensor
   px apart along the diagonal and blurs the reading.
4. The quincunx residual (G1 against the mean of its four diagonal G2 neighbours) measures the noise slope a of
   var = a m + b (Frame Noise); b comes from the Dark Strip.
5. Noise that G1 and G2 share (row/column pattern noise, compression artefacts, demosaic) is NOT independent: G1 x G2
   checks cannot see it; test for it separately (orientation histogram, Dark Strip coherence).
6. Plane positions, black and white levels and the crop offset come from the file (CFA phase, maker notes), never from
   a body table.
Where to read more: `notes/2026-10-07-raw-edge-problem-statement.md` (section 2, Independent Noise; section 4, the S1
cross-gradient failure), `docs/viewer/ALGORITHMS.md` (rows Frame Noise, RAW Detail, RAW Edge Width), section v2 of this
file (G1 x G2 cross spectrum), and `field/rawfeat.py` / `field/rawedge.py` for the code.

## 1. Task and evaluation protocol

*History: superseded by section 00 (2026-10-26). Kept for the record of older numbers.*

- Goal: rate the focus of the subject inside the AF zone of a Canon CR3 frame (sharp vs soft), from the RAW and/or the
  embedded JPEG; the reading feeds the Fusion Score and the focus levels.
- RETIRED 2026-10-17 (user decision: "skip the old 854 image set, drop its ratings entirely. Rely on the sharpness data
  that we got from the pair ratings"): the 854 set is no longer ground truth. No new fit, limit, prior or acceptance rule
  may use its grades (or its frames); merged11 (an 854 fit) stays only as the comparison arm. Ground truth now: the
  user's pair picks (field set P, high-ISO stacks H, new stacks), plus checks on the R52_0012..0024 labels. Numbers
  below that rest on the 854 set are history. 2026-10-20 (owner): the 854 set may be revived as supplementary labels
  while the drives are away (5aw); only 96 of its frames are local, none below ISO 1600. C3 fit design on pairs: section 5ad.
- Main test set until 2026-10-17 ("854 set"): 854 frames graded by the user (**human**), 839 usable; target `a` = sharp
  (515) vs soft (324). Bodies mostly R5 Mark II; ISO up to 12800+.
- Metric: univariate AUC, burst-bootstrap 95 % CI (resample bursts, not frames, because frames in a burst are
  correlated). New readings are reported as the paired AUC difference against v1 on the same rows, with its
  burst-bootstrap CI.
- ISO bands: < 1600 / 1600-5000 / >= 6400. Caution: in the 854 set the < 1600 band has 50 rows, all sharp, so the 854
  test cannot see a low-ISO false-sharp failure (round 3 does, below).
- Fusion test: add the reading to the Fusion Score fit (merged5 protocol, `field/merged.py`) and compare the
  cross-validated AUC with and without it. Reference numbers below; in-sample fits read higher (0.924 seen) and must
  not be compared with cross-validated ones.
- Zone picks (**human**): the user picks, on a zone where readings disagree, which reading is right.
  - Round 2: picks against the JPEG reading on disputed zones.
  - Round 3: phone rater (`rater3`), crop on top, reading cards as pick buttons. Data: `$MAGPIE_DATA/_scratch/rawnoise/rater3/`
    (`picks.csv`, `items.json`), analysis `rater3/analysis/picks3.py`.
  - Agreement rule (the user's): a reading counts as right when it agrees with the picked one ("If JPEG says 0.01 and
    v3n4 says 0.05 - they're essentially equal"). Strict rule: within 0.15 of the picked reading's rank.
  - Selection bias: items are chosen where readings disagree, so about 0.5 accuracy is the expected baseline, and an
    accuracy here is not an AUC.

## 2. Readings

Numbers: AUC on the 854 set (839 rows, target a, **human** labels), burst-bootstrap CI, unless stated.

### JPEG
- Library View JPEG edge measure (`field/libview.py`, sharplib box features): local steepest gradients relative to
  contrast in tiles. Strong because it is local (no area dilution) and contrast-normalised.
- J5 shipped 0.834 (in-sample fit); J5 refit 0.797; ISO >= 6400: J5 0.601, refit 0.540. JPEG-only Fusion 0.869 (the
  "JPEG about 0.87" quoted in notes is this Fusion number, not a univariate one).
- Failure modes: in-camera NR erases low-contrast texture at high ISO; sharpening halos; demosaic. Round 3: best
  reading at ISO < 1600 (0.93 agreement), worst at ISO >= 6400 (0.47).

### v1 (`lum_r2post`, RAW spectral)
- RAW luminance spectrum in the AF zone, ratio of a high band to a reference band, noise-floor corrected with the
  per-frame noise model, Bayesian posterior shrinkage (r2post). Code: `field/rawfeat.py`.
- AUC 0.879 [0.847, 0.908]. ISO 1600-5000: 0.889. ISO >= 6400: 0.877 (univariate, v3n note). "v1 total" (with the Ln
  term) 0.882, ISO >= 6400 0.906 (v3 note): two different quantities, both called v1 in notes.
- Fusion with v1: 0.909 (cross-validated); M_v1 variant 0.903.
- Failure modes: area dilution (a thin sharp structure in a flat zone reads soft); textured soft zones read sharp (energy
  is not width). Round 3 ISO < 1600: the user says soft on 11 of 14, v1 calls 10 of them sharp (agreement 0.07).
- NOISE_A table REMOVED on main (Frame Noise, `field/framenoise.py`: frame, folder pool, folder slope, none; contam
  >= 0.97). History: `field/rawfeat.py` NOISE_A table: a(ISO) fitted from auto-minus-cross green power in 0.175-0.25 cyc/px on the
  854 frames; non-monotone in ISO (e.g. 2500: 18.5, 3200: 14.5, 6400: 14.5, 8000: 22.2). The spikes (v2, v3n) measure a
  per frame instead. NOISE_A / measured a = 0.86-2.81 (not the physical gain). Swapping in v2 a_frame (offline, 839
  rows, human grades, weights not refitted): lum_r2post unchanged in every ISO band (+-0.002); z rises 1.03-1.68x;
  pooled lum_z2_log10 -0.020 [-0.035, -0.006], v1_tot -0.004 [-0.009, -0.001] (needs a Fusion refit). Design:
  `notes/eagle/2026-10-07-noise-model-design.md`.

### v2 (rawdetail-v2: G1xG2 cross spectrum)
- Per-frame noise (quincunx G1 residual, q25 per mean bin, fit through the Dark Strip b), then the G1xG2 cross
  spectrum per band with a z score and a state (detail / lowsnr / nodetail at z = 3).
- AUC 0.856, paired vs v1 -0.023 [-0.052, -0.002]; ISO >= 6400 0.821. In Fusion M_v2 - M_v1 at ISO >= 6400 = -0.121.
- Synthetic white noise: v1 called sharp 5-20 %, v2 0 % (no false sharp). Real stacks: v2 mostly nodetail (303 of 380
  frames nodetail, 21 detail): too conservative.
- Round 2 (J-picked accuracy, **human** picks): v2 0.843 vs v1 0.396.

### v3 / v3n (n1-n4)
- v3: decomposition of v1 terms. n1 0.880 (same as v1), n2 and n3 the same.
- n4: zone subtiles. Old n4 0.839, -0.040 vs v1, ISO >= 6400 0.778. It had a grid bug (subtiles tiled the 288 px
  window, not the zone). Fixed (v3n.zone_starts, on main via the `rater3` merge): AUC 0.842 [0.787, 0.887], vs v1
  -0.037 [-0.070, -0.010], ISO >= 6400 0.776. The fix did not change the 854 verdict.
- Round 2: n1 0.415, n4 0.673 (J-picked accuracy).

### Edge readings (rawedge spike, `notes/2026-10-07-rawedge.md`)
- e0 0.765, e0p 0.796, e1 0.826 (ISO 1600-5000 0.871), e1p 0.786, e2k4/k6/k8 0.638/0.632/0.620, e2q6 0.665, e3 0.607,
  e3q 0.640. Library-side ed_w_med 0.416, flat_share 0.447. In Fusion every edge reading sits at the JPEG-only floor
  (about 0.868): no add-on value measured.
- Round 2: e1 0.881 J-picked accuracy (highest), FB tiles read sharp: v1 30/77, n4 51, e1 77.
- e2 (erf fit on L = (G1+G2)/2) flaws found 2026-10-07 (derived, checked on synthetic data, proto check 7):
  - Averaging G1 and G2 at the same index mixes samples one sensor px apart along the diagonal: noise-free true
    sigma 0.8 sensor px reads 0.95 for axis-aligned normals, 0.80 at 45 deg, 1.08 at 135 deg. The split-plane fit at
    true positions reads 0.79-0.80 at all four.
  - Detection and fit share the same noise (selection bias: edges chosen where noise steepened them).
  - Median pooling over the zone is dominated by bokeh edges (R52_1761: median 6.4, q25 3.5).
  - A MODEL_FLOOR clamp hides fits that run into the grid floor.
- e3 is a gradient/contrast ratio, the same form as the Defocus Map range ratio; 0.607.
- Within-burst pair accuracy, 854 set (all 839 rows, **human**): ISO 1600-5000 (4570 pairs) v1 0.902, fa_p 0.907,
  e1_t75 0.893, fa_tile75 0.876, e0_t75 0.827; ISO >= 6400 (890 pairs) v1 0.893, fa_p 0.737, fa_tile75 0.700, e0_t75
  0.676, e1_t75 0.667, e1_p 0.644. e1's high-ISO loss is inside bursts (noise), not only a cross-scene offset.

### Edge Spread (split-green erf fit, eagle's proposal; `analysis-scripts/rawnoise/es/`)
- 854 (839 rows, **human**): es 0.488 [0.425, 0.559], -0.391 vs v1; es_rgb 0.538; coverage 0.69 / 0.85; Fusion
  add-on -0.002 vs JPEG-only. Round-3 agreement 0.55 (ISO < 1600 0.50, >= 6400 0.47); round-2 J-picked 0.497, FB
  38/77 sharp. s0 (10th pct sigma, N <= 5.6) 1.73 sensor px (es), 1.12 (es_rgb). 1.4-3 s per zone numpy.
- Typical-edge poolings on 208 rows / 13 bursts (`notes/2026-10-07-edge-spread-typical.md`): best 0.667 (v1 0.918);
  within-burst 0.52-0.67 (v1 0.894).
- Causes (eagle 2026-10-07, contour dump, 38,977 contours): only 5.7 % valid; chi2r > 1.6 in 95 % of contours with
  t >= 60 (median 6.39): the chi2 gate removed the most informative edges (the prototype assumed a perfect erf; e2's
  MODEL_FLOOR had handled this). The zone minimum ("sharpest credible") picks sharp clutter or noise-favoured fits among
  100+ contours (soft R52_8123, R52_8126 read sharp from foreground grass).

### Fusion Score (`field/merged.py`, `docs/viewer/FOCUS-MODEL.md`)
- merged5: v1 + JPEG + priors. Cross-validated 0.909; JPEG-only 0.869.

### Other algorithms (map: `docs/viewer/ALGORITHMS.md`)
- Noise Gate (`field/rawgate.py`): fa_sn >= 2.3 or the Noise Anchor threshold; GATE_V g5.
- Noise Anchor: threshold 2.3 x clamp(ratio, 0.4, 1.0); reference ln fa_sn = 0.7733 + 0.3821 ln(ISO/1600).
- Bayer Denoiser (`field/denoise.py`): cross-channel Wiener.
- Defocus Map (sharplib): range ratio per 4 px cell. Subject vs background proxy AUC 0.76 (**agent**/YOLO proxy labels,
  not human). The RAW defocus map was negative (0.65).
- Lens Floor (`field/lensfloor.py`): median Defocus Map sigma in the AF box of up to 24 frames rated sharp by the
  analysis, with an Airy floor 0.42 * 0.55 um * N (1 + m) / pitch; CAL_V lf2.
- FIELD-SHARPNESS-GT raters are Claude agents (**agent** labels). Motion-blur labels in the motion-blur note are
  agent proxies.
- Since 2026-10-11 there are **human** Motion tags (viewer key 5): 97 of 1780 labelled frames (64 graded: 27 soft, 34
  slight, 3 sharp), 25 in the 854 table; shutter quantiles of tagged frames as printed by the spike 0.0004 / 0.00062 /
  0.00312 / 0.004 / 0.6 s (1/500 s or slower: 50 of 97 by exposure bins).

## 3. Round-3 zone picks (**human**, the user's own picks on disputed zones)

- n = 119. Picked reading: n4 52, jpeg 48, n1 9, v2 7, v1 3. The user's side is sharp on 68 of 119.
- Agreement rule, burst-bootstrap CI: jpeg 0.57 [0.48, 0.66]; v1 0.50 [0.41, 0.60]; v2 0.44 [0.34, 0.53]; n1 0.50
  (identical to v1); n4 as shown 0.60 [0.50, 0.69]; n4 fixed 0.55.
- Per ISO band (agreement):
  - < 1600 (n 14): jpeg 0.93; v1, v2, n1 0.07; n4 0.14. User says soft on 11 of 14; v1 calls 10 sharp. **The RAW
    spectral readings call low-ISO soft zones sharp.** Small n.
  - 1600-5000 (n 52): jpeg 0.58, v1 0.50, n4 0.60.
  - >= 6400 (n 53): jpeg 0.47, v1 0.62, n4 0.72 (fixed 0.66).
- Strict rule: jpeg 0.50, v1 0.39, v2 0.33, n4 0.51 (fixed 0.45).
- Picks made after the n4 fix (65 rows): jpeg 0.45, v1/v2/n1 0.57, n4 0.63. Earlier picks lean toward the n4 card the
  user saw (presentation bias).
- Paired: v1 vs fixed n4, only-v1-right 8 vs only-n4-right 14; v1 vs jpeg 48 vs 56.
- Reading: JPEG wins at low ISO, RAW wins at high ISO; the crossover is in 1600-5000. Any new RAW reading must fix the
  low-ISO false-sharp (texture energy) without losing the high-ISO advantage.

## 4. Noise model per body

- Model: var(DN) = a * m + b, m = signal above black (DN). b from the Dark Strip (masked optical-black columns), a per
  frame (quincunx residual fit, v2 spike).
- R5 Mark II: a / (ISO/1000) = 2.5-2.7 for ISO >= 500 (median 2.633, sd 0.190 over 159 frames); ISO 100-320 give 2.8-3.6
  (n 1-2 per key). Per-frame vs pooled a: relative sd 0.042; using pooled a changes no state (0 of 172). b grows from
  19 (ISO 100) to 7930 DN^2 (ISO 12800).
- R1: a / (ISO/1000) 1.36-1.81 (median 1.44, r1 probe) vs 1.29-1.62 (v2 spike): the two notes disagree on the range.
  R1/R5II gain ratio 0.55 vs pixel-area ratio (6.00/4.39)^-2 = 0.535 (derived; consistent).
- R5: 2.76-3.33 (r1 probe) vs 2.61-3.69 (v2 spike). Any gain prior or sanity range must be per body.
- Pattern: R5 Mark II Dark Strip shows a GxRB coherence floor 0.50-0.85 (not at the null); R1 G1xG2 and GxRB at the null.
  G1/G2 gain difference -0.26 to +0.39 % (R1 and controls), mostly an additive black offset that does not carry over from
  the strip to the image.
- EFC vs electronic (R5 Mark II ISO 12800, n 6 vs 8): a equal, b +10 %. Mechanical shutter untested locally.
  CONTRADICTED by 5y session 2 (cap-on, C-RAW): electronic b x 1.66-1.68 over EFC and mechanical; EFC = mechanical.
  Explained (5y session 4): the old EFC frames were Dual Pixel RAW On (DPRAW EFC b x 1.11 electronic); non-DPRAW EFC
  is x 0.59 of electronic, in Single and Continuous drive alike.
- Prototype assumption (not measured): b = (2.5 a)^2 + 19 for synthetic data.
- eagle noise proto (2026-10-07, `notes/eagle/noise_model_proto.py`, one 1024-row centre band, both quincunx directions,
  simulated q25 constant): R5 Mark II a/kISO 2.46-2.84 (median 2.60, 16 frames ISO 400-12800), ratio to v2 a_frame
  0.89-1.00 (median 0.982, 13 frames); R1 1.25-1.54 (median 1.335, 8 frames ISO 12800-102400); R5 2.76-3.42 (median
  2.79, 9 frames ISO 800-51200). se 0.3-3 % at ISO >= 800 (5 % on one textured R1 frame).
- One a for all planes is FALSE on newer bodies: shot-slope gain g_B = a_B/a_G (axial-residual ratio) 1.18-1.22 R5
  Mark II, 1.32-1.37 R1, 0.98-0.99 R5; g_R 0.97-1.07. Strip b_B/b_G 1.25-1.30 (R5 II, R1), about 1.08 (R5). g_B >
  sqrt(b_B/b_G): either an analog per-colour gain with part of read noise after it, or g_B overestimated (true g =
  sqrt(b ratio) about 1.14 both bodies). Open.
- Blue excess is a fixed body property (`notes/2026-10-07-blue-channel-noise.md`): park1 R5 Mark II 61 frames ISO
  160-10000, strip b_B/b_G 1.25-1.38 (band medians 1.31/1.32/1.29, sd <= 0.023), flat in ISO across the ~800 dual-gain
  switch, corr with as-shot B multiplier (1.48-2.09) -0.48..-0.07; as-shot WB pre-gain predicted 2.0x change. R1 8
  frames: 1.30-1.36, corr -0.54. Daylight WB B/G (maker-note constant): R5 1.872, R5 II 1.549, R1 1.575 (ratio 1.21,
  1.19); R/G ratio 1.02. R1 g_B correlates +0.60 with as-shot B multiplier (less blue signal, higher g_B): estimator
  bias suspected. Stacked vs newer generation not separable (needs R6 III/R8/RP/EOS R files).
- CORRECTION: "no empty codes, so analog" is void. Image code histograms on R5, R5 II and R1 show periodic combs in
  all planes (period 2.6-12 codes, min count 1-20 % of median, no empty codes): non-integer digital scaling at
  sub-code precision exists on every body. Strip lag-1 autocorrelation equal across planes (no blue-specific NR);
  R5 II ISO 1000 horizontal -0.11, R5 ISO 12800-51200 horizontal +0.08..+0.12, all planes.
- Effect on v1 (G x (R+B), b already per plane): blue shot term low by (g_B-1) a m_B; z about 5 % (R5 II), 8 % (R1)
  high. Small next to the ISO-table a error. G-only readings unaffected.
- R5 Mark II b_G: ISO 400 99, 500 141, 800 96, 1000 152, 1600 153, 3200 554, 6400 1970, 12800 7807 DN^2. The drop at
  800 suggests a dual-gain switch near ISO 800 (inferred).
- R5 ISO 12800: one of 3 sample frames has 2x b, 1.2x a, 14x row banding (b_row 123 vs 5-9 DN^2): mode or NR, open.
  R5 row banding b_row up to 1844 DN^2 at ISO 51200.
- Quincunx a fit on synthetic Poisson-Gaussian (derived and checked numerically): within 1 % (blur 1 px, ISO 1600),
  -3.5 to -4 % at a 34-135 (non-Gaussian low-electron counts pull q25 low), +32 % at ISO 100 with 30 % relative
  texture (texture var ~ m^2 competes with a m); a quadratic term cannot separate texture from PRNU. The q10/q25
  contamination ratio (0.92-0.99) does not flag the bias. Low ISO needs the folder body slope.

## 4a. Remaining R5 Mark II constants (eagle 2026-10-07, `notes/eagle/2026-10-07-r5m2-constants.md`)

- Noise Anchor in RAW noise: srel = sqrt(a m_ref + b) / m_ref, m_ref = (white - black)/8 (R5 II white 16383, black
  2048; same on R1, R5 samples). Reference curve ln fa_ref = 0.7738 + 0.7390 ln(srel / 0.04960) reproduces the ISO
  curve within 0.013 (ISO 1600-12800). 854 frames ISO >= 1600 (n 800): median fa_sn ratio 1.195 (ISO) / 1.187 (srel),
  residual corr 0.9986, t 2.30 in all 2,000 24-frame draws both ways (clamped). ln fa_sn residual sd: ln ISO 0.229,
  ln srel_ref 0.227, box srel (at m_w) 0.260. 854 fa_sn vs ISO slope 0.297 (shoot curve 0.382). R5 II srel slope vs
  ln ISO 0.52. A samples-folder calibration of the park1 setting already reads ratio 0.834 (t 1.92).
- Grain cap (sharplib PRIOR_E, R5 II ladders): binds on 66 of 850 study frames (any op; HP 29; 53 at ISO 1600).
  Field-box E_HP / prior 0.8-1.75 by ISO. NR Standard samples (R1, R5, R5 II) 0.07-0.82x prior: never capped.
  Folder 24-frame log-log fit, K 2.5: 55 capped, 51 shared with the table. fa_sn is not capped.
- focus_abs p_sharp (839 frames, **human**): shipped coefficients in-sample AUC 0.8425 (ISO term), 0.8439 with
  B_ISO log2(ISO/1600) mapped to 0.6538 log2(fa_sn/2.6589), B0 -6.1422; without the term 0.8228. LOBO refits: none
  0.8005, ISO 0.8147, fa_sn 0.8241 (paired +0.009 [-0.017, +0.038]). Live use only in the subject veto (p_leg).
- g_B in v1: z high 4.9 % (R5 II) / 7.7 % (R1) (derived); between-body difference 3 %. Defer to the next Fusion refit.
- Cross-body JPEG noise at equal srel (13 NR Standard sample frames, no labels): ratio to the park1 curve R1 0.62,
  R5 0.61, R5 II 0.48 (ISO rule 0.48 / 0.60 / 0.49); scene scatter 0.3-0.8x, uninformative.

## 5. Refuted or failed ideas

- Global zone spectra as a width measure: energy is not width (area dilution, texture energy). v1 remains best on the
  854 AUC but fails low-ISO textured soft zones (round 3).
- G1xG2 cross spectrum as the main reading (v2): removes false sharp on noise but goes nodetail on most real frames;
  -0.023 vs v1.
- Zone subtiles (n4): -0.037 vs v1 on 854 after the grid fix; wins round-3 picks at ISO >= 6400.
- Gradient/contrast ratio estimators (e3, Defocus Map range ratio, the Gemini CCST acutance): 0.607-0.640; the ratio
  saturates for sharp edges (proto check 8: true 0.2-0.5 half px all read 0.8-1.2).
- L-averaged erf fits with median pooling (e2): 0.62-0.67 (causes above).
- RAW Defocus Map: 0.65.
- Edge readings as Fusion add-ons: none above the JPEG-only floor so far.
- Split-green erf fit with sharpest-credible pooling (Edge Spread): 0.488 (causes in section 2). The synthetic success
  (5a) did not transfer: real edges are not erf steps at high SNR.
- Per-edge parametric width for RANKING, any model or pooling (eagle probes 2026-10-07, review
  `notes/eagle/2026-10-07-gemini-raw-edge-review.md`; 84 frames, 5 mixed bursts ISO 1600-12800, 371 within-burst pairs,
  **human** grades): flat erf (band +-12 sensor px) 0.63-0.71, + background slope (the second Gemini report's VARPRO)
  0.62-0.77, slope on a +-5 px core 0.53-0.71, shorter 6 half-px pieces 0.61-0.78; v1 0.922, fa_p 0.935, e1_t75 0.900.
  Reduced chi2 at t >= 60: 8.3 (flat), 10.8 (slope); +-5 px core 3.4-4.3. The slope term and a wide erf are collinear
  (pieces with t >= 6: 91 % to 72 %; core 27 %).
- Modal (KDE / histogram) pooling of contour widths (second Gemini report): 0.47-0.61 on the 208-row dump, below best10
  0.667 (v1 0.918).
- LSD-style orientation-count a-contrario detection: at gradient SNR 1.5 per px over 12 px it reaches NFA < 1 in 3 % of
  trials vs 78 % for a matched sum along the normal (synthetic, checked). Use matched filters with a simulated-null
  threshold instead.

## 5a. Edge-width limits (synthetic, eagle prototype 2026-10-07, derived and checked numerically)

- A split-green parametric edge fit (detect on one green plane, fit on the other at true sensor positions) recovers
  s 0.7-4.0 sensor px within about 5 % for C = 800 DN edges from ISO 100 to 12800, with sd near the Cramer-Rao bound;
  pure noise gives nodetail at every ISO. Prototype: `notes/eagle/proto/2026-10-07-split-green-edge.py`.
- Information limit: sd(log2 s) scales as sigma_n / C and 1 / sqrt(edge length). At ISO 6400 a C = 200 edge on 1000 DN
  (1.5 sigma_n) is detected (t 13-28) but its width has sd 0.7-1.5: no reading. A width to +-20 % at s 0.7 needs C about
  2 sigma_n over a 256 px edge, about 3 sigma_n over 100 px. Lowering detection thresholds does not help.
- Fitting R and B with shared position and width (own levels) cuts sd by about 30 % and extends C = 800 edges to ISO 25600.
- Pooling by the sharpest credible contour (smallest log2 s + 1 sd) reads a mixed zone (sharp 0.8 + bokeh 4) as 0.67-0.98
  up to ISO 12800, where the median reads 3.4-4.1; it fails at 25600.

## 5b. RAW edge detection and edge-local readings (eagle probes 2026-10-07, real frames, R5 Mark II)

- Detection is not the bottleneck up to ISO 12800 on bird zones: es.detect_pieces contours detected on G1 are confirmed
  (t >= 6) on G2 in 93 % (ISO 1600-5000) and 87 % (ISO >= 6400) of cases; about 140 contours per zone.
- Empirical a-contrario threshold (homogeneous Gaussian null with the frame's a, b; 84 zones): false pieces per zone at
  piece mean z >= 4 / 4.5 / 5: 1.1-1.6 / 0.07-0.08 / 0.00-0.02. Real pieces at z >= 5: median 255 (q10 100) at ISO
  1600-2500, 57 (q10 18) at ISO 8000-12800. A null whose variance follows the brightness map while the detector assumes
  flat gives 34-36 false pieces per zone at z >= 4: z depends on the local variance estimate (detector uses the 2 px
  smoothed mean of the same plane; biased across strong brightness steps, untested).
- Edge-gated G1 x G2s band ratio (v1 bands, gating after band filtering): within-burst 0.841 vs whole-zone 0.836 on the
  same 84 frames (v2 0.887, v1 0.922); masks cover 57 % of these edge-rich zones. Its dilution test (FB tiles) is open.
- Split-green steepness (fine / coarse cross gradient grad G1 . grad G2s, G2 Fourier-shifted to the G1 positions;
  synthetic, checked, `notes/eagle/proto/2026-10-07-split-green-steepness.py`): monotone and noise-unbiased, sigma 0.7 /
  1.0 / 1.5 / 2.5 sensor px read 0.93-0.96 / 1.14-1.16 / 1.57-1.61 / 2.46-2.56 at ISO 100-12800 (C 800). The naive |grad L|^2
  form reads C = 200 edges at ISO 12800 and pure noise as sigma 0 (maximally sharp): the e1 failure mechanism.
- Lens-correction flags exist in Canon maker notes (DistortionCorrectionSetting, ChromaticAberrationSetting,
  DigitalLensOptimizerSetting, PeripheralIlluminationCorr). 24 sampled park1 R5 Mark II files: distortion, CA, DLO Off;
  peripheral illumination On. CORRECTION (5y): "On" is the 0x4018 `PeripheralIlluminationCorr` field, which
  is not the menu value. The menu value `PeripheralLightingSetting` is Off (the user: off on every shoot). JPEG 8192 x 5464, sensor width 8480 with masked area.

## 5c. Edge Gated Cross and the RAW edge mask (2026-10-10)

- EGC-FB spike (`notes/2026-10-10-egc-fb-spike.md`, **human** picks and grades): FB sharp of 77, Fusion v1 form: Ru
  (ungated, a_frame) 18, gated floor 0 / 0.02 / 0.05: 24 / 24 / 22 (paired vs Ru at 0.02 +0.078 [+0.025, +0.143]); n4
  51; J 76. Detail-only reference: 1 for every RAW variant. Mask fills the zone on 0 of 77 FB tiles (median share 0.27):
  the failure on FB is the B2/REF statistic on the mask, not the gating (fb_03, ISO 250: a clean twig mask, reading MID).
  Fusion form ISO >= 6400 (n 184) vs v1: PG0 -0.068 [-0.120, -0.025], PG0.02 -0.017 [-0.044, -0.005], PG0.05 -0.005.
- CORRECTION to the round-6 note: on high-ISO noedge frames the mask does NOT fill the zone; it is EMPTY. `raw_mask_px`
  is the library's `eval_px` (`rawcross_impl.inl` 201-278), which counts the whole zone on fallback. Floor-0 run: 366
  of 394 gate-on noedge frames fall back (floor 0 falls back only below 16 support px); `detect_edge_mask` re-run on
  16 of them: 0 mask px on 16 of 16 (eagle probe).
- Cause: `detect_edge_mask` puts the black level into the shot variance (var = a/2 D + ..., D in raw DN with black
  2048). At ISO 12800 with m 300-1100 DN the variance is 3-8x high, z 1.7-2.8x low (real noedge frames: z p99 1.4-2.4
  vs 3.3-4.1 with black removed; synthetic C 400 step: max z 3.0 vs 6.8). The mask is under-sensitive at every ISO.
- Random noedge frames are mostly defocused background (eagle visual check of 6 crops, agent judgement): JPEG noedge was
  right there.
- RAW Edge Width (eagle design `notes/eagle/2026-10-10-raw-edge-input-design.md`, proto
  `notes/eagle/proto/2026-10-10-raw-edge-input.py`): cross-gradient G1 x G2 energy at 3 scales over a confirmed edge
  band; E(sigma) = A (s^2 + sigma^2)^-p (p 1/2 step, 3/2 line, 2 texture; derived, checked noise-free: steps exact,
  lines and texture within 0.25 sensor px at 0.75-3.0). Without the p guard a blurred thin line reads as the sharpest
  step (s 2.0 read 0.5). Pure three-scale q = L1/L2 inversion is noisier near the sharp end (sd 0.27 vs 0.11).
- Mask with per-plane z on G1 and G2 (m from the other plane), direction confirmation and the opposed-direction count
  as an empirical null (FDR): 0 core px on pure noise ISO 100-25600 (32 of 32 synthetic zones).
- Precision limit (synthetic, one straight step across 96 half px, s 0.75 vs 1.2 sensor px): ISO 12800 C/sigma_n 2.3 /
  4.3 / 7.7: d' 0.7 / 2.8 / 5.1; ISO 6400 C/sigma_n 3.3 / 6.2: d' 1.4 / 3.9. Rule of thumb sd(log2 s) about 1.2 /
  (C/sigma_n) x sqrt(96/length) (fitted, not derived). Detected-mask vs oracle-mask L1 equal within 1 se (no selection
  bias seen).
- Real probes (prototype, constants untuned, **human** labels, indicative): 179 random 854 AF boxes (35 bursts), AUC:
  ISO >= 6400 (89) RAW Edge Width 0.869, v1 0.881, fa_tile75 0.500; ISO 1600-5000 (90) 0.773, 0.853, 0.850. Within-burst
  pair accuracy ISO >= 6400 0.921 vs v1 0.926, fa_tile75 0.601. Corr with v1 0.63. Round-2 tiles (120 random, label =
  picked reading's verdict, 10 soft): AUC 0.995 (Ru 0.358); FB median s 1.31 sensor px, user-soft tiles 7.7.
  State texture (core share > 0.5) on 121 of 179 AF boxes.

## 5d. Noedge frames and AF zone expansion (2026-10-11; design `notes/eagle/2026-10-11-af-zone-expansion-design.md`)

- Spot 9 (**human**, 24 JPEG-noedge Eye-AF face frames, ISO 3200-25600): 19/24 sharp or mid; box rescue p AUC 0.615
  [0.333, 0.879]; rescue-soft items 0 of 6 graded soft. Box core = few lash/lid px, se ~0.56.
- Round 7 noedge (**human**, mostly birds): rescue stratum 35: soft 28 / mid 3 / sharp 1 / skip 3; noedge_none 15/15
  soft; rescue-sharp level 0/4 graded sharp (killed).
- R52_1504 (**agent**, sparrow): not a bug; AF box on forehead/brow, 0 edge tiles; library contrast tiles from a glasses
  rim; maker-note AFTrackingArea lies on the eye outside the box. AFTrackingArea coordinate mapping not yet in code.
- Depth reach (derived, checked numerically 277 vs 275 px exact): edges within r_depth = 4 N fd sigma_tol / (slope f)
  sensor px of the aimed point differ in defocus sigma by <= sigma_tol on a continuous surface of |dz/dx| <= slope;
  pitch cancels. RF50 f/1.4 at 1.65 m: 277 px (~1 Eye-AF box), 12.9 mm depth; 500 mm f/7.1 at 20 m: 1704 px.
  Occlusions (twig, rim, strand) break it: needs the subject mask and a per-component consistency check.
- Glasses rim at f/1.4, 1.65 m, vertex 12 mm: delta sigma ~0.46 px (derived).
- Synthetic rule comparison (proto `2026-10-11-zone-expansion.py`, 8 seeds, ISO 6400/12800): sharpest window in reach
  (Anchor Zone / Subject Tiles logic) reads 0.40-0.43 (false sharp) on backfocus and twig-only scenes; nearest window
  without a subject gate reads 1.2-1.5 on backfocus (truth 2.5); nearest window on subject had 1/8 false sharp (0.44)
  at ISO 12800 by window hopping; grown zone on subject: focus 0.99, backfocus 2.73 at ISO 6400 (3/8 coverage each),
  abstains on twig-only. Coverage, not bias, is the cost at C/sigma_n ~2.
- Coarse-scale (SC 3 half px) step gradient peak vs blur: 0.93 at s 2.5, 0.78 at s 5 (rel. s 0.8); fine scale 0.59:
  select or stop on coarse evidence, never on fine.

## 5e. Motion blur (2026-10-11; design `notes/eagle/2026-10-11-motion-reading-design.md`)

- Blur Meter (JPEG, `field/blurmeter.py`) vs **human** Motion tags (sparrow, `notes/2026-10-11-motion-into-fusion.md`,
  1746 frames with 3+ tiles, 93 tagged): AUC 0.690 [0.561, 0.779] vs all, 0.739 [0.611, 0.822] vs graded sharp; 50 of
  93 tagged read < 15 px; median px: tagged 14.2, graded soft/very soft non-motion 14.4 (no defocus separation).
- Penalty p' = p exp(-max(0, px - m1)/m0) (option B), LOBO on 1718 frames / 212 bursts: pooled AUC 0.893 to 0.897,
  diff +0.004 [-0.004, +0.012]; 95 frames moved down, 60 of them graded sharp, 8 tagged (precision 0.37). Within-burst
  pair accuracy 0.917 to 0.914 (5501 pairs).
- Burst 705 (2026-10-10 card, R52_2152-2158, ISO 4000-12800, 1/300 s, 50 mm): noise gate off (fa_sn 1.1-1.7), J5
  scores it; a smeared texture gives steeper JPEG tiles (fa_tile75 2156 0.307 vs 2154 0.275). Orientation-max JPEG
  measures read the edges parallel to the smear, which motion leaves untouched. RAW pooled width (eagle prototype,
  steps only): 2154 1.11, 2156 1.93 sensor px, 2156 wider in all 8 orientation bins; anisotropic part about 6 px.
  Hair windows (2153, 2158) read at the table floor without the p guard.
- Smear Ellipse model (derived): s^2(phi) = s^2 + (L^2/12) cos^2(phi - u); L = sqrt(24 R). Box-blurred step energy vs
  equal-variance Gaussian 0.958-1.000 (checked). Synthetic (6 seeds per cell, C/sigma_n 4.5 / 2.1 / 1.4 at ISO 1600 /
  6400 / 12800, 6-12k core px): z_R >= 3 at L 8 / 16 sharp: 0.67 / 1.00 (ISO 1600), 0.33 / 0.67 (6400), 0 / 0 (12800);
  false z_R >= 3 at L 0: 6 of 48 (jackknife se too small for z* 3); pure defocus s 3-5 reads L 9-17 but z_R >= 3 in
  1 of 6; pooled width at L 16 is 2.95 vs worst axis 5.37 (pooled widths see about half of a smear in log2 s).
- The Blur Meter cap V_MAX 30 000 px/s is focal-length blind: 0.26 rad/s at 500 mm, 2.6 rad/s at 50 mm (derived);
  L = omega t f / pitch.

## 5f. Own RAW luminance for the library box (eagle 2026-10-11; `notes/eagle/2026-10-11-demosaic-sharpen-review.md`)

Within-burst binary pair accuracy (**human**, 835 rows, 47 bursts, bootstrap over bursts), library box on our grey vs the JPEG grey (J):
- Demosaic does not matter: full decode bilinear / MHC / Hamilton-Adams fa_p 0.796 / 0.792 / 0.790. Pruned decode + MHC
  (merged10 input) 0.743; J 0.831. The pruned decode, not the demosaic, causes the merged10 within-burst loss.
- Sharpening without denoise hurts: library noise sigma x2, up to 203 of 835 frames lose the edge tile (MHC + RL).
- Bayer Wiener (sharplib) + RL (Gaussian 0.7 px, 10 it): tile75 0.874 vs J 0.848 (+0.026 [+0.001, +0.050]); fa_p 0.805
  vs J 0.831 (-0.026 [-0.069, +0.042]); fa_p loses at ISO >= 6400 (burst 106; library p was fitted on JPEG greys,
  WN noise sigma 1.1 vs J 3.3). Spike protocol in the review note.

## 5g. RAW signal preprocessing per reading (eagle 2026-10-12; `notes/2026-10-12-raw-signal-for-algos.md`)

- crxfast PRUNE_HF = the L0 high bands (HL, LH, HH) of the CRX LeGall 5/3 transform of each Bayer plane set to zero:
  a float 5/3 with zeroed L0 reproduces the pruned decode to 0.35 DN rms (ISO 12800, 512 x 512, checked). 5/3 phase =
  window origin / 2 parity (origin multiple of 4 sensor px gives phase 0).
- PRUNE_HF on R and B only breaks RAW Detail (eagle 2026-10-26, noise-route review): `lum_features` is the (G1+G2) x (R+B)
  cross spectrum, its B2 band (0.15-0.25 cy/sensor px) is the L0 band of the R/B planes (0.125-0.25 cy/sensor px), and the
  pruned Dark Strip lowers obv R/B. Measured on 2 bif JPEG-route frames (R5 Mark II, sn_ref 1.03): lum_z2_log10 2.40 -> 1.46 and
  2.25 -> 1.47, lum_r2post -1.03 -> -1.96 and -1.16 -> -1.92; x_E moved 1.5e-6. merged._box_z reads lum_z2_log10 (x_E fill, ramp)
  and Pair Rating reads it (parity_inputs): any reading of R/B needs them full.
- L0 local Wiener shrink (d' = d max(0, 1 - k v_d / E_loc), v_d = (a m + b) g, g 1.078 HL/LH, 2.25 HH, m = LL - black,
  E_loc 3 x 3 mean of d^2, k 1) instead of pruning, RAW Box input (**human**, 835 rows): box-alone within-burst binary
  pair accuracy fa_p 0.827 vs pruned 0.742 (+0.085 [+0.036, +0.118]), tile75 0.861 vs 0.749 (+0.112 [+0.092, +0.141]);
  no-tile 2 (full decode 65). Fusion merged10 form LOBO: binary 0.927 vs 0.918 (+0.009 [+0.000, +0.016]), pooled +0.005
  [-0.003, +0.014], ISO 1600-5000 binary +0.011 [+0.002, +0.022], ISO >= 6400 -0.003. k 0.5 and k 2 worse overall.
- Runtime shrink (crxfast_shrink_hf, branch shrink-box) refit = merged11 (2026-10-12, **human**; note section 10):
  runtime rb_* reproduce the numpy prototype within 0.001 on every metric. 854 LOBO vs same refit on runtime pruned:
  binary 0.927 vs 0.919 (+0.008 [-0.000, +0.016]), pooled 0.919 vs 0.914 (+0.004 [-0.005, +0.014]), ordinal +0.007
  [+0.001, +0.016], top-1 -1 burst (ISO 12800); ISO >= 6400 pooled -0.006 [-0.023, +0.005]. Near-miss (user grades, 13
  bursts, 200 frames, constants fixed): binary 0.846 vs 0.815 (+0.031 [+0.013, +0.050]), no burst loses; old constants on
  the shrunk grey pooled -0.052 (refit required). New constants: s0 2.100, hi 2.089, Noise Ceiling 8.94 (was 6.77);
  weights shift to the box (fa_tile75 1.33), x_E 0.39 -> 0.07, z2 0.41 -> 0.14. Level BA with kept cuts -0.024 [-0.058,
  +0.011]. Whole shoots park1 + park30sep (8804 frames): 12.1 % change level, more down than up; 134 newly noedge /
  overnoise (120 at ISO >= 5000): shrunk grey sigma about 1.3 x pruned makes the library's noise-relative tile test drop the
  last 1-2 edge tiles (rb_tiles 0, rb_tiles_c unchanged). Refit procedure check: refit on merged10 rb_feat.csv reproduces
  shipped merged10 MAIN exactly.
- Refuted or neutral on the 854 set (Fusion binary / pooled vs shipped): lateral CA alignment of R, B to G for RAW Detail
  -0.006 / -0.004 (univariate -0.008 [-0.018, -0.002]; synthetic recovery exact); G1 x G2-only cross spectrum -0.018 /
  -0.017; all six pairs -0.007 / -0.004; Dark Strip row destriping +0.001; four-plane RAW Edge Width (G1 + R) x (G2 + B)
  +0.002 / -0.000 (synthetic sd of log2 s -20 to -27 %, real jackknife se unchanged 0.176: scene-dominated); censoring-aware
  edge-width se +0.000.
- R5 Mark II Dark Strip pattern (testsets, no labels): row-pair correlation inside sensor-row pairs (2k, 2k+1) 0.41-0.56,
  across pairs 0.05-0.12 (all ISO); column pattern shared by adjacent columns: pure-noise 256 px strip chunks read G1 x G2
  zREF +22 / +7 / +1.2 (ISO < 1600 / 1600-5000 / >= 9000), removed by per-plane column means; G x RB keeps zB2 about +2
  after rows and columns. On scene windows the correction changes r2post by <= 0.01: not a practical bias.
- Low-ISO false sharp (round 3, **human**, 14 tiles ISO < 1600): user-soft r2post -0.10 to -0.75, user-sharp -1.45 to
  -1.65; unchanged by pattern correction. Cause is the band ratio on low-contrast tiles, not the input.
- C-RAW: park1 (the 854 set) and park30sep are C-RAW. L0 coefficient comb (G1 plane, 5 frames): HL step 40, HH 80 DN at ISO
  2000-12800; 36 / 72 at ISO 400 (HL noise sd 48): at low ISO an in-camera hard threshold at about one noise sd (inferred).
- Near-miss bursts park30sep 23, 34, 45 (user-named; **agent** labels, eagle visual): every RAW reading separates sharp from
  soft (81 pairs, 1.000) except the full-decode box (0.790); ordinal (131 pairs) GG 0.885, GRB 0.863, x_E 0.840, pruned box
  0.771, shrink box 0.718, JPEG fa_p 0.817. Superseded by the human grades below; the agent labels found the clear misses
  and none of the user's slight frames (b34: agent slight 0966, 0967 are user sharp; user slight 0957, 0958, 0963, 0974,
  0975 were agent sharp).
- Near-miss set, **human** grades (rate-viewer session 2026-10-12; note section 9). Bursts 03, 11 excluded, motion /
  nosubject frames dropped, burst 01 (partial, its slight frame is motion) out of the main pairs. Main set 13 bursts, 200
  frames (sharp 137, slight 59, soft 4), 747 binary pairs, half of them in bursts 15, 06, 07; ISO >= 10000 7 bursts, 527
  pairs; ISO < 1600 9 pairs (unusable). Within-burst binary pair accuracy, AF box, all ISO: verdict (es_rel >= 0.75 rule)
  0.531, level 0.714, es_rel 0.707, JPEG fa_p 0.815, pruned box 0.742, shrink box 0.780 (vs pruned +0.039 [+0.004,
  +0.078]), RAW Detail 0.830, L0 excess 0.805, L0/L1 c_auto_tot 0.822. ISO >= 10000: shrink vs pruned +0.038 [-0.003,
  +0.093] (0.786 vs 0.748), RAW Detail 0.835, JPEG fa_p 0.816, verdict 0.521. Shrink beats pruned on the AF box, the eye
  zone (+0.065 [+0.034, +0.111] on eye-zone frames, AF box) and the head box (+0.056).
- Region: the user graded head/eye where the subject breakdown was on (bursts 07-15 of the session). Even there the AF-box
  readings agree better than the same readings on the runtime eye zone (about 340 px; RAW Detail 0.874 vs 0.796, shrink box
  0.785 vs 0.677; ISO >= 10000 RAW Detail 0.952 vs 0.766) or the head box. Cause (inferred): the eye zone has few edge tiles
  at ISO 10000-12800 and RAW Detail often sits at its floor; a long-lens focus miss moves the whole subject plane. Exception:
  park1 b57 (ISO 2000), eye zone RAW Detail 0.90 vs AF box 0.59.
- park30sep b34 (ISO 12800, 16 sharp / 6 slight / 3 soft, human): the runtime verdict is sharp on all 25 because the soft
  frames have es_rel 0.785-0.821 (> 0.75; the burst spans 0.78-1.01). The level separates sharp > soft 1.000 and sharp >
  slight 0.833; RAW Detail 1.000 / 0.875; JPEG fa_p 1.000 / 0.812; shrink tile75 1.000 / 0.865; pruned box 1.000 / 0.573.
  The eye-zone readings are weaker (subject p 1.000 / 0.625). Slight 0974, 0975 read sharp on the AF box and at the RAW
  Detail floor on the eye zone (a hint; sharp 0956 also sits at the floor). The miss is the verdict cut, not the readings.

## 5h. RAW view display pass: chroma NR and cored USM (eagle 2026-10-12; `notes/2026-10-12-raw-view-denoise-sharpen.md`)

- RGB8 RAW-view render (crxfast, tone LUT k 1.74), R5 Mark II testsets: the robust high-pass luma noise s (8-bit,
  MAD of Y minus the mean of its 4 neighbours at distance 2) is 1.8 / 3.8 / 5.3 / 7.4 / 8.8 / 11.5 at ISO 400 / 2000 /
  3200 / 6400 / 8000 / 12800. That matches the flat-tile std 1.9-10.3. Fit: s = 1.8 (ISO/400)^0.53. Flat-tile
  chroma std is 1.6-10.8, against 0.42-0.79 in the camera JPEG, and the camera JPEG luma is 1.9-5.9.
- The pruned decode has no high band: s from the frame reads 0.3-0.9. Use the ISO fallback there.
- A fast guided filter of Cb/Cr with Y as the guide (quarter-grid statistics, r 1 or 2, eps (3 s)^2) brings chroma to
  0.25-0.54, with mean chroma kept (+-0.6 levels p99). q92 files shrink by 3 % (ISO 400) to 23 % (ISO >= 6400).
- Cored USM (sigma 0.8, amount 0.5, core 2 s), synthetic, checked numerically:
  - the 10-90 width ratio of sigma 1.4 to sigma 0.7 edges widens from 1.98-2.01 to 2.21-2.32;
  - sigma 3 edges are unchanged;
  - without coring, luma noise rises by 30 %.
- Real near-miss check:
  - park30sep b34, ISO 12800, 25 frames, automatic proxy D: rank rho 0.99, spread 1.43 -> 1.40;
  - 10 pairs graded by the user (**human**): the sharp/slight D ratio changes by median x1.007 (0.954-1.052);
  - box D agrees with the label on 6 of 10 pairs, a weak proxy.
- C++ timing model, second phase, 64 x 512 tiles, 16 threads, untuned: 46-67 ms (chroma + USM), 72-81 ms with luma
  NR. Full-width bands are memory-bound and 4x slower.

- Finest CRX level (L0) as the tile detail signal (follow-up, **human** 854, Fusion merged10 form LOBO): univariate
  within-burst binary pair accuracy: L0/L1 auto ratio (noise- and C-RAW-quantisation-corrected, energy-weighted over tiles
  with L1 cross z >= 4) 0.914 vs RAW Detail 0.899 (+0.014 [-0.020, +0.033]) vs pruned box fa_p 0.743; contrast-normalised L0
  excess (q75 tiles) 0.877; G1 x G2 L0 cross with G2 Fourier-shifted 0.840-0.889; without the shift 0.66-0.74. Fusion: as box
  replacement -0.002 to -0.009 binary, -0.030 to -0.038 pooled; as a sixth input -0.008 to +0.003. Killed: L0 / L1 is RAW
  Detail's B2 / REF band pair again. L1 white-noise gains HL/LH 0.580, HH 1.785 (not products of 1-D gains). C-RAW step on
  the 854 set: q HL median 40, HH 64, comb on every frame. Decode: L0 entropy decoding is the full-vs-pruned cost; the inverse
  transform is about 5 % of RAW-view samples vs 45 % entropy, so reading coefficients without the inverse saves about a
  tenth of the decode (estimate). Near-miss set (16 bursts; model labels and eagle own-eye agent labels): L0 excess 0.977 /
  ordinal 0.871 (model), RAW Detail 1.000 / 0.904, pruned box fa_p 0.943 / 0.603.

## 5i. stack0929 forensics and the capture protocol (eagle 2026-10-12; `notes/2026-10-12-capture-protocol.md`)

- stack0929 (388 CR3, read from EXIF and maker notes): Canon focus bracketing, increment 4, 50 shots (one of 30), RF70-200
  F2.8 Z + RF2x at 400 mm, about 3 m, ISO 12800 in 7 of 8 stacks (one ISO 1600), f/5.6 / 11 / 16, C-RAW, electronic
  shutter, IS on, AI Servo, Flexible Zone AF 1, exposure smoothing and depth composite on. Scene: white plush owl on a
  shelf against a plain wall, at night (low contrast, few edges).
- Step size (inferred from the coarse focus-distance bins, thin lens): about 16 mm per step at f/5.6 and 44 mm at f/16,
  both about 10 px of blur-disc growth per step (Canon scales the step with N). The Sharp grade ends at 1.5 px, so each
  stack had 1-2 sharp frames, then heavy defocus. Bracketing only moves away from the start point: no front focus.
- Thin-lens blur per mm of miss (pitch 4.39 um, computed): 500 mm f/7.1 at 6 m 0.243 px/mm (1.5 / 3 / 6 px at 6 / 12 /
  25 mm); 700 f/10 at 6 m 0.351; 1000 f/14 at 6 m 0.542; 200 f/2.8 at 4 m 0.214; 500 f/7.1 at 15 m 0.037.
- Protocol choice: move the target on a slide with focus locked (exact miss mm, both sides) instead of in-camera
  bracketing. Physical labels from the setup are "setup labels": neither human nor agent.
- park1 field settings (40-file sample): Spot AF or Flexible Zone 1, Animal detection, AI Servo, f/7.1, 1/1600 s typical,
  electronic shutter, IS on. C-RAW file size 19-41 MB, rising with ISO.

## 5j. Burst 46 (park1/101EOSR5, R52_0961-0983) and level strictness (eagle 2026-10-12; `notes/2026-10-12-burst46-diagnosis.md`)

- Burst ids depend on the viewer root: rooted at park1 the same frames are burst 223.
- Soft frames 0962-0964 (ISO 10000, the user calls them soft; **agent** eye 3-5 px) score merged11 p 0.42 / 0.35 / 0.42
  (likely). Every input ranks the burst correctly.
  - What lifts them: bias + w_noise Ln = +0.90..+0.94 (the noise term alone +0.63).
  - fa_tile75 enters at 25 % of its weight at Ln 1.5 (w' -0.672).
  - Their RAW Detail sits at the 854 mean (term about 0).
  - x_E sits at its 0.40 px floor on all sharp and slight frames (weight 0.065).
  - The AF box is about 40 % background and 15 % branch.
- On the 854 set (**human**, v1 grades), frames at p 0.34-0.67 are graded slight or sharp (soft 5 of 132): the likely
  level is calibrated for v1.
- Weight candidates (854 LOBO / near-miss, **human**):
  - No noise prior (w_noise 0, refit): binary -0.001 [-0.004, +0.005], ISO >= 6400 +0.009 [+0.000, +0.035]; near-miss
    -0.003. Neutral, not a fix.
  - Detail x2 in the noisy bands: near-miss BA 0.575 to 0.450. Rejected.
- Blur Estimate (ordered logit of the grade on the Fusion logit, limits fixed at 1.5 / 3 / 6 px with the Airy disc in
  quadrature). The Sharp limit lands at p 0.84 on near-miss v2 grades (a 1.377, b 0.161, s 0.186; in sample) and at
  p 0.57 on 854 v1 grades: the user's v2 standard is stricter. Slight / Soft limits are uncalibrated (4 v2 soft frames).
- Cuts, sharp / likely. Shipped 0.67 / 0.34: 854 exact 0.628, purity 0.898; near-miss exact 0.724, purity 0.826.
  - 0.75 / 0.45: 854 0.593 / 0.924, 78 frames down; near-miss 0.683 / 0.841, 18 down. Fixes burst 46.
  - 0.82 / 0.45: 854 0.521 / 0.947; near-miss 0.683 / 0.905.
- Subject Fusion vs AF box (zone found on 510 / 835 frames of the 854 set and 69 / 199 of the near-miss set; **human**):
  - Full defer: 854 binary -0.054 [-0.168, -0.001].
  - Veto min(box, zone): -0.008 [-0.050, +0.010], purity 0.898 to 0.904; near-miss -0.004, purity 0.826 to 0.842.
- RAW Edge Width as an absolute disc (4 s) is off the user's px scale: on the 854 set, graded-sharp frames have a median
  of 4.4 px. Not usable as a hard cap.

## 5k. Sharpest Region and Registered Spectral Ratio (eagle 2026-10-12; `notes/2026-10-12-sharpest-region.md`)

- Whole-frame map (RAW Edge Width energies per 16 x 16 half-px block, 256 px tiles, checkerboard split: select on one
  block parity, read on the other). Synthetic dead leaves through pixel box + 4-spot OLPF (d 1) + Gaussian 0.45 + disc D,
  ISO 400, 512 px pooled (checked): s 0.765 / 0.862 / 1.087 / 1.403 / 1.780 / 2.575 at D 0 / 1.5 / 3 / 4.5 / 6 / 9;
  D_hat = 4 sqrt(s^2 - s(0)^2) 1.59 / 3.09 / 4.70 / 6.43 / 9.79. Quadrature model s^2 = s0^2 + (D/4)^2 holds within 3-8 %;
  dead-leaves p reads 1.05.
- Real feather texture is OFF the profile family: sharpest regions of R52_0961 / 0962 (ISO 10000) read L1 1.03 / 0.99,
  L2 0.52 / 0.65 (step max L1 0.84 with L2 0.69; p 1 texture L2 about 1.4). The solve clips to s 0.40 (table floor) on
  sharp AND soft frames: the cause of x_E at its floor on burst 46. Not shared noise: fine-scale G1 x G2 cross on
  no-core tiles -0.02 / +0.007 of auto (z -2.5 / +1.0). A sharpest-tile search maximises L1 and finds such content first.
- With an on-model gate (p >= 0.45, s inside the table) burst-46 readings are noisy (se 0.11-0.9 log2 per region) and
  do not separate the user's soft frames 0962-0964 (**human**) from 0961; the whole-frame region lies below the AF box on
  15 of 22 frames.
- Registered Spectral Ratio (two frames, same patch): R = C_X / C_Y of the G1 x G2 cross power (scene and noise bias
  cancel; patch shift cancels in F1 conj F2), fit ln k + 2 ln |2 J1(pi D f) / (pi D f)|. Real known disc on R52_0961:
  1.5 / 3 / 6 read 1.50 / 3.00 / 5.95 (checked). Synthetic 256 half-px patch, 4 seeds: ISO 400 D 1.5 0.70 +- 0.72, 3 2.75
  +- 0.24, 6 5.85 +- 0.14; ISO 3200 3 1.85 +- 1.23, 6 5.43 +- 0.50; ISO 12800 6 4.56 +- 1.55. The 1.5 px Sharp step is not
  resolvable from one patch pair at any ISO; biased low at low SNR. Narrow-band content gives no reading.
- Burst 46 belly patch vs 0961: 0962 5.5, 0963 6.45, 0965 6.8 px (NCC 0.85-0.91); wing patch inconsistent (motion);
  frames after the bird moved NCC about 0. Needs the same part, rigid NCC >= 0.8.
- Sharp-limit size (derived, f/7.1, R5 Mark II, s0 0.65 without Airy): in focus s 0.75, Sharp limit 0.84 (+0.16 log2),
  Slight limit 1.06 (+0.50), Soft 1.67 (+1.15).
- Comparison-crop shrink (a trous B3, d' = d max(0, 1 - k v / E_loc), synthetic, single plane): finest level kept at ISO
  12800 k 0.5 / J 2 0.71 (dead leaves) / 0.58 (fine texture); k 1 / J 3 0.46 / 0.23. ISO leak without noise equalisation
  total (proxy 0.00 or 1.00 by shrink strength); with equalisation 0.29 / 0.42 (24 seeds, 0.50 = none).
- Bradley-Terry + known-blur anchors, simulated observer (75 % at a 0.35 log2 step, a guess): 10 judgements per frame
  give median error x1.12 in D, rank rho 0.95, grade agreement 0.80; 6 per frame x1.16 / 0.93 / 0.67.
- Human sets, within-burst binary pair accuracy (**human**), Method A gated region: 854 whole frame 0.553 [0.490, 0.636],
  in AF box +1 tile 0.610 (m11 0.927; ISO >= 6400 box 0.700 vs 0.915); near-miss 0.564 / 0.646 (m11 0.846). Region
  touches the AF box on 548 of 1035 frames. Region widths by v2 grade overlap (sharp 0.87, slight 0.91 px). KILLED as a
  frame reading.
- Registered Spectral Ratio on near-miss bursts, all pairs inside each burst on the AF-box patch (384 px, NCC >= 0.8, no
  reference): 0.813 [0.748, 0.919] vs m11 0.944 on the same 411 pairs (-0.131 [-0.186, -0.058]), coverage 0.72; mean
  signed relative disc by v2 grade sharp -0.92, slight +2.05, soft +6.46 px (n 102 / 37 / 4): monotone and on the
  user's px scale.
- Cost: whole-frame map numpy 13-17 s per 45 MP frame per core; full decode 0.12-0.38 s; region pick 0.35-0.65 s.

## 5l. Pair Rating early check (eagle 2026-10-13; `notes/2026-10-13-pair-rating-early-check.md`)

- Data: 187 kept judgements (**human**), 4 bursts (park30sep b23, b34 window, R52_0854+2, cam0929-card1 b9). Excluded:
  5 pr2-png rows (they are on b45) and 12 undo rows. Median response time 3.7 s, not 2 s.
- Repeats: MAX_PAIR 2 gives 36 % second judgements, not 5 %.
  - Decisive-only consistency: 33 / 41 = 0.80.
  - With ties counted as disagreement: 0.63.
  - Flips: 8 / 67.
  - Ties: 0.21 overall, 0.28 on frame pairs.
- Discrimination: Davidson BT with anchors at hypot(D_a, D0), D0 fitted per burst. Pooled c1 3.5 (95 % 2.5-6), so
  W75 = 0.31 log2 (0.18-0.44); b9 dominates (c1 8 alone).
  - On the dark or featureless crops (b23, b34, 0854), D0 is at least 4 px and c1 is not identified.
  - The runtime fit (D_BASE 0) gives b34 c1 0.09: no px.
- b9 (contrasty eye region, ISO 12800): px 0.65-1.3 for frames the user grades sharp and 2.0-2.6 for slight. That is
  7 of 8 at the 1.5 px limit; first half against all within 0.4 px.
- Faults found:
  - The anchor base by es_rel max was a user-slight frame (b34 R52_0974).
  - D_BASE 0 compresses the anchor line.
  - Anchor noise is not white: PSD ratio to the frames 1.10-1.84 at low f and 0.78-0.95 above 0.2 cycles per sensor px
    (D 1-6, derived and checked). Served high-pass luma noise: anchors 4.6-6.1 against frames 6.2-6.4 (b9).
  - Dark crops: mean luma 31-38 of 255, so detail is only below about 0.1 cycles per px and discs under about 4 px are
    invisible.

## 5m. Pair Rating second check, pr5-png (eagle 2026-10-13; `notes/2026-10-13-pair-rating-check-2.md`)

- Data: picks-2.csv, 591 kept judgements (**human**): 200 pr3/pr4, 391 pr5-png over 8 bursts (set items 5-12).
- pr5 against pr3/pr4:
  - Ties 0.21 then 0.16; frame-anchor ties 0.18 then 0.085; frame-frame ties unchanged (0.26 then 0.245).
  - Second judgements 0.35 then 0.08 (half of them the planned calibration repeats).
  - Decisive repeat consistency 0.89 (24 / 27).
  - Median response time 3.6 s then 2.0 s.
- Calibration: 8 / 8 bursts pass, 4 / 4 each. The base beat anchors of 1.5 px or more in 40 / 40.
- Anchors monotone on every pr5 burst with spread (rank rho -0.83 to -1.00). The all-sharp control saturates (every
  anchor at the floor).
- The pr5 anchor base is the calibration frame, not the registration reference (reg 0,0).
- Pooled discrimination, Davidson BT with D0 per burst-group, 12 bursts: c1 8 (95 % 5-10), nu 1.0, so W75 = 0.14 log2
  (0.11-0.22). pr5 only: 0.11 (0.07-0.22). The first check's 0.31 was pulled down by dark crops.
- Pair px against the earlier user grades (**human**; 43 sharp, 16 slight, 9 bursts): AUC 0.94. The best boundary is
  3.1 px (54 / 59 agree), against 40 / 59 at the Blur Scale's 1.5 px.
- Bursts of sharp frames at 1-2 px straddle the 1.5 px limit and run to BUDGET. SE_STOP 0.25 rarely fires: se is
  0.25-0.5 at 10 judgements.
- Motion frames (user grade "motion": b247 R52_1326, b35 R52_0987) read 5.1 and 6.7 px, inside the slight range. The
  pair scale cannot separate motion from defocus.
  - A directional G1 x G2 sector test on b247 was inconclusive: the same 68-90 deg loss appears on a user-sharp frame.
- Pace: 3.0 s per pick inside bursts, 4.6 s all-in; 6-7 picks per frame on graded bursts, about 3 on controls.
- Open:
  - merged11 levels for the rated frames.
  - b34 re-rate under pr5.
  - The sharp/slight boundary after 20 bursts.

## 5n. R1: weights and cuts against the Pair Rating picks (eagle 2026-10-13 interim, 2026-10-14 final; `notes/2026-10-14-r1-weights-final.md`)

- Data: picks-4.csv (**human** pairwise picks), all 46 items.
  - Excluded: item 23 (skipped), 26 (unreliable), 1 (pr2 rows only).
  - No px scale (anchor slope c1 < 2): items 2 (b34; its pr6 re-rate is not in picks-4), 3, 21, 29.
  - Item 37 is partial (8 judgements, 1 frame).
  - Fit set: 38 bursts, 347 frames (item 27 out).
- Script: `notes/eagle/proto/2026-10-13-r1-weights.py`. merged11 inputs of the 488 set frames are cached in
  `_scratch/r1-weights/af`, and the captured inputs reproduce mg_p exactly.
- Pair fit (runtime: NU 1, PRIOR_SD 5, D0 mixture):
  - se 0.3-0.7 log2 for frames blurrier than the base; 0.8-6 log2 at or below the base.
  - D0 posterior sd 0.55-1.13 log2: D0 is not identified by the anchors.
- User limits on the pair scale (**human** grades: near-miss, then 854 v2; 90 frames, 11 bursts; burst bootstrap):
  - L1 3.02 px [2.67, 3.56].
  - L2 6.90 px [5.28, 10.45], on 5 soft frames.
  - L3 unknown (no very-soft grade).
  - Grading noise s 0.
  - Agreement of "sharp vs not": 0.68 at 1.5 px, 0.89 at 3 px.
- Diffraction: the pair scale is relative to the base, so `grade_probs` keeps airy 0.
  - D0 does not track the Airy disc: 1.43 px at f <= 7.1 (Airy 1.51), 1.42 px at f >= 8 (Airy 2.37).
  - Limit model nll by kappa: 0 36.55, 1 37.95, 2 46.09.
  - L1 at f >= 8 is 2.90 px, at f <= 7.1 3.46 px.
  - Confounded with the extender and ISO.
- Weights (leave one burst out, target P(D < L1)):
  - merged11: AUC 0.827, within-burst pair accuracy 0.769 (1257 pairs), AUC 0.894-0.898 on the user's grades.
  - Prior-centred refit: AUC -0.016 [-0.046, +0.009], pair accuracy -0.013 [-0.066, +0.021]. Fails the kill rule:
    keep merged11.
  - Free refit: AUC -0.051 [-0.096, -0.010].
  - The refit lowers fa_tile75 to 0.84 [0.52, 1.15] (from 1.33) and fa_p to 0.14 [0.01, 0.30] (from 0.42). This changes
    calibration, not ranking.
  - Recalibration slope 0.40 [0.24, 0.60]: merged11 is overconfident on px.
- Blur Estimate on the pair scale: log2 D = 1.57 - 0.215 logit_m11 (tau 0.47).
  - Median D by p: 0.82 2.37 px, 0.75 2.52 px, 0.67 2.67 px, 0.45 3.06 px, 0.10 4.12 px.
  - merged11 p spans only about a factor of 2 in D.
- Sharp-level purity (D < L1) and reach, by cut:
  - 0.67: 0.874 / 0.838.
  - 0.75: 0.881 / 0.771.
  - 0.82: 0.902 / 0.654.
  - Purity 0.90 is first reached at cut 0.82; purity 0.95 is never reached.
  - The px-mapped sharp cut is 0.45 [0.22, 0.64].
- Item 27:
  - Interim (22 bursts): it moved two refit weights by more than one CI half-width.
  - Final (38 bursts): every move is 0.41 CI half-widths or less, and limits and cuts are unchanged. Not material, so
    kept.

## 5o. R2 focus pulses inside a burst (eagle 2026-10-13 interim, 2026-10-14 final; `notes/2026-10-14-r2-pulse-final.md`)

- Data: Pair Rating picks-4 (**human**), all 46 items; 39 classified.
  - Not classified: #1 (pr2 picks only), #26 (unratable / excluded), #37 (partial: 1 frame judged), #3, #21, #29 (se
    gate) and #23 (excluded).
  - Items 15 and 40 are AF-point / static-object picks (grass, leaf), valid for timelines.
  - The b34 re-rate is not in picks-4.
- The within-burst se of a frame is se_rel = sqrt(var t_i) / c1. The runtime se also holds the burst-common scale
  uncertainty. Median se_rel 0.31 log2 (0.14-0.82) at about 10 judgements per frame: 2.2x the 0.14 step. A per-frame
  departure needs about 0.5 log2 (D x 1.4) at z 1.645.
- A per-frame z rule without a burst null calls 19-89 % of null bursts non-stable (median 43 %). Calibrate each burst by
  draws of u ~ N(base, se_rel).
- Final classes after the picks-5 update and the drift check: hunting 9, drift 8, drift+pulse 2 (1 without item 27),
  pulse-large 5 (4 without item 2), pulse 2, miss-all 1 (b35, motion), stable 4 + 8 not above the null. Non-stable 27 of
  39 (25 of 37 without items 2 and 27).
  - Drift check: refit the line without the departed frames, then a no-drift null with the residual overdispersion.
    It confirms #25, #32, #34, #43 and #45 (C 1.1-3.2 log2 over 0.37 s, p <= 0.006), plus #28 (4 frames, fragile) and
    #39 (p 0.027).
- Item 2 (b34) is semi-unreliable (user). With pr4 + pr6 picks, 0968-0970 read 44-69 px: extrapolated past the 8.5 px
  anchor, so only the large departure holds. Its median se_rel is 0.86.
- Flags against the near-miss grades (**human**): soft 3/4, slight 6/18, sharp 3/50.
- Detecting a departed frame (376 frames, 81 positive, 39 items, burst-bootstrap CI):
  - metadata does not track it: focus-distance tag 0.49-0.58, AF-area move 0.48, frame interval 0.43; metadata-only
    LOBO 0.48;
  - es_rel (older af_field AF-box reading): 0.79 [0.72, 0.86], LOBO logistic 0.78 [0.72, 0.85]; without item 2,
    0.78 [0.71, 0.85], LOBO 0.78 [0.70, 0.84];
  - metadata added to es_rel: no gain;
  - within-burst Spearman of u: es_dev 0.60, fd_px -0.05.
- Supervised 2-state HMM on es_dev, LOBO, 57 runs: 0.745 against 0.791 frame by frame, paired -0.046 [-0.077, -0.017].
  KILLED. Departures do not persist (P(departed to departed) 0.33).
- Focus-distance tag (0x4058): inside a burst it varies by 0.41 % (median sd). On a still subject that would be a
  thin-lens disc of 1.6 px (median) and 8.3 px (p90) on frames the picks call sharp. So it is not the focus at the
  exposure at px level.
- LensFocusDriveCount (CTMD) is constant inside a power-on session.
- Burst timing: Continuous High+ electronic is about 30 fps (interval 30-40 ms at 10 ms resolution); AF sampling rate
  tag 60 on these bursts. A 12-frame window covers about 0.37 s.
- AF sampling rate (AFSamplingRate, CTMD AF ring, R5 Mark II): 60 Hz is normal; 30 Hz is mostly a per-session state,
  not caused by light; 15 and 7.5 Hz occur in dark H/H+ bursts (the stored value 8 means 7.5 Hz); 120 Hz states are
  brief and rare. crxfast reads it from both ring layouts (168-byte records, and +0x1a of the 112-byte records:
  matched the stamp cadence within 10 % in 3,185 of 3,442 files, 60 over 30 Hz stamps in 167).
- R5 Mark II 112-byte AF ring (crxfast layout `112`): area at +0x62 (the 168-byte tail 0x32 bytes earlier) is the only
  decoded field; 250 of 3,442 files have it, one box of one scene, within 71 AF image px of AFInfo2. Unverified
  candidates: raw point +0x30/+0x32 or +0x34/+0x36 (the latter equals the AFInfo2 point), target +0x5d low nibble,
  subject +0x59; no focus-distance field matched FocusDistanceLower. No ring sample is stored in both layouts.
- What selects the 112 vs 168 ring layout (eagle 2026-11-24, 27,608 unique R5 II files, 3,439 x 112 in 59 PowerOnTime
  segments; outputs `<magpie-data>/body-noise-compare/afring/layout112/`): **nothing recorded tracks it perfectly.**
  - It switches only at a live-view restart: 9 of 10 switches are at a new PowerOnTime, 1 is inside a session
    (2026-10-14, R52_5738 -> R52_5740, 112 -> 168) right after a 50-shot focus-bracketing run whose in-camera depth
    composite (JPEG-only R52_5739) took the skipped file number. There are 0 switches across about 27,000 frame pairs with no restart.
    A restart does not force a switch: 54 of 58 power-ons after a 112 frame stay 112, and 38 of 39 composites inside 112 runs stay 112.
    The layout behaves like a sticky state that is applied at restart.
  - The in-session switch changes no setting. crxfast meta differs only in exposure (ISO 25600 -> 100, 1/1600 -> 1/25,
    f/5.6 -> f/4), MeasuredEV 7.5 -> 8.5 and leak fields. Every maker-note tag and every non-ring CameraInfo byte that differs
    also varies within its block, except CameraInfo 0x0ea0 (7 -> 10, not a flag elsewhere).
  - No non-ring CameraInfo byte flips at all 10 switches. A depth-3 byte tree scores 3,428/11/18 in-sample but
    2,872/567/1,115 when whole sessions are left out (overfit to lens and night). Refuted: AFConfig 0x16/0x17
    (1 on every frame of the 2026-10-04 night, both layouts). The rings are frozen during focus bracketing:
    consecutive bracketing frames carry byte-identical rings.
  - The 112 layout only ever appeared at night (20-06 h), with SubjectToDetect People, no extender, Blackout-free Off,
    Single or Continuous Low drive and AFPointsInFocus "(none)". Only MeasuredEV < 0 (707 files, 22 segments) and MF
    (47 files) are 112-only. The light at the first frame of a segment separates 268/286 segments
    (MeasuredEV < 1.5: TP 48, FN 11, FP 7). Bright 112 starts exist (LV Bv 4.5-6.2). Light at shot time is therefore not the rule.
    The light at the restart itself is not recorded.
- AF settings over all 9,310 field CR3 (581 bursts):
  - vary: TS -2 / 0 / +2 (-1 on 16 frames), AD +2 / 0, area mode, Whole Area Tracking;
  - constant: 2nd image priority, initial AF point, subject switching.
- Confounds:
  - TS goes with the shoot, the hour, the light and the area mode (TS+2 is Spot AF in 70 % of its bursts).
  - AD 0 = 38 bursts, one park1 hour, TS-2.
  - Rated non-stable rates: TS+2 6/13 vs TS-2 10/20 (Fisher p 1.0); AD0 2/7 vs AD+2 18/32 (p 0.24). No effect is
    resolvable.
- Controlled test: Set 8 draft (`notes/eagle/2026-10-13-capture-set-servo-ts.md`).

## 5p. Alias Meter: G1 - G2 disagreement (eagle 2026-10-14; `notes/2026-10-14-alias-meter-spike.md`)

- Fold rule (derived, checked numerically): with G2 moved onto the G1 positions by a band-limited half-px shift,
  D = G1 - G2s = 2 A + noise. A is scene content beyond the plane Nyquist limit (0.25 cycles per sensor px) on exactly
  one axis (fold k = (1,0) or (0,1), residual phase -1). In-band content (k = 0) and both-axes corner content
  (k = (1,1)) cancel.
  - Synthetic checks: band-limited scene A1 -0.003, corner-only -0.004, one-axis +18.1, pure noise -0.002 to -0.011.
  - This is the maze MHC draws on the sharpest RAW-view areas. A G1 x G2s cross spectrum loses the same A as negative
    power near the plane Nyquist limit (the pairs.py content-gate note).
- Synthetic, A2 = E_D / E_S (alias power over in-band hp power; OLPF 1 px, pixel box, disc D), low or mid noise, D 0 /
  1 / 2 / 3 / 4.5 px: 0.120 / 0.099 / 0.052 / 0.014 / 0.003. A2 is only -18 % from 0 to 1 px: the OLPF and the pixel
  aperture already hold the MTF beyond Nyquist low.
  - At ISO 12800-like noise, sd 0.01-0.25.
  - A 5 % noise-model error flips A2 negative.
  - A tile regression (A4) is immune to that error but noisy.
- Real, Pair Rating fit set (371 frames, 39 bursts, **human** picks, pair scale u):
  - The effect is in the RAW. Pair crop z_D >= 3 in 0.79 of frames (0.87 below 3 px). Median A1 by D: below 1.5 px
    0.255, 1.5-2 0.211, 2-3 0.194, 3-4.5 0.098, 4.5 and above 0.034. On soft frames the D map is noise.
  - Tile-regression noise factor k: 1.10 at ISO < 1600 (C-RAW quantisation, inferred), 0.96 at >= 6400.
  - Camera JPEG fine energy sits on the alias tiles (corr +0.82 to +0.94, 3 sharp frames). Our render adds no energy
    there (render/JPEG 0.59-1.04): the maze is MHC's rendering of real content.
- Ranking: within-burst pair accuracy (|du| > 0.28), merged11 0.761.
  - A1 crop 0.788 (+0.028 [-0.015, +0.081]).
  - A1 AF box 0.736; A2, A3, A4 0.676-0.722.
  - Control S1 (in-band hp(S) energy, noise-normalised, same crop) 0.854 (+0.093 [+0.045, +0.150]).
  - Sharp end (both frames below 3 px): A1 0.684, S1 0.727, merged11 0.653. D < 2 vs 2-3 px within bursts: A1 0.793,
    S1 0.837, merged11 0.806.
  - A1 over merged11 + S1 (LOBO, y = D < 3 px): AUC +0.004 [-0.003, +0.013], pacc -0.008 [-0.030, +0.013].
  - KILLED as a rating input: alias power is fine-detail energy through a narrower, noisier window, and it does not
    saturate later.
- ISO >= 6400: A4 0.596, A1 0.714, S1 0.819. Noise hides the alias.
- Motion (6 frames with the user's mark): A1 ranks in line with their larger D. Not a motion signal.
- Side finding: against the pair scale, readings on the pair crop beat merged11's AF box (S1 crop +0.093; S1 AF box
  -0.010). This is partly by construction, since the user judged that crop. It conflicts with the 5g finding
  (whole-frame grades follow the AF box).

- picks-5 update (2026-10-14): item 2 (b34) has a px scale from its pr6 re-rate (43 picks, eye crop).
  - c1 2.81. Base 0974 reads 0.91 px, 0971 reads 5.28 px, the soft pair 0969 / 0970 reads 11.6-17 px.
  - The pair scale reverses the user's earlier grades (**human**) on 0974 (slight) and 0971 (sharp).
  - With item 2 in the limit fit, the grade AUC of -u is 0.889 instead of 0.936. By the user's addendum (semi-unreliable)
    it stays out of the limit fit.
  - Limits unchanged: L1 3.02 px, L2 6.90 px.
  - Weights and cuts are unchanged with or without item 2 (B moves 0.08 CI half-widths or less; kill rule fails).
  - Shipped 0.82: purity 0.899 [0.819, 0.963] with item 2, 0.902 without; reach about 0.66.
  - With item 2 in, purity 0.90 is first reached at 0.84.

- Addendum, alias certificate and focus map (eagle 2026-10-14; `notes/2026-10-14-alias-certificate.md`). Runtime
  `aliasmap.tiles()` (z >= 3 per 16 plane-px tile); 377 frames, 40 bursts, **human** pair scale; all frames C-RAW 14 bit.
  - Certificate "certain tiles in region => sharp": KILLED.
    - Pair crop k >= 1 is certified on 94 % of frames: precision P(D<3) 0.680 (base 0.655), recall 0.972.
    - k >= 8: precision 0.802 [0.70, 0.89], recall 0.854.
    - ISO < 1600: precision 0.51-0.57 at base 0.50, no information. Soft low-ISO frames (D >= 4.5 px) keep 33 % of
      tiles certain, rising with texture.
    - Cause: detection depends on SNR, and the alias decays smoothly with blur. Probably also C-RAW per-plane
      quantisation noise in D (inferred).
    - Against merged11 0.82 (purity 0.894, reach 0.648):
      - confirmation: +0.012 [-0.002, +0.027] purity;
      - promotion of likely and certified frames: purity 0.854, reach +0.23, which is close to lowering the cut;
      - same-level tie-breaker on the AF box: 0.650 [0.44, 0.82], below S1 on the box (0.742).
  - Focus map: useful at ISO < 6400 as a focal-plane display.
    - On D < 3 px frames, the alias density peak falls in the pair crop 0.52 [0.38, 0.65] of the time (base 0.09; S1
      peak 0.14); enrichment 3.1x (top S1 tiles 2.5x).
    - Items 15 and 40 (AF on grass or leaf): the map traces the depth-of-field band, or the objects at the focus
      distance, and it moves with the focus.
    - Item 8 (ISO 12800): speckle only.
  - The real false-tile rate rises with luminance: 0.0019 to 0.0255 by quintile on soft ISO >= 6400 frames, against
    the nominal 0.002.
    - Proposed: a per-frame k(m) calibration on low-S1 tiles, or a rule that requires a certain 8-neighbour.
  - Bright defocused background lit (eagle 2026-10-14, `notes/eagle/2026-10-14-alias-map-bright-background.md`; one
    frame, user's report, **human** observation that the background is out of focus): R5 Mark II, ISO 640, C-RAW.
    - Cause: the Library View passes the frame's raw Frame Noise a (0.608, rel. se 0.46, rejected by `own_ok`) to
      `aliasmap.tiles` (`libview._alias_tiles`), not the resolved a. True slope from flat-tile per-plane Laplacian
      noise: 1.70 (G1, G2 alike); park1 ISO 640 pool 1.48 (6 frames).
    - With a 0.608: 71 % of 3844 tiles drawn, bench back 95 %. With 1.48: 18 % / 12 %. With 1.70: 14 % / 0 %; the
      rest sit on the in-focus light feathers.
    - Blur test (sigma 3 sensor px + model noise): z >= 3 in 0.5-3 % of tiles; smooth-scene residual in D 1-4.5 % of
      the noise variance (G1/G2 gain, shift and 7x7 leakage together). True alias on the bench refuted.
    - C-RAW ISO 640 dark tiles: per-plane noise 0.66-0.69 of a m + b (Dark Strip b); flat-fit intercept b' 78 vs 202.
    - Sensitivity: about 1 z unit per 10 % noise-model error on a 256-px tile.

## 5q. Small neural network for blur (eagle 2026-10-14, design only; `notes/2026-10-14-nn-sharpness-design.md`)

- Design, no training run. Pick: per-tile blur regressor (7 conv 3x3 + 2 conv 1x1, 84,523 params), input G1 and G2s
  noise-normalised, output log2 D + log sd + motion logit per 8 x 8 plane-px cell; trained on synthetic blur put on
  real low-ISO sources from bursts outside the Pair Rating, 854 and near-miss sets. Siamese head fine-tune on the
  **human** picks second, only if the regressor passes.
- Bar: S1 crop pacc 0.854 vs merged11 0.761 (5p protocol, 371 frames, 39 bursts). Kill if pacc < 0.80, or below S1
  (CI upper < 0) and adds < +0.01 over merged11 + S1.
- Synthetic blur must run on the green quincunx (diamond band limit, OTF at true frequency), not per Bayer plane.
  Checked numerically (`notes/eagle/proto/2026-10-14-quincunx-blur.py`, cosine at 0.30 / 0.05 cycles per sensor px,
  Gaussian PSF): beyond-plane-Nyquist amplitude at sigma 1.5 px truth 0.016, per plane 0.154 (9x), quincunx 0.017.
  `pairs.py anchor_plane` blurs per plane: its anchors keep too much one-axis alias content (effect on the pair
  scale not measured).
- Machine: Zen 5 8C/16T, AVX-512; iGPU Radeon 860M, no CUDA, no ROCm. Viewer numpy links reference CBLAS (sgemm 8.8
  GFLOP/s). torch 2.14.0+cpu already in launch.py's `.venv-yolo-export`. Measured with random weights: training step
  747 tiles/s (64 x 64 x 2, 8 threads); onnxruntime CPU 15.9 ms per 240 x 240 plane-px crop on 1 thread (1.20 GFLOP),
  5.8 ms on 4; numpy 237 ms.

## 5r. Green Detail term and weak-spot ranking (eagle 2026-10-15; `notes/2026-10-15-weak-spots-ranking.md`)

- Name: Green Detail (formerly S1; code `green_detail`, column `gd_z`) = E_S / var_hpS, S = G1 + G2s, hp = S - Gauss(S, 1
  plane px), noise-debiased by the a m + b model. Not the Alias Meter (G1 - G2s).
- User decision 2026-10-15: very-soft rank dropped; levels sharp / likely / unsure; 0.10 cut and L3 gone; only the 0.82
  (L1) and 0.45 (L2) cuts need calibration.
- Term x = ln(max(GD, 0) + 0.1), abs or burst-relative (minus burst median); LOBO logistic on merged11 logit as offset
  (OFF) or refit (JOINT). **human** labels: G 835 rows / 47 bursts; N 208 / 14; P 371 / 40 (picks-5, 1337 pairs, 650
  sharp-end pairs). M0 on G is in-sample (merged11 fitted on the 854 set).
- AF box and subject zone (mask zone; 510 G, 72 N, 174 P rows): KILLED. P pacc gain OFF -0.001..+0.007, every CI touches
  or is below 0; G band AUC d -0.003..+0.003 (zone-only rel ISO >= 6400 -0.012); N box rel +0.017 [-0.038, +0.069].
  GD alone on the box 0.749 on P vs 0.851 on the pair crop.
- Pair crop (circular) rel OFF +0.039 [+0.022, +0.063]; the gain holds where the crop is the AF box (part af 0.718 vs
  0.620): the cause is **registration** (same content in every frame), not the eye/head part. Region size also differs
  (480 vs 256 px).
- Registered Green Detail (machine: crop on the highest-p frame's AF box, `pairs.match_part`, score >= 0.7, ncc >= 0.5):
  P fallback OFF +0.018 [+0.005, +0.032], pacc_s +0.021 [+0.002, +0.039], ISO >= 6400 +0.026 [+0.001, +0.050]; same
  rows unregistered box +0.009 [-0.000, +0.019]; robust to items 2, 27, 15/40. G +0.001 [+0.000, +0.003], N +0.003
  [-0.005, +0.013]: no loss, no visible gain. Coverage P 0.93, G 0.32, N 0.45; on registered G/N frames merged11 already
  0.937 / 0.956. Passes the formal kill rule; HOLD until a label set with >= 60 % registration shows a CI > 0.
- Anchor alias bias (pairs.anchor_plane per plane), synthetic: no bias on the fine-detail band 0.10-0.50 cycles per sensor
  px (<= 0.02 log2); beyond-Nyquist band only: 3 px anchor looks 2.6 px (-0.16 log2 effective, about one W75). Negligible.
- Cost: GD 7-68 ms numpy per 256-768 px region + 34 ms full decode; registration about 0.4-0.5 s per frame per core numpy.
- Ranking (gain per effort): registration-based reading; high-ISO burst verdict cut; sharp end (same as first);
  calibration of 0.82 / 0.45; motion vs defocus; low-ISO false sharp; anchor alias.

## 5s. Registered Green Detail adopted; production spec and ladder scoreboard (eagle 2026-10-15; `notes/2026-10-15-registered-green-detail-spec.md`)

- Decision (magpie after the user, 2026-10-15): ADOPTED on the pair picks; one zone per burst (the AF box of the highest
  base-p frame), registered; P picks are valid ground truth; G/N coverage not a blocker; no AF-vs-subject question.
- Names (proposed): Green Detail (`gd_z`), Burst Registration (the step + term). Term logit += 2.19 x_rel, no intercept, no
  clip; MODEL_V `merged11r`, new RGD_V `rgd1`; CACHE_V unchanged (burst cache `regdetail.json`, sig without CACHE_V).
- Reference code `notes/eagle/proto/2026-10-15-rgd-reference.py`: reproduces the 2026-10-15 run exactly (377 P frames,
  registration decisions and gd_z, relative difference 0). Golden `_scratch/rgd-spec/golden_P.csv`.
- Synthetic (seed 7/11, 1/f^2 texture, disc + pixel box, a 2, b 30, 800 DN): gd_z 32.9 / 26.4 / 15.9 / 8.10 / 4.16 at
  disc 0 / 1.5 / 3 / 4.5 / 6 px; flat noise -0.030 (var_hp treats the shifted G2 noise as white: about 3 % high).
- Inputs: row noise (`raw_a_used`, `raw_bg`) is fine (a ratio to measure_file 0.93-1.21 p5-p95; pacc +0.019 vs +0.018).
  Black must be the measured Dark Strip black: tag black differs up to 5.6 DN (median 1.2) and moves gd_z up to 83 % on a
  dark crop (median 0.1 %), 59 frames.
- crxfast `plane_mask` 6 decodes G1 and G2 identical to a full decode (10 C-RAW frames, separate processes), half the cost:
  664 px green 74 ms vs 600 px all planes 240 ms, 1 thread, mid-frame. Decode cost grows with the window's bottom row.
- Timing, 1 core: match_part 18 ms, GD 30 ms per 544 px, rawcrop.info with Dark Strip 60-70 ms; planned form about 195 ms
  per frame (sum of parts, unverified end to end); per-burst pool scaling sub-linear (1 / 4 / 8 workers: 141 / 78 / 68 ms
  per frame wall with crxfast 8 threads).
- Ladder scoreboard `analysis-scripts/nn/ladder.py`, P (**human**, 377 frames, 40 bursts, 1381 pairs |du| > 0.28):
  pacc pair crop GD 0.854; linear control on registered crop 0.810 (+0.030 [+0.002, +0.059]); GD registered 0.803
  (+0.025 [-0.011, +0.059]); merged11 + RGD 0.779 (+0.018 [+0.006, +0.033]; row noise +0.019; LOBO weight 1.26-1.82,
  +0.015 [+0.004, +0.027]); RAW Detail 0.776; merged11 0.760; fa_p 0.760; A1 reg 0.756; GD box 0.749; A1 box 0.736;
  es_rel 0.734; x_E 0.723. Top-frame hit (within 0.28 log2 of the sharpest): merged11 0.51, + RGD 0.56, pair-crop GD 0.69.
  The registered crop is the lever, not the estimator (linear control = GD there).
- Levels with the term: P sharp cut purity 0.894 -> 0.903, reach 0.658 -> 0.724 (24 cross, 20 up); G sharp precision
  0.948 -> 0.957, recall 0.637 -> 0.649 (19 cross); N 0.911 -> 0.941, recall 0.772 same (6 cross). Likely cut unchanged.
- x_rel on P registered frames: p1 -1.13, p99 +0.68, range -1.88..+0.89.

## 5t. Gemini Deep Research reports: sharp end at high ISO, motion vs defocus (eagle 2026-10-15; `notes/2026-10-15-deep-research-review.md`)

- Outside AI output. Most benchmark numbers are unsourced (treated as fabricated). Misattributions: FBA as "IEEE TIP"
  (it is CVPR 2015 / arXiv); SmartBlur "1,000 images" (it has 10,000); ExifTool FocusDistanceUpper/Lower "ShotInfo
  67/69" (they are 19/20). DPRAW on R5 Mark II: right after all; the user reports a recent firmware added it (2026-10-15). Correct: ImageStabilization CameraSettings index 34; no
  gyro trace in still tags; C-RAW three levels and QP 131-167 (lightcraft).
- The report's "unbiased" cross estimator sum max(0, Re G1 G2s*) is biased: +0.46 of the hp noise power on pure noise
  (checked). Derived: the per-bin Re part is Laplace, so E[max(0, X)] = N/4. Clip after summing, never per bin.
- G1 x G2s cross energy instead of the noise subtraction in Green Detail (hp(S)^2 - hp(D)^2 = 4 hp(G1) hp(G2s)),
  set P (**human**, 353 registered, 1381 pairs). Term vs gd_z term -0.004 [-0.012, +0.002], sharp end -0.006,
  ISO >= 6400 -0.002. Raw reading -0.021 [-0.057, +0.005] (ISO 1600-5000 -0.043). Model-free P_S / P_D - 1: -0.116.
  KILLED. Cause: the cross form subtracts the one-axis alias, which carries the sharp-end signal, and the noise term
  has 1.5x the sd. Prototype `notes/eagle/proto/2026-10-15-dr-cross-check.py` (gd_z equal to golden_P to 4e-14).
- The noise model is right on registered crops. mean hp(G1 - G2s)^2 / modelled var_hp is 1.00 (0.96-1.17) at ISO >= 6400
  for D 3-6.9 px and 0.957 for D >= 6.9 px. At ISO 1600-5000 it is 1.02 for D 3-6.9 px. Sharp crops read 1.16-1.27
  (the alias). ISO < 1600 reads 1.28-1.37 at every D. gd_z < 0 on 3 of 353 crops: the "subtraction instability" is an
  A2 ratio problem (5p), not a Green Detail problem.
- DFD spectral ratio = Registered Spectral Ratio (5k), already lost -0.131. Registered Green Detail is its one-band,
  burst-median form.
- Spikes proposed: Registered Smear Ellipse (burst-relative sector ratio of cross-gradient energy, the 5e model; it
  needs cause tags, at least 40 motion and 40 focus frames); kinematic smear prior |d| T_exp / Delta_t from the
  registration; Fisher-weighted registered detail (w = f^2 S / (S + N), S = burst median; derived, not checked); burst
  DFD fit for px calibration only.

## 5u. Extreme-ISO ranking, DPRaw disparity, Band Ladder (eagle and sparrow 2026-10-14; `notes/eagle/2026-10-14-extreme-noise-readings.md`, `notes/2026-10-14-extreme-iso-dpraw-bandladder.md`)

All labels physical (agent-made blur-disc |c|), not human ratings.

- Noise lines, R5 Mark II ladder medians (m 1060 DN): ISO 12800 a 34.8, b 8827; 25600 a 68.0, b 34504; 51200 a 131.8,
  b 115353. Per-pixel SNR 4.95 / 3.25 / 2.10. Read noise 2.6-2.7 e- at all three; b scales as ISO^2 (inferred).
- Ladder gd_z is flat above about 9 px and reads -0.02 to -0.06 at large blur at ISO 12800-51200 (noise model 2-6 %
  high there). Pool (a, b) per burst; a per-frame 1 % error costs 0.02-0.06 of fine-band pair accuracy (model).
- Model: within a stack scene variance cancels; coarse octaves (0.016-0.06 cyc/px) rank 6-45 px blur at ~1.0 even at
  51200 in 288 px; the fine octave ranks 1-6 px (0.95 at 25600, 0.76 at 51200). Measured (Band Ladder spike, fixed AF
  box 288 px, 12800+25600 pooled): band_ladder (5 DoG octaves, ln max(P_k, 2 sd_k) summed) 0.988 all pairs vs box_std
  0.947, gd_z 0.727; under 6 px gd_z 0.897 vs band_ladder 0.823 (kill criterion failed). With a 0.8-1.25 per-frame gain
  jitter box_std drops to 0.70, band_ladder stays 0.96. Variant-B labels (z from box_std) erase band_ladder's lead over
  box_std (-0.005). Band Shape (fine minus coarse) has the wrong sign on all pairs (0.26): KILLED.
- DPRaw (R5 Mark II fw 1.3.x): A+B in track 2, A in track 4; rawpy ignores shot_select for CR3 (swap trak boxes in
  memory). A-track black is lower than AB by 0.2 DN at ISO 100 up to 9.9 DN at 25600, and differs per CFA phase: take
  OB means per track and phase. B/A gain 0.97 at ISO 100 falling to 0.85 at 25600 (scene 12); scene 13 reads 1.10-1.15
  (unexplained).
- DP disparity = alpha x c_signed: alpha 0.434 AF box, 0.41-0.48 tiles at 50 mm f/2 (theory 4/(3 pi) = 0.424);
  d > 0 for front focus. Holds to ISO 25600 (sign accuracy 1.00 smoothed). Smallest |c| separated from 0 at 2 sigma,
  288 px, 7x7-smoothed: about 4-7 px at 25600 (CRB 0.3 px; the estimator is far above the bound). Scene 13 AF box fit
  fails (alpha 0.19, rms 13.6 px).
- Label circularity: DP zero crossing vs gd_z peak -1.0 mm (+2 px c) in the AF box, vs box_std peak -0.6 mm; tiles up
  to 2.5 mm (4 px). Ladder labels carry about +-2 px near focus.

## 5v. Gemini high-ISO answers, review checks (eagle 2026-10-14; `notes/eagle/2026-10-14-gemini-high-iso-review.md`)

All labels are physical (agent-made) ladder labels, not human. Outside AI output; it cited our internal notes, so it is
not independent evidence.
- Band weights near focus (stored Band Ladder features, ISO 12800+25600, pairs under 6 px, 96-141 pairs, 26-33 stacks):
  Fisher weight w_b ~ f_b^2 SNR_b^2 / ((1 + SNR_b)^2 relsd_b^2) (derived) 0.780-0.833 vs Band Ladder 0.750-0.851. No
  gain. Gemini's f^2 / std(P) with a LOO reference: 0.79-0.86 near focus but 0.71-0.81 on all pairs (Band Ladder 0.99).
  Linear without the floor: +-0.04, no consistent sign.
- The Band Ladder vs `gd_z` gap (0.823 vs 0.897) is region plus label zero point. With variant-B labels at 576 px:
  0.833 vs 0.828. On the same fixed zone the `gd_z` band reads 0.74-0.85; the runtime region adds +0.03 to +0.10.
- Vollath F4 (R(1) - R(2) on S) vs model-subtracted hp(S) energy on the same zone: 0.74-0.86 vs 0.74-0.85, mixed signs.
  No gain. F4 bias = (rho1 - rho2) var(S), about 3.5 % of var(S) at 51200. Its weight cos 2 pi f - cos 4 pi f is negative
  above 1/3 cycles per plane px.
- Green-plane noise correlation, R5 Mark II ladder, defocused zones (|c| > 25 px), lossless RAW and C-RAW:
  - Lag-1 is <= 0.017 at 6400-25600, the residual being signal.
  - High-band PSD (0.35-0.5 vs 0.08-0.2 cycles per plane px) is 0.95-0.97.
  - At 51200, lag-1 is +0.028 and the PSD ratio 0.82-0.83, equal in RAW and C-RAW: a mild low-pass upstream of CRX.
    One scene only.
  - corr(G1, G2s) is 0.004-0.026: the green-pair rule holds.
  - The user-confirmed in-RAW NR (PhotonsToPhotos) shows as no strong green spatial filter at 6400-25600.
- A LOO or any per-burst reference does not change a within-burst order for scores linear in P or ln P (derived). It
  only rescales cross-burst magnitudes, by K/(K-1).
- Power sizing: the answer's SE figures are 2.4x too small. Size from the measured disagreement rate on P:
  half-width(B) ~ hw_40 sqrt(40 / B). For a paired difference, disagreement-only sampling is unbiased (McNemar). For
  absolute pacc, keep a random stratum.
- C-RAW L0 quantiser step (ladder card 1014, comb period of the 5/3 L0 histograms of G1):
  - HL/LH: 25 / 40 / 64 / 102 DN at ISO 6400 / 12800 / 25600 / 51200.
  - HH: 50 / 80 DN at 6400 / 12800.
  - sigma_HL / Q is 5.3-6.2, so the quantiser adds about 0.3 % of the noise variance.
  - Contradiction: park1 reads HL 40 from ISO 2000 up.
- Same scene, C-RAW vs lossless: b and a within 1-2 % at 12800-51200. Between sessions b moves about 10 % at the same
  ISO; the cause is open (shutter mode?).
- Dark Strip after a sigma-6 high-pass (R5 Mark II, lossless ISO 5000 and C-RAW 6400-25600): lag-1 x 0.00-0.02,
  y 0.01-0.03, all planes. No spatial filter is visible in the strip. A downloaded lossless ISO 1000 sample reads
  y 0.33, x 0.13: structure, open.
- The Davidson tie model is already in `pairs.fit_bt` (NU 1.0).

## 5w. Gemini round 2, checks (eagle 2026-10-14; `notes/eagle/2026-10-14-gemini-high-iso-review-2.md`)

- Tile pooling of Registered Green Detail on P (**human**, 39 bursts, 1241 pairs, 4 x 4 tiles of the 480 crop, per-tile
  ln(max(g, 0) + 0.1) minus the burst median). Paired against full registered Green Detail (0.803; 0.722 at >= 6400):
  - Trimmed mean: all +0.011 [-0.017, +0.040]; >= 6400 +0.034 [+0.015, +0.059].
  - Median: all -0.001; >= 6400 +0.048 [+0.019, +0.081].
  - On the ladders (physical) both lose under 6 px: median -0.05 to -0.16, trim -0.02 to -0.11.
  - Status: hypothesis. A spike is planned (hybrid outlier-tile drop, decision on held-out human labels).
- Salient 240 px sub-window (max excess power on the reference frame): >= 6400 +0.000 [-0.040, +0.042], all +0.012.
  KILLED. The pair-crop advantage (0.822) is not reproduced by a contrast-chosen sub-window.
- C-RAW step (LibRaw `crx.cpp`):
  - The format has a per-line qParam (old header) or a per-tile QP map on 8 x 2 blocks (new header); the step per
    coefficient is qStepBase + q_step_tbl x qStepMult / 8.
  - Measured HL (HH):
    - Park shoots: 20 (40) at ISO 1600-5000; 25 (51) at 6400; about 28.5 (57) at 8000; 40 (80) at 12800.
    - Ladder zones: 64 (128) at 25600; 102 (204) at 51200.
  - Low-activity blocks take finer steps: at 12800 one frame mixes 25 and 40.
  - The old "HL 40 from ISO 2000" record is wrong.
- Noise line vs f-number (ladder cards): f/2 a and b about +13 % over f/4-f/11, at 6400-25600, stable across 3 + 4
  power-ons. Clock time is confounded. EFC b +9-10 % over electronic at f/2.
  - Inferred cause: a wide-aperture raw gain. Confirmed by the 2026-10-15 A/B capture (5y): smooth in f-number,
    lens-independent, no drift; digital at 51200.
  - Risk: the Frame Noise folder pool has no f-number key.
- 51200 low-pass:
  - Scene 2, same lens and f/2: lag-1 0.000 / 0.003 / 0.027 at 12800 / 25600 / 51200; PSD ratio 0.98 / 0.955 /
    0.82-0.83, the same in RAW and C-RAW.
  - Gemini's 3x3 kernel (c 0.0126, d 0.0056) fits the lags, but its PSD ratio is 0.866, not 0.82.
  - A slow roll-off with ISO exists at zero lag-1. The kernel is not identified.
- Registration on the static scene (D5): raw-pixel NCC is within 2 plane px on 0-12 % of frames at 12800-51200. With
  sigma 2: 83-92 % at 12800-25600 and 54-71 % at 51200 (near focus 86-100 %; failures at |c| >= 45 px). The shipped
  matcher is already sigma 2.
- Fisher (derived and checked numerically): a shared unknown scene spectrum costs nothing for D_k - D_l at any K. An
  unknown per-frame gain costs Var x 1.36-1.37 (f^-2 scene, 0.02-0.25 cycles per sensor px).
- Sizing (P, **human**): SE of a paired pacc difference ≈ 0.24 sqrt(q / B) at about 32 pairs per burst (q =
  disagreement rate; design effect about 1.8). B ≈ 0.22 q / h^2 for a half-width h.
- Alias Map: `field/libview.py:486` and `:562` use the frame's own `est['a']` without `own_ok`. This is a real bug;
  the fix is `rawgate.noise_of(row)`.
- Gemini's Popowicz 2017 details are wrong. The real paper is arXiv 1709.09458, DOI 10.1007/s11207-017-1211-3,
  36 measures, Hinode SOT data; it recommends the Helmli-Scherer Mean, MFGS and the DCT energy ratio. No F4.

## 5x. Gemini round 3, checks (eagle 2026-10-14; `notes/eagle/2026-10-14-gemini-high-iso-review-3.md`)

- Tile pooling, P (**human**, D8) vs ladders (physical), under 6 px:
  - No variant wins both.
  - Median: P >= 6400 +0.048 [+0.021, +0.082]; ladders -0.05 to -0.16.
  - Energy-weighted 3 MAD hybrid: P all +0.023 [-0.003, +0.052], >= 6400 +0.014; ladders -0.08 to -0.16. The
    review-2 spike's primary variant is killed.
  - Inverse-variance weights: P >= 6400 +0.000; ladders neutral to -0.12.
  - Median over informative tiles only (burst-median T > 0.3): ladders fixed, P gain gone (+0.018, CI spans 0).
  - Mechanism on the ladders: floored flat tiles have r ≈ 0 and pull the median to 0.
  - P gain comes from low-detail tiles voting equally (ties only 1.9 %). Hypothesis: high-energy tiles in real
    bursts are often off-subject. Test with the subject mask.
- f/2 step (same 50 mm lens, electronic shutter), a ratio / b ratio:
  - High ISO: 1.075 / 1.118 (6400), 1.078 / 1.133 (12800), 1.082 / 1.117 (25600).
  - Analog gain g ≈ 1.08 with 70-80 % of the read variance before it; b/a^2 (e-^2) is lower at f/2.
    REFUTED at ISO 51200 by the 5y comb test (pure digital gain, b ratio = g^2); at 100-25600 the b ratio is flat in ISO
    (5y session 2), which argues for digital there too (inferred).
  - Low ISO: b ratio 1.04-1.08 (ADC noise dominates); a ratio 1.18-1.20 there is untrusted (texture).
  - Corrects 5w ("both +13 %").
- Our noise-correlation numbers are biased by the sigma-6 detrend: lag-1 about -0.007, lag-2 about -0.003, (2,2)
  about -0.006 on white noise.
  - True lag-1 is about +0.033 at 51200 and +0.007-0.010 at 12800-25600 (D1 values plus 0.007).
  - The negative ring at radius 2 is the detrend.
  - Gemini's 5x5 kernel sums to 1.012 and gives lag-1 0.029 / lag-2 0.007 / PSD 0.849, not its stated numbers.
- Band Ladder octave-0 noise per white gain, relative to octave 1, on scene-2 defocused frames: 0.99 / 0.97 / 0.88 at
  12800 / 25600 / 51200.
  - With unit gains, octave 0 is floored on 100 of 100 frames at 51200 and 292-443 of about 670 at 25600; g0 x 0.88
    removes most of it.
  - Ranking gain at 25600 under 6 px (labels A): +0.02 to +0.04, 54 pairs. Labels B: 0.
- CRX quantiser (reconstruction kQ):
  - Plain rounding raises the variance (x 1.08 at sigma/Q 1); compression needs an encoder dead zone.
  - With w = 1.4: 0.50 / 0.75 / 0.79 / 0.89 at sigma/Q 0.4 / 0.75 / 1 / 2.5. Pixel domain, L0 only: 0.70 at pixel
    sd/Q 0.5.
  - Low-ISO park frames (100-1250) mix HL steps of about 5-36 DN inside one frame: no single Q per ISO. A per-tile
    correction needs the decoded QP map.
  - Only 2-D subband coefficients sit on the lattice. A 1-D row high-pass does not (comb 0.03 vs 0.97).
- Error budget at ISO >= 6400 on P (**human**, 367 pairs):
  - |du| < 0.5: share 0.174, accuracy 0.562, 0.076 of error.
  - Clear consensus pairs (|du| >= 0.5, tile vote outside 25-75 %): 0.907, n 172.
  - Split-vote pairs: 0.532, n 173.
  - The rest of Gemini's budget is unreproduced.

## 5y. Aperture A/B: the wide-aperture raw gain (eagle 2026-10-15; `notes/eagle/2026-10-15-aperture-ab.md`)

Physical measurement, no labels. R5 Mark II, 395 cap-on dark frames, one session, EF 50 f/1.8 STM (ISO 6400,
mechanical) and RF 50 f/1.4L (ISO 12800 mechanical, 25600 and 51200 electronic), f/1.4-f/4.5 in thirds, 10-16 frames
per main cell. C-RAW except ISO 51200 lossless. Peripheral illumination correction OFF (menu tag 0x4016
`PeripheralLightingSetting`; see the tag note at the end of this section).
- b ratio to f/4 (image b_G, frame bootstrap CI about +-0.001):
  - 12800: f/1.4 1.188, 1.6 1.167, 1.8 1.135, 2 1.105, 2.2 1.074, 2.5 1.043, 2.8 1.029, 3.2 1.027, 3.5 1.021.
  - EF 6400 within 0.5 % of RF 12800 at every common f (f/1.8 1.130, f/2 1.105, f/2.8 1.029); f/4.5 1.001.
  - 25600: 0.96-0.98 of 12800 in ln; 51200 RAW: 0.81-0.83 (f/2 1.085, f/1.4 1.149).
- Smooth, no edge at f/2: flat at f/4 and slower, +2-3 % at f/2.8-3.5, then about +3 % in b per third stop.
- Follows the recorded f-number, not the lens (two 50 mm lenses; focal length not varied). Uniform over the frame
  (tile sd 0.2 %). Dark Strip ratio = image ratio within 0.3-0.8 %. Instant (first frame after a change carries it),
  no drift (revisits within 0.03 %, XYX contrasts within 0.0001 in ln).
- Per colour: R > G > B (12800 f/1.4: 1.232 / 1.188 / 1.161).
- ISO 51200 lossless: digital gain. The code-histogram comb sits at |5/g - round(5/g)| cycles per code with
  g = sqrt(b ratio) (fit u0 5.003, rms 0.0008, six f-numbers); g_comb^2 = b ratio within 0.15 %. Gemini's mixed
  analog model (5x) does not hold at 51200. At 6400-25600 (C-RAW, comb smeared) the digital nature is inferred.
- Predicted (not measured): a ratio = g = sqrt(b ratio): f/2 about 1.05, f/1.4 1.07-1.09. The ladder's lit a ratio at
  f/2 (1.075-1.082) is 1.7-2.4 % above that: open.
- Bug 2: key the pool on the exact f-number; only a needs it (b per frame from the strip, which carries the gain);
  fallback across f by sqrt(strip b ratio). A 2-bucket edge leaves up to +-3.5 % in a.
- Session 2 (R52_7689..8099, 411 cap-on frames, all C-RAW, 37-43 C, 1/160 s; RF 50 plus RF 70-200 at 183 mm):
  - f/2 ratio, electronic: 1.123 (ISO 100, strip), 1.110 (800, strip), 1.105 (6400), 1.105 (12800), 1.101 (25600).
    f/1.4: 1.179-1.219. Same in mechanical, EFC and electronic (within 0.005).
  - RF 70-200 at 183 mm, f/2.8 / f/4: 1.025-1.028 vs RF 50 1.028-1.029. The gain follows the f-number across focal
    lengths.
  - The ratio does not change with ISO from 100 to 12800, though the read-noise make-up changes from ADC to
    pre-amplifier. So the gain acts on the whole read chain, after the ADC: digital (inferred). The 5x low-ISO b ratio
    1.04-1.08 is contradicted.
  - Electronic shutter b is x 1.683 EFC (12800) and x 1.66 mechanical (25600; 70-200 at 12800 x 1.66). EFC equals
    mechanical (x 0.995). CONTRADICTS section 4 / 5w "EFC b +10 % over electronic". The ladder's electronic b agrees
    with this; its EFC (9663 at 12800 f/2) is 1.9x this session's EFC. Open: check the ladder EFC frames' tags.
  - Across sessions, f/4 b at 25600 electronic: 27139 vs 27142; 12800 EFC 4059 vs mechanical 4057 (session 1).
    Temperature 26-43 C has no effect at 1/160 s.
  - The ladder's f/2 ratio (1.117-1.133) stays 1.3-2.8 % above both interleaved sessions (1.101-1.105). Likely drift
    between the ladder groups.
  - At ISO <= 800, C-RAW suppresses image-area dark variance (ISO 100 image b_G 2.6 vs strip 21 DN^2). Use the strip.
- Session 3 (R52_8101..8190, lossless; comb index 3.6-13 vs C-RAW about 1.0; electronic, Single drive, RF 50):
  - Cap-on ISO 12800: b ratio f/1.4 1.186, f/2 1.104. The comb fundamentals are 0.3332 / 0.1968 / 0.1413 (f/1.4 / 2 /
    2.2), IDENTICAL to 51200; u0 = 4 (not 5). g_comb^2 = b ratio within 0.4 %. Digital gain at 12800 shown. Inferred
    form: g = U / (U - delta_N), delta_N fixed per f-number, U = 4 (12800) or 5 (51200).
  - Lit flat, ISO 6400, frame-pair photon transfer (row-normalised difference, 128-px tiles; synthetic check -0.2 %).
    a ratio to f/4 at m about 1000-1150 DN: f/2 1.044-1.049 (6 vs 4 pairs, CI +-0.002, method spread 0.5 %), f/2.8
    1.014 (3 pairs), f/1.4 1.075 (8 pairs, the field there is unflat: corner/centre 0.33). Predicted sqrt(b ratio):
    1.051 / 1.014 / 1.090. The f/2 kill window 1.035-1.066 is passed. The runtime Frame Noise own a gives 1.047 / 1.015
    / 1.073 on the same frames.
  - a rises about 2 % per doubling of m within one f-number (cause open). Compare a at matched m.
  - (Drive-mode inference here was REFUTED by session 4; see below.)
  - The ladder's high f/2 b ratio comes from mixed compression (lossless f/2 vs C-RAW f/4; lossless b +1.6-2.3 %).
    Like with like: 1.109 (12800), 1.101 (25600), equal to sessions 1-2.
  - Teleconverter (ladder, 70-200 + 2x): recorded f/5.6 (physical f/2.8) vs f/11, b 7867 vs 7912 (12800), 31160 vs
    31202 (25600). The gain follows the recorded effective f-number.
- Lens-correction tags: `PeripheralIlluminationCorr` (0x4018 `LightingOpt` index 1) reads On on every R5 Mark II file
  sampled and Off on an R1 that has `PeripheralLightingSetting` On, so it is not the menu value (meaning unverified).
  The menu value is `PeripheralLightingSetting` (0x4016 index 5). It was Off in both sessions; the user confirms Off on
  every shoot.
- Aperture tags (sessions 1-3, 896 frames):
  - Exif FNumber is the rounded third stop. Canon TargetAperture is the exact third. Exif ApertureValue is 1/8-stop
    rounded. Canon FNumber is a 1/8-stop code (RF and EF encode three thirds differently).
  - CanonCustom ApertureRange elements 3-4 collapse to the actual ring position when the lens ring sets the aperture
    (inferred). Only session 3 set 2 was ring-set. Steps are 0.0577 in exiftool's units; the decoding is unverified.
  - b vs a cubic in Av per tag, RMS ln residual (825 cap-on frames): Exif FNumber 0.0053, ApertureValue 0.0051,
    TargetAperture 0.0047, Canon FNumber 0.0046; categorical floor 0.0024. In camera-set frames no tag carries more
    than the stop.
  - Ring-set f/2 (lossless comb): ring positions 1.8589 / 1.8965 / 1.9348 give g 1.0547 / 1.0518 / 1.0488; camera
    f/2 1.0518. The gain follows the actual aperture: about +-0.6 % in b (+-0.3 % in a) inside one stop.
  - Bug 2: key on the rounded third stop (Exif FNumber or TargetAperture). Finer keys only split pools.
- Session 4 (R52_8191..8231, lossless, cap-on, 12800, f/4, 1/200 s, DPRAW Off):
  - EFC Continuous Low / EFC Single image b 0.9991 [0.9989, 1.0006] (n 15 / 5). Mechanical Continuous / EFC
    Continuous 1.0026. Mechanical Single (n 1) inside the continuous range. Electronic / EFC 1.684.
  - The drive mode does not change b. The drive-mode explanation is KILLED.
  - The cause of the ladder EFC b is Dual Pixel RAW: every ladder EFC frame in the f/2-f/2.8 comparisons has
    `DualPixelRaw` On (186 of 220 ladder EFC frames); all 3401 ladder electronic frames are Off. DPRAW EFC b is about
    x 1.88 non-DPRAW EFC at 12800-25600 (two sub-pixel reads, inferred). The pool key needs `DualPixelRaw`, not the
    drive mode.
- Session 5 (R52_8232..8277, lit lamp flat, lossless, 6400 electronic): no clipping (max 5692), centre 260-2500 DN.
  m-matched a ratio: f/1.4 1.079-1.083 (6 vs 3 pairs), f/2 1.037, f/2.8 1.009. With session 3, the a step is 0-1.4 %
  below sqrt(b ratio) (ln ratio 0.8-1.0 of g); the method spread is about 1 %. a rises +2.8 % per doubling of m: compare
  a only at matched m. Electronic speeds of 1/16000-1/32000 are not proportional to their nominal values (x 5.1 for
  1/32000 to 1/8000).
- Session 6 (R52_8278..8328, lossless, ISO 25600, RF 50):
  - Cap-on comb at f/1.4: 0.3329 (electronic and mechanical), the same delta as 6400-51200. Image b ratio f/1.4 / f/4:
    1.1777 electronic, 1.1820 mechanical (CI +-0.0005). Pure gain then needs U = 4.24 / 4.15: the integer-U-per-ISO
    form fails. Alternative (inferred): fixed g = 4 / (4 - delta) at every ISO plus a post-gain share of b of 2 %
    (12800), 4-6 % (25600), 21 % (51200). Decider: lit a ratio at 51200 (1.071 vs 1.091).
  - Electronic / mechanical image b 1.66 at 25600 lossless. Image / strip b 0.894 mechanical, 0.866 electronic.
  - DPRAW On / Off, ISO 25600 mechanical lossless, same lamp: cap-on image b x 1.959 (strip x 1.90; image/strip 0.921
    On vs 0.894 Off). Pair a with measured b, m-matched: f/4 x 1.038 (m 1660; slope estimate x 1.060), f/1.4 x 1.03
    (m 540-580). The aperture gain acts under DPRAW (strip ratio 1.174). The pool key needs DPRAW for a as well as b.
  - a(m) at f/4: +3.7 % per doubling DPRAW Off (m 540-1660), +1.3 % On (1110-1660).
  - f/1.4 / f/4 a ratio: 1.078 DPRAW On (m 1100), 1.098 Off (m 540) vs g 1.087-1.091. The a step is not yet stable
    across sessions (0.8-1.1 of g in ln).
  - ISO 51200 lit flat (R52_8343..8349, mechanical, lossless, f/1.4 1/6400 x 3 vs f/4 1/800 x 4): comb 0.333;
    strip b ratio 1.161; m-matched a ratio 1.091 pooled (G1 1.084, G2 1.099; m 1140; b factor 0.85-0.95 moves it
    +-0.002). U = 5 (1.071) refuted; fixed g = 4 / (4 - delta) at every ISO holds, and the high-ISO b ratio shortfall is
    read variance outside the aperture gain (15 % at 51200 mechanical). a ratio exceeds sqrt(b ratio) by 1.2 % at 51200.
- Open: source of the post-gain read share; why DPRAW raises a by 3-4 %; a at f/1.4 on a flatter field; the a vs m rise; the signal-dependent
  comb near 0.12 cycles per code; other bodies.

## 5z. Gemini round 4, checks (eagle 2026-10-15; `notes/eagle/2026-10-15-gemini-high-iso-review-4.md`)

- Label-free tile concordance C(k, l) = max(share of tiles r_k > r_l, share r_l > r_k), P >= 6400 (**human**, 367
  pairs, 15 bursts), C >= 0.75 consensus, |du| >= 0.5 clear; whole crop / tile median:
  - clear & consensus n 161: 0.901 / 0.913; clear & split n 142: 0.592 / 0.669; close & consensus n 19: 0.789 /
    0.789; close & split n 45: 0.467 / 0.567.
  - Tile median gain: split pairs +0.083 [+0.031, +0.134]; clear & consensus +0.012 [+0.000, +0.039].
  - Net gain 17.5 of 367 pairs; bursts with 11 and 16 informative tiles carry 10 of it. Bursts with 0-3 informative
    tiles (four at 12800, 72 pairs) carry 1.5.
  - Gemini's table (255 / 48 / 55 / 9) did not reproduce.
- 51200 noise kernel (Gemini, 3x3, c_x 0.0152, c_y 0.0146, d 0.0090): true lag-1 0.034 / 0.033, diagonal 0.020;
  detrended moments match D1 (reproduced). It predicts detrended lag-2 -0.007; D1 reads -0.004 (x) / -0.001 (y), so
  there is positive lag-2 correlation beyond 3x3, stronger vertically.
- Dark Strip lag-1 anisotropy (y about 0.013-0.022, x about 0) is in R5 Mark II C-RAW strips at 6400-25600, weak in
  the ISO 5000 lossless strip, absent in the R1 51200 lossless strip. Read chain vs C-RAW coding: open.
- LeGall 5/3, per-pixel variance from unit iid errors in one band (synthesis gain): L0 HL / LH 0.27, HH 0.13 (=
  (0.71875 / 2)(1.5 / 2) and (0.71875 / 2)^2); L1 0.16 / 0.05; L2 0.135 / 0.040; LL3 0.43. sum_b g_b Var(c_b) = 1.27
  on white noise (biorthogonal: subbands correlated). A per-tile C-RAW variance correction needs a Monte Carlo table,
  not a sum of band variances.
- Aperture comb mechanism (synthetic, our comb statistic): y = round(g x) on 14-bit codes gives 0.082 (12800 f/1.4),
  measured 0.333: contradicted. y = round(round(g x_U) / U), gain at 1/U-code precision, gives 0.326 (U 4) / 0.336
  (U 5 at 51200 g): matches. U = 4 at 6400 as well (session 3 set 2 comb = 12800 values); Gemini's U = 2 prediction
  refuted.
- a(m) rise is not PRNU: the pair method cancels fixed pattern.
- Electronic shutter: the original R5 spec has 12-bit A/D in electronic shutter (second-hand); bit depth alone adds
  about 1.3 DN^2, not the 2700 DN^2 seen at 12800. R5 Mark II electronic bit depth: unsourced.
- numpy `np.round` rounds half to even: with exactly rational gains it fakes a 0.5 cycles-per-code comb. Use
  floor(x + 0.5) in comb simulations.

## 5aa. Gemini round 5, checks (eagle 2026-10-15; `notes/eagle/2026-10-15-gemini-high-iso-review-5.md`)

- Pooling, P >= 6400 (**human**, 367 pairs, 15 bursts), all / split / consensus: full 0.722 / 0.561 / 0.889; tile
  median 0.770 / 0.644 / 0.900; top8 (mean of the frame's 8 largest burst-relative r) 0.794 / 0.676 / 0.917; Rule 2
  (full if H > 0.65 or C >= 0.75, else top8; H = top-4 share of max(T, 0)) 0.781 / 0.676 / 0.889. Burst bootstrap
  minus full: tmed +0.048 [+0.019, +0.081], top8 +0.072 [+0.014, +0.166], Rule 2 +0.059 [+0.004, +0.158]. P is the
  discovery set.
- Same readings on the ladders (**physical, agent-made**, labels A, 12800-25600, both |c| < 10, 446 pairs), zone 576
  / 288: full 0.901 / 0.868, tmed 0.726 / 0.682, top8 0.854 / 0.857, Rule 2 0.899 / 0.874. Near-focus C median
  0.47-0.50 (flat tiles tie), C < 0.75 in 74-83 %; Gemini's "C = 0.625 always" is false (5-9 %).
- Octave noise shape at 51200: Gemini's true ACF (lag-1 0.034 / 0.033, diagonal 0.020, lag-2 x 0.0036, y 0.0071,
  (2,2) 0.0016) gives octave gain / white 0.983, 1.117, 1.201, 1.230, 1.238 (octaves 0-4); pure-noise R10 =
  (E1 / E0) / (g1 / g0) predicted 1.137, measured 1.140-1.146 on |c| > 40 ladder frames (n 104). At 6400-25600
  pure-noise R10 is 1.024-1.037 (p90 1.07-1.20). Mild defocus (|c| 10-20) R10: 2.1-2.4 (6400), 1.4-1.5 (12800),
  1.19-1.25 (25600), 1.17-1.19 (51200). A residual-signal cut needs a per-ISO noise reference.
- Comb: g = 12/11 gives 0.333 cycles per code for U = 4, 8 and 16; the comb fixes g, not U.
- R5 Mark II 51200 / 25600, f/4 mechanical lossless: strip b x 3.68 (G1 and G2; n 4 / 15). a about x 1.84-1.89 (a at
  different m). A pure x2 push gives 4.00; the step is about 1.9 (inference).
- Post-gain read variance s b (sizes): about 100 DN^2 (12800 mech.), 700 (25600 mech.), 1800 (25600 el.), 9000
  (51200 mech.), 20000 (51200 el.). It grows x 7 and x 13 per stop, faster than b; rounding, dither or a filter cannot
  supply it. Source open.
- ISO 51200 lossless ladder noise: b 115657 DN^2, a 132.5 (D4); b is 42 % of the variance at m 1191.
- Electronic 25600 lossless frames have the same comb as mechanical (0.245 / 0.312) and no 0.25-cycle peak: not
  12-bit codes stored x 4 (inferred from the comb; residue count not done).
- Dark Strip vertical lag-2 (y2 0.006-0.012) appears only in C-RAW strips; lossless strips (R5 Mark II 5000, R1
  51200) do not show it.
- Series 1 (ISO 6400, f/4, mechanical, lossless, 1/4000-1/250 s, 13 third stops, m 252-3472 DN): fast mechanical
  speeds give more exposure than nominal (per-third ratio 1.22-1.245 at 1/4000-1/1600, 1.25-1.26 at 1/1250-1/250).
  m = c (t + t0)^gamma fits best at gamma 1.010-1.015, t0 55-59 us; gamma 1.042 refuted (chi2 2227 vs 52). a rises
  +1.4 % per doubling (17.01 at m 237 to 17.82 at m 2857, image b = strip x 0.90), same at a fixed tile; texture
  term has the wrong sign, so scene residue is not the cause. Do not use nominal mechanical times below 1/1250 s as
  exact exposure ratios.
- Series 2 (ISO 6400, f/4, mechanical, 1/4-1/40 s, 11 third stops, m 176-1867 DN, longest first): gamma 1.009
  [1.006, 1.013] against exact third-stop times; 0.006 per 3 DN of dark offset (offset about 0 +- 1 DN at 6400
  mechanical, from another session). Lamp drift not excluded (both series ran longest first). a +1.6 % per doubling
  (16.77 at m 185 to 17.68 at m 1803), the same at a fixed tile. A response with gamma 1.009 gives only +0.6 %, so
  non-linearity explains at most about 40 % of the a rise. Strip b rises 2.6 % from 1/40 to 1/4 s.
- Series 3-4 + cap-on (R52_8434..8502; up then down sweep, 1/40-1/4 s): lamp drift separated, gamma 1.0135 +-
  0.0011 (linear drift; 1.014 +- 0.005 quadratic); dark offset of the image -1.0 to +0.6 DN (negligible). The mean
  response is slightly superlinear (or the slow mechanical times deviate by about 3 % over 1/40-1/4 s; not
  separated). gamma 1.0135 explains +0.9 % of the +1.7-1.9 % per doubling rise of a; the rest has no known cause.
  Raw files: SSD folder `2026-October-15-linearity` (R52_8350..8502).
- Scope: Dual Pixel RAW physics dropped by the user (2026-10-15). Keep DPRAW in the noise pool key only.
- Unsourced Gemini physics, untested: DPRAW conversion gain +3.8 % from FD overlap capacitance (its own shared-FD
  architecture predicts b x 1.0, not 1.96); electronic shutter as a 3/5 CDS window; a superlinear ADC ramp (gamma
  1.042) for the a(m) rise; a horizontal DIGIC filter for x1 > y1; absorption depth for R > G > B.

## 5ab. Gemini session commits 5a2999f..566384a, checks (eagle 2026-10-17; `notes/eagle/2026-10-17-gemini-review.md`)

- Input-referred read noise sigma_e = sqrt(b_G strip) / a (frame), 80 frames (validation/main 2 per burst + body-samples):
  R5 Mark II 14.3-14.4 e- (ISO 160), 9.6-10.8 (250-640), 4.7-6.2 (800-1250), 2.6-3.1 (1600-12800); R1 1.46-1.73
  (12800-102400); R5 1.65-2.28 (800-51200). R5 ISO 12800: b 4037 / 4381 / 8838 DN^2 on three frames (2.2x at one ISO).
- So b = (2.65 a)^2 (Gemini `framenoise.fallback_read_variance`) fits the strip only on the R5 Mark II at ISO >= 6400
  (ratio 0.99-1.02); 0.04-0.32 below ISO 1600, 0.69-0.89 at 1600-5000; R1 9.2-10.3 (with a = ISO x 2.625/1000) or
  2.4-3.3 (frame a). `DEFAULT_SLOPE_FACTOR` 1.05/400 is the R5 Mark II slope (R1 1.26-1.55 per kISO).
- Dark Strip found on 80 of 80 CR3 frames (R5 II and R5 (8, 248) / (8, 120), R1 (8, 118)); `ob` None never fires on CR3.
  Missing `raw_bg` comes from rows that skipped `rawgate.add_to_row`; `framenoise.measure_file` is the per-file fix.
- Weak-edge badge (**human**, 854 set, 833 rows, shrink-k1 RAW Box `fa_tile75`, AUC 0.853): t <= 0.16 flags 17.5 %,
  P(soft | flag) 0.97, soft recall 0.44; 0.35 flags 98.9 % (P(soft) = base 0.39); 0.14: 8.4 %, 1.00; 0.18: 27.4 %, 0.86.
  ISO >= 6400 (184 rows): 0.16 flags 4.3 %, P(soft) 1.00. RAW-Box fa_tile75 mean 0.211 (JPEG-box era 0.249).
- merged11 with every input at its median: p 0.64 (Ln 0), 0.73 (1), 0.77 (1.5), 0.82 (Ln hi 2.09); fa_tile75 weight
  1.33 - 0.67 Ln is about 0 at the ceiling. Median imputation puts a no-edge box in the middle level.
- ResFiLM-Nano (Gemini): trained on the user's high-ISO pair picks (**human**, 23 tripod focus sweeps, R5 Mark II, ISO
  6400-51200), 5-fold by series: pairs 0.928 vs Band Ladder 0.921 (n 1108, not significant), top pick 0.943 vs 0.918
  (159 events). Same pick set as the Band Ladder weight fit: no held-out human pairs for the combination. Verdict:
  out of the score until a joint leave-one-series-out test passes.

## 5ac. Sky-dominated AF boxes and the No-Edge Rule (eagle 2026-10-17; `notes/eagle/2026-10-17-noedge-sky-box.md`)

- Burst R52_0001-0024 (101EOSR5 card, R5 Mark II, ISO 640-1250, flying bird on sky). Current main c6dfdcd replay equals
  the stale 00c0523 replay on every compared field. Runtime: 0022 sharp p 0.857 (box: blurred wing corner on sky,
  1/42 qualified tiles), 0023 likely 0.811 (tail tip, 2/42), 0012-0021 and 0024 unsure, 0001-0004 noedge, 0005-0011
  multi-point (no single box). User (**human**): "No-edge - bad", "only one image is rated". Crop readings are **agent**.
- Cause: lum_r2post is one Hann window over the whole box (`rawfeat.py:177`); on sky both band sums are noise and the
  log ratio is Cauchy-like. 0022: z_REF 1.32, z_B2 3.44, r2 +0.78, posterior +0.10, Fusion term +2.54 (logit 1.79). 0023
  term +1.92; 0013 +4.16. Pure-sky boxes 0001 / 0003 / 0004 read +0.17 / -0.11 / -0.01. fa_p, fa_tile75 (qualified
  tiles) and x_E (edge band) are not the cause. The wing quarter of 0022 alone reads -0.93.
- RAW Detail z is 1.94x too large (Hann cell correlation; derived 1 + 2(4/9) + 2(1/36) per axis, squared; checked: pure
  noise sd z 1.92-1.95 at 256 px, 1.60 at 1024 px; real sky shifted-RB null 1.9-2.4). Posterior variance about 3.8x too
  small. Pure noise: runtime posterior > -0.30 in 5 %, > -0.75 in 9-10 %.
- Fine-band G x RB cross on sky weakly positive (whole-box z_B2 +2.5..+4.1 on 4/4 sky boxes, r2 0.69-0.78 near the
  white-cross value log10 5.33 = 0.73); neighbour-photosite noise correlation |rho| <= 0.006 (unresolved). Cause open.
- CORRECTION (same day, **human** labels `notes/2026-10-17-burst-r52-0012-user-labels.md`): 12-14 soft, 15 close to
  sharp, 16 sharpest, 17 slightly less, 18-24 roughly equal below 16, 22 "quite sharp" on its AF box. The false-sharp
  premise was wrong; the fault is under-rating. The Content Map coverage rule is withdrawn (withholds 0022 and 5
  graded-sharp 854 frames; Content Map spike: tiling V1 -0.037 AUC, masked window V4 neutral on 854). On 0022 the RAW
  Detail is still noise (no fine bin detected); its sharp p is right by chance.
- Burst ordering vs the user's labels (47 ordered pairs): Fusion p 0.447; fa_p 0.957; fa_tile75 0.915; x_E 0.919;
  lum_r2post 0.189 (Spearman -0.56, soft-vs-rest AUC 0.00). RAW Edge Width s: 16 1.29, 17 1.47, 18-23 1.8-2.5, 13/14 8 px.
- Cause 1 (derived, checked numerically): lum_r2post and fa_p are fine-vs-coarse ratios that read the subject's spectrum.
  Same blur s 1.3 px: lum r2 -0.99 for a beta 2 (texture) scene, -1.55 for beta 3 (outline-dominated); beta 3 at s 0.8
  reads like beta 2 at s 1.3. This burst: fitted beta 3.35-4.0 (dark smooth bird on sky); es_c50 - es_n50 +0.003..+0.010,
  so fa_p 0.03-0.12 (854 soft median 0.078, sharp 0.413; fa_p = logistic(-0.766 + 122.1 c50 - 127.6 n50 - 0.819 ob)).
- Cause 2: on the 854 absolute scale (x_E medians sharp 1.13 px, slight 1.42, soft 1.87; fa_tile75 0.226 / 0.187 /
  0.144) 16-17 sit between sharp and slight, 18-24 between slight and soft (RF 2x extender at f/5.6, inferred). User
  labels are within-burst; the standing rule is sensor-anchored: a user decision.
- Not causes: KAPPA (z_REF 114-4304 on 15-24; 854 -0.001), slope source, ISO below the fit rows (Ln clipped, -0.09).
- Fix tests (854 LOBO, **human**, paired vs the shipped form refit): no lum_r2post: AUC -0.011 [-0.023, -0.001], ISO >=
  6400 pair acc -0.046 [-0.066, -0.009], burst order 0.979: KILLED. z_REF/KAPPA < 5 gate: 0 of 835 rows gated (free on
  854), burst order 0.787, but picks (**human**, 1,108 pairs) 0.500 to 0.455 (-0.045 [-0.089, +0.003]; Ln <= 1 variant
  -0.010 [-0.023, -0.001]): KILLED. Open: scene-normalised RAW Detail (fit beta on low bins, blur from the fine-bin
  deficit; prototype `notes/eagle/proto/2026-10-17-spectral-slope-blur.py`, joint fit weakly identified) and a Fusion
  refit with fa_p's role reduced.

## 5ad. C3 fit from pair data only (eagle 2026-10-17, design; `notes/eagle/2026-10-17-c3-pairfit-design.md`)

- Within-burst pairs identify only within-burst-varying weights (up to scale): not the bias, not w_N Ln, not any
  scene-constant offset. C2's scene normalisation is a scene-constant correction, so pair accuracy cannot see it; test it
  by the between-burst offset sd omega of a calibration stage (synthetic, proto `2026-10-17-c3-pairfit.py`: raw vs
  normalised detail got within-burst weights +1.01 / +0.89, omega 0.40 / 0.00 log2).
- Absolute anchor = sharpest frame of a through-focus stack (lens/sensor floor at that aperture). Field bursts with soft
  bases bias the intercept lenient (synthetic: -0.20 log2; stacks +0.09). Airy not used (D0 does not track it, 5n).
- Plan: stage A pairwise Davidson logistic on feature differences (RGD + Band Ladder terms as fixed offsets, ridge centred
  at 0, leave one group out; group = P burst or stack scene); stage B on floor-anchored stacks u = mu + b eta + g Ln +
  delta + eps; p = sigmoid(k (log2 L1 - u_hat)), k = pi / (sqrt 3 sigma_pred). Cuts 0.82 / 0.45 kept; L1 default 3.0 px.
- L1 without the 854 grades (**human** near-miss grades only, R1 limit model, probit s 0): 3.23 px [2.79, 3.69], 60
  frames, 7 bursts (all 90 R1 rows: 3.03; 854 rows alone 2.81 [2.38, 5.03]). L2 not refittable (3 soft grades left).
- High-ISO pick series (state4, 23 x 30 frames) cycle ISO 12800 / 25600 / 51200 / 6400 in file order: about 6 scenes
  (inferred); scene, not series, is the bootstrap unit.
- C2 v needs the Hann factor 1.94^2 = 3.76 (5ac); C2 prior from the unlabelled field pool (EB: MAD spread minus median
  v); beta bins chosen label-free on stacks (pinned share < 5 %, smallest within-stack sd). Derived: at D 4 px bin 2 loses
  0.044 log10 power against bin 1, beta +0.2.
- Stacks needed: about 10+ independent scenes per noise region for the intercept (SE omega / sqrt n <= 0.14 log2); H
  covers only ISO >= 6400. Ask: 12 minimum, 20 target new scenes, half <= ISO 1250, half 1600-5000, a third
  outline-dominated.
- Near-miss grades of 2026-10-12 (**human**) allowed by the user 2026-10-17 for limits/checks.
- Interim (card-2026-10-17 set, **human** picks, 6 stacks, 2 scenes, 136 decided frame pairs, single-frame scores, C arms =
  854-fit spike weights): judged crop V0 0.684 [0.598, 0.735], C3 0.875, C3 - V0 +0.191 [+0.116, +0.247] (burst
  bootstrap); AF box V0 0.684, C3 0.838, +0.154 [+0.067, +0.257]. V0 called far-defocused ISO 25600 f/16 frames Sharp
  (D 23-53 px, p 0.84-0.95; 3 on crop, 1 on AF box); C3 none. Pair fit: all 6 cross focus; D0 1.2-1.8 px even at f/16
  (Airy 4.9 px). Sharp end coarse (1-2 frames < 3 px per stack). beta rises with defocus to the clip from about D 10 px
  (blur reaches bins 1-2); near focus bins 1-2 3.5-4.2 (sky outline) / 2.5-2.7 (tree); bins 0-1 pinned at 5 on b119.
  Set holds 11 scenes, one lens (400 mm).

## 5ae. Where Band Ladder loses to the owner, and what beats it (eagle 2026-10-17; prototypes in `resfilm/notes/eagle/`)

All labels **human** (the owner's pair picks); detector masks are an agent tool, not labels. Data: set H export (22 series),
set C v1 export, and export v2 `nn-train-export-c2` (C rerated in the 6-answer mode + P, 50 series). Decided frame pairs.
- Data faults in the pooled ResFiLM run of 2026-10-17 (`resfilm/train/pool.py`):
  - H scene rule n // 4 is wrong. Contact sheet of the crops: s00-02 flowers, s03-06 fabric, s07-10 plant, s11-14 white
    toy, s15-18 "Perfor" text, s19-22 "HOGY VA" text; the right rule is (n + 1) // 4. n // 4 puts s03, s07, s11, s15, s19 in
    the previous scene's fold (leak for any trained model; BL itself is unaffected).
  - The owner-excluded two-subject bursts b557, b558, b560, b576, b586 were kept. They hold 16 of the 16 BL errors in
    "C-gap ISO 1600-5000" (b557 5/6, b558 5/6, b586 6/6). Without them BL is 1.000 there (27 rows) and 0.980 on all v1 gap
    rows (99). The "BL weak at ISO 1600-5000 gap rows, 0.667" result is an artefact.
  - bl_x of features.csv differs from bl_calc on H series 1, 2, 6 (up to 6.07; 163 of 672 frames > 0.01); bl_calc on the
    rated crop is the consistent reading.
- BL on H + C2 (1,447 rows, 24 pair scenes): 0.922 [0.906, 0.935]. H 0.921 (1,108), C-classic 0.917 (96, 2 scenes),
  C/P range pairs 1.000 (123), C/P sharp pairs 0.857 [0.807, 0.911] (119 rows, 16 scenes). On H, accuracy by BL gap: |dBL|
  < 0.5 0.562 (89 rows), < 1 0.694 (193), all 0.921. Owner repeat conflicts on H: 15 of 112 repeated pairs.
- Single octaves on H: octave 4 (sigma 4-8 px) alone 0.931, octave 3 0.916, BL 0.921; on the sharp pairs octave 2 (1-2 px)
  alone 0.874 vs 0.857, octave 5 0.622.
- Visual cause tally (agent look at 18 BL error pairs, the largest BL gaps: 12 H, 6 C2): focal plane moving across a deep
  subject (toy top vs bottom, plant dots vs background; the owner picks one part) 4; bird vs a twig or branch at another
  depth (BL picks the frame with the sharp twig on sky) 3; decisive thin detail outside BL's central 144 px zone (leaf in a
  corner, hairs at the crop edge) 3; hard-disc defocus rim (bokeh-ring texture on one side of focus, H15/H16 text; the
  owner picks the smooth-blur frame) 3, all in the top 6 H errors; pure noise at ISO 51200 or near-identical frames 5.
- Region-Balanced BL (RB: mean over tiles of the per-tile BL sum, tile noise floor from a white-noise simulation; prototype
  `2026-10-17-region-balanced-bl.py`): synthetic twig-plus-subject scene, BL picks the twig frame 6/6, RB 48 px the subject
  frame 6/6, RB 80 / 112 px 1/6 / 3/6. Real, no fit: H +0.011..+0.014 (CI > 0), sharp pairs -0.034 [-0.059, 0.000], ISO <
  1600 -0.024..-0.032. BL + RB, two weights, nested LOSO (112 px tiles chosen in all folds, RB share 0.65): pooled +0.011
  [+0.000, +0.025], H +0.014 [+0.004, +0.032], C-classic +0.010, sharp -0.008 [-0.035, +0.037], ISO < 1600 -0.016
  [-0.038, +0.016], ISO >= 6400 +0.015 [+0.005, +0.032]; shuffled labels -0.15..-0.22. Gains on H scenes H2, H3 (toy,
  +0.032), H5; none on the text scene H4.
  - Caveat found later: those RB numbers tiled the 240 px rated square with a 16 px margin (coarse octaves wrap round the
    circular FFT near the edge) on a 16 px cell grid (112 px tiles left a strip). Superseded by the exact tilings below.
- RB alone vs the BL + RB mixture on the old 240 px tilings (1,447 rows): RB alone at 48 / 64 / 80 / 112 px, pooled +0.003
  / +0.011 / +0.001 / +0.008, all CIs touching 0. Every size loses on the sharp pairs (-0.034..-0.042). Mixture minus RB112:
  sharp +0.025 [+0.000, +0.061], H +0.001. On that zone the BL term carried the sharp end.
- RB on exact tilings (2026-10-17; `beatbl_tiles.py`, `beatbl_tiles_eval.py`). The tiles divide the zone: Band Ladder zone
  Z144 (64 px margin, the runtime window) at 16-144 px, rated square Z240 at 30-240 px. Per-tile floor: sd = RELSD_CAL x
  144 / t (BL constants). Simulation (200 draws): gain = G_CAL within 0.5 %; relsd within 3 % for octaves 0-2; for octave 4
  the formula is high, simulated/formula 0.91 at 72 px and 0.65 at 16 px (a conservative floor).
  - **Z144, 72 px tiles (2 x 2), RB alone, no fit.** Nested tile choice picks 72 in 27/27 folds. Results:
    - pooled 0.937 vs 0.922, +0.015 [+0.007, +0.027];
    - H +0.014 [+0.004, +0.029];
    - C-classic +0.042 [+0.029, +0.071];
    - sharp pairs +0.017 [+0.000, +0.061] (119 rows), range pairs 1.000 (123 rows);
    - every ISO band +0.015..+0.016, CI lower ends >= 0.
  - All-data mixture at 72 px: w_BL -0.032, w_RB 2.023 (no ridge). RB share at lam 1 is 0.921, scene bootstrap [0.715,
    1.302]. So RB alone; no BL term is needed.
  - Smaller Z144 tiles (16-48 px): pooled +0.008..+0.010 (CI touches 0). C-classic -0.031..-0.042 at 16, 18, 24 and 48 px;
    at 16 px the CI is entirely below 0 (fails the kill rule). Range -0.024..-0.041.
  - Z240 tiles do worse than Z144 at every size (best: mixture at 30 px, +0.008 [+0.000, +0.016]). The wrap of the coarse
    octaves is the suspected cause, not verified.
  - Synthetic twig scene on Z144: tiles 18-48 pick the subject 6/6, 16 px 5/6, 72 px 0/6 (its top tiles hold twig and
    subject together).
  - Floor share at 72 px (octaves 0..4): ISO 100 0.17 / 0 / 0 / 0 / 0; ISO 25600 0.48 / 0.23 / 0.04 / 0 / 0; ISO 51200
    0.63 / 0.27 / 0.09 / 0 / 0.
  - Scale vs BL: offset -1.87 (ISO < 1600), -0.77 (1600-5000), +0.20 (>= 6400). Within-series sd ratio 0.925 (IQR
    0.83-1.00, 71 series), slope 0.95-0.97. bl_rel cancels the offset; the Fusion term is about 8 % weaker unless refitted.
  - Port spec: `resfilm/notes/eagle/2026-10-17-bl-rb-port-spec.md`. Reference and test vectors:
    `2026-10-17-bl-rb-reference.py`, parity with the evaluation 1.8e-15.
- Learned BL octave weights (pairwise logistic, ridge to BL direction, nested LOSO; `2026-10-17-learned-ladder.py`): pooled
  +0.000 [-0.008, +0.007], C-classic -0.031, sharp -0.008; all-data weights 1.23 / 0.46 / 0.02 / 2.55 / 0.73. KILLED.
- Subject-masked BL (YOLO11m-seg body mask per crop, 281 of 540 C2 frames; `2026-10-17-subject-masked-bl.py`): pooled
  -0.029 [-0.068, +0.004], sharp -0.059 [-0.154, 0.000], ISO < 1600 -0.088 [-0.168, -0.019]. The body interior is not what
  the owner judges. REFUTED in this form.
- Head-box / eye-zone BL (2026-10-17, `resfilm/notes/eagle/2026-10-17-headbox-bl.py`; boxes by subject.py + parts.py
  eye-pose-v0 run on the 480 px crops, an agent tool; HUMAN pair picks, H + C2, 1,447 rows, 24 pair scenes). BL terms
  at pixel resolution on the box, box noise gain and clamp from 32 white-noise draws (zone box reproduces bl_x to 0.02-0.05).
  - Coverage: own head box on 128 / 540 C2 frames and 1 / 672 H frames (false, pose model on a flower); series median box
    176 / 540 C2 frames, 0 H. On crops the detector often calls a cut-off dark crow "person" (no head), so coverage is a
    lower bound for a full-frame runtime.
  - Birds: agent tally of the C2 contact sheet: 30 of 50 series hold a bird (10 of 21 C2 scenes, 9 of 18 pair scenes); bird
    with twigs at another depth 15 series in only 2 scenes (b223-b228, b460-b468); H: no bird (0 of 6 scenes).
  - Standalone, fallback BL: own head box sharp C+P -0.067 [-0.109, -0.033], ISO < 1600 -0.072; series head box sharp
    -0.025 [-0.050, -0.006] (fixes 3, breaks 6 sharp rows; breaks mostly |dHB| < 0.2, i.e. noise in a smaller dark box);
    eye zone -0.034 [-0.085, +0.031]; head box 1.5x -0.034 [-0.082, 0.000]. KILLED (sharp CI upper end below 0).
  - Bird-vs-twig BL errors (agent visual tally of the 26 C2 BL error rows: 6 clear, 3 marginal; others: bird only 10,
    non-bird 7): series head box right on 3 / 6 and 3 / 3; BL, BL + RB and the mixtures 0 / 6.
  - Mixture BL + RB112 + (HB_series - BL), nested LOSO (head term chosen in 20 of 27 folds; weights / w_BL 1 : 1.68 : 1.27):
    pooled +0.011 [+0.000, +0.025], sharp C+P -0.008 [-0.035, +0.037] (same as BL + RB); paired against BL + RB the head
    term adds +0.008 [0.000, +0.021] on sharp rows, +0.001 pooled. Shuffled labels -0.19..-0.48. Passes the kill rule, no
    gain over BL + RB worth a runtime part model.
- Noise gains of the five BL octaves from a white-noise simulation match G_CAL to 0.3 % (checked).

## 5af. Weight refit on all pair sets (eagle 2026-10-18; `notes/eagle/2026-10-18-refit-design.md`, protos `2026-10-18-refit-pilot*.py`)

All **human** pair picks; content tags **agent**. Judged-crop scores by pairval/validate.py (`ps2|t21|merged11z|g15|rgd7`).
Sets: H 1108 decided pairs (6 scenes), C-full 128, C range 99 / sharp 96 (9 scenes), P 47, R = rate-2026-10 field pairs
(picks-5) 903 (43 bursts; frames on the offload SSD master `r52/r52-raws-offload/shoots/{park1,park30sep}`; GD W and BL W were
fitted on R, so logit_crop is in-sample there). Scene-cluster bootstrap, 2000 draws.
- Agreement (single readings): shipped logit_crop H 69.0, C-full 79.7, C+P sharp 86.3, R 74.8, all 74.1; BL (RB) H 93.7, C-full
  94.5, R **64.2** [59.6, 69.0], ISO < 1600 79.4; lum_r2post C-full **40.6**, outline-on-sky 45.5 (anti-informative on stacks);
  lum_z2_log10 best on R (77.2); es_n50 / x_E chance at ISO >= 6400 (51 / 55), es_n50 33.8 on noisy texture.
- Owner repeat agreement: H 41/42, C 117/120, P 10/11, R 47/61 (77 %): R is near the owner's own ceiling.
- R by pair difficulty (|du| from the R1 fit): every reading 53-60 % at |du| < 0.25 log2; BL 63-70 % at every |du|: BL's field
  loss is not a near-tie effect.
- No-fit fixes vs shipped: drop r2post all +9.2 [+2.8, +13.9] (H +20.0, C-full +14.8, R -2.3 [-4.2, -0.3]); unclip bl_term /
  x_rel and BL gate off +5.7 [+1.7, +8.4] (R -1.3 [-2.8, +0.1]). The bl_term clip alone costs H about 11 points.
- Pairwise refit, LOSO over all sets: F4 (5 z + Ln x z + x_rel + bl + Ln x bl + ln es_n50 + Ln x es, + base logit) +11.2
  [+4.3, +15.9]; H +22.7, C-full +13.3, held-out C+P +5.4 [-0.3, +10.8], R -0.6 [-3.0, +2.1], ISO < 1600 +0.8, C+P sharp -0.9
  [-6.6, +4.5]. Base-logit weight inside bursts 0.04. Per-ISO-band weights (F3) KILLED (R -2.4 [-4.7, -0.1], ISO < 1600 -3.1).
  Shuffled control 50.3. Centred-on-shipped ridge diverged (Newton without step control): no result.
- Absolute level: pairwise strengths do not place frames across bursts (R LOBO Spearman with pair-fit px: shipped 0.693
  [0.563, 0.800], pure F4 strength 0.361, two-part burst-median base + centred F4 0.652). Stacks: per-frame px too uncertain
  (H se median 3.7 log2; 31 H+C frames with se < 1). Shipped cut 0.82 on R: purity (D < 3 px) 0.870, reach 0.667 (275 frames).
- Follow-up 2026-10-18 (protos `2026-10-18-rawdetail-levels.py`, `2026-10-18-rb-vs-bl.py`, `2026-10-18-valset-afbox.py`):
  - RAW Detail terms: r2post = noise-shrunk log10 ratio of cross-spectral power 0.15-0.25 vs 0.05-0.10 cyc/sensor px
    (posterior to -1.5, sd 0.5); z2 = log10 detection SNR of the fine band against the noise model. z2 falls with noise for any
    frame, so at ISO >= 6400 it is a noise proxy that double-counts Ln. Level shares, validation set (697 frames, AF box, base
    logit, no labels): shipped sharp / likely / unsure 50.2 / 22.2 / 24.1 %; both RAW Detail terms neutral (z = 0) 35.0 / 53.2 /
    8.3; ISO >= 6400 unsure 34.1 % -> 1.0 % (z2 the most negative term of 58 of 104 unsure frames). Old cuts 0.67 / 0.34 alone:
    unsure 18.5 %; 39 of 168 unsure frames are unsure only by the cut raise. The RAW Detail terms widen p both ways (sharp
    share also falls without them): removing them needs a new intercept / cut calibration.
  - Pairs (human): no-fit drop both +10.0 [+3.4, +14.7] (R -1.6 [-3.5, +0.7]); F4 refit without both +11.4 [+4.5, +16.2],
    paired vs F4 without r2post +0.3 [-0.1, +0.6], R +0.0 [-0.6, +0.6]. RAW Detail adds nothing to the ranking once BL, GD,
    es and the box terms are in.
  - RB72 vs BL (bl1 zone), H + C2, 1447 pairs: RB +1.5 [+0.7, +2.7]; RB >= BL in every group, ISO band, tag and scene (largest:
    flat low-contrast H3 +5.2 [+1.9, +11.4]); BL + RB mixture (LOSO) vs RB -0.3 [-0.7, -0.1]. No field-burst (R) BL numbers.
- Round 3 (2026-10-18; `notes/eagle/2026-10-18-merged12-spec.md`, protos `lum-variants`, `merged12-fit`, `levels4`):
  - Lum keep-in-check variants (human pairs, LOSO): burst-relative -0.2 vs removed, Detail group clip k 0.5-1.5 -0.1..-0.2
    (unsure share at ISO >= 6400 still 27.5-33.8 %: the clip never binds), group with GD R -3.2 (CI < 0), r2post x tile75 0.0.
    z2 gate (z2 < 3 sigma): the owner's cannot-tell share on flagged pairs 10.0 % vs 10.8 %, refit 90.3 % / BL 91.6 % on them:
    the gate is wrong. RAW Detail removed.
  - merged12 stage B (u ~ Ln, C, abs z_fa_p, z_tile75, z_x_E, les; 283 R frames, LOBO): Spearman 0.672 vs shipped 0.701,
    paired -0.029 [-0.131, +0.055], s 0.752 log2; N AUC 0.778 vs 0.772 (48 frames). Pairs with a no-edge frame (795): merged12
    93.5 %, shipped 68.2 %.
  - Owner target shares 5/15/35/45 need relative bands 0 / 0.15 / 0.70 log2 over the burst best: below field ranking resolution
    (vs assumption labels from pair-fit u on R: exact 45 %, within one 86 %, sharp recall 18 %). Caps hypot(1.5/3/6, airy) with
    bands 0.25 / 0.75 / 1.5: validation 15.5 / 32.6 / 39.7 / 12.2 %. Body samples (R1 6.0 um, R5 4.4 um, 17 frames): no body
    pushed to soft. Running scoring from a worktree gave AF-box logits up to 6.8 off (library / decoder path).
  - Unsure candidates (proto `2026-10-18-unsure-rules.py`, human pairs): Edges-vs-Detail disagreement > 1 log2 px flags 2-9 %,
    flagged pairs ordered 95.0 % (cannot-tell 4.3 % vs 10.0 %); flat (noedge and gd_z <= 0) 92.9 %; noedge 93.5 % (795 pairs);
    overnoise 79.2 [53.1, 92.4] (101 pairs). All but overnoise over-flag (flagged frames are far-defocused, easy pairs).
    Unsure = errored only; the owner's cannot-tell answers (10 % of pairs) are the target for any future confusing rule.
- merged12 v2 (2026-10-18; spec section 9, proto `2026-10-18-merged12-v2.py`; human pairs and pair-fit u): v1 û with
  per-frame direct terms scrambles the burst order (full-fit H 69.5, R 70.0 vs C alone 93.2 / 74.1). Direct terms at their
  burst median (frames with a RAW reading): u = 1.4712 + 0.3353 Ln - 0.2599 C - 0.2674 med z_tile75 - 0.3878 med z_x_E,
  s 0.738, k 2.458 (four-median fit puts +1.02 on med les and moves b0 to 3.29: collinear on 37 bursts, dropped). LOBO
  Spearman 0.661 [0.546, 0.756] (v1 0.672, shipped 0.701), within-burst 0.75 (v1 0.65), between-burst 0.42 (v1 0.53); N AUC
  0.824 (48 frames). LOSO pairs (stage A and B refit per scene) equal C alone: all 85.5, H 92.0, C 92.9, P 97.9, R 74.3,
  vs shipped +11.5 [+4.4, +16.1]. Option B bands unchanged: R 25.9 / 42.8 / 19.2 / 12.1 %, sharp purity at D < 3 px 0.952
  [0.860, 1.000]; validation AF box (no GD / BL) very soft drops 12.2 -> 3.3 % because v2's within-burst û spread is the
  calibrated one (slope u on û within bursts 0.93).
- Data for later: `MAGPIE_RAWS/validation/` (40 bursts, ISO-stratified, held-out by its README); scene-matched ISO 100-1600
  ladders of the H scenes in `_scratch/pairs-hiiso-cands.csv`.

## 5ag. Disagreement review (eagle 2026-10-18; `notes/eagle/2026-10-18-disagreement-review.md`)

Picks are **human** (the owner's pair picks). Verdicts are **agent** (eagle, by eye on the 960x480 pair renders). The run is
`disagreements.py`, scores `ps2|t21|merged11z|g15|rgd7`, 244 cases. Reviewed: 201 cases (all 116 all-against, all of H, C, P and V,
and 31 R others).
- Verdicts: slip 9, close 119, blindspot 49, content 24.
  - All-against cases: close 89 of 116. 82 of the 116 have no algorithm confident: these are near-ties, not blind spots.
  - Slips are all at ISO >= 6400. Content cases are all R.
  - Band Ladder's confident misses are R only (9 blindspot, 13 close, 13 content).
  - Fusion's H misses: 25 blindspot, 18 close.
- Blind-spot patterns, with the merged12 stage-A agreement on them (in-sample):
  - RAW Detail drags Fusion at ISO >= 6400 (H, 19 cases): the lum terms push against the owner in 19 of 19, and dropping them
    alone flips 9. merged12 agrees in 17 of 19.
  - Moving clutter in the crop (R trunk burst 9045, straws and feathers): BL reads the frame-varying content. merged12 agrees in
    0 of 7.
  - Another depth layer or an occluder in the crop (twigs beside a head, web threads in front of letters, a corner leaf, an
    out-of-focus leaf): merged12 agrees in 3 of 11.
  - Axial CA near focus (H screen letters): GD prefers the green-sharp, yellow-fringed side, the owner the crisp blue-fringed side.
    merged12 agrees in 2 of 6. The mechanism is inferred.
  - Display pixel grid surviving defocus (a GD line spectrum): merged12 agrees in 4 of 4.
- Data: burst `101EOSR5/R52_0337+12` "head" crop shows no subject in any frame (misplaced box). The owner's picks on
  `101EOSR5/R52_1652+12` (5 pairs, always the later frame) look wrong to the eye and to every reading: re-ask.
- Proposed, untested: a Content Stability tile mask for the burst terms; mask-weighted tiles; per-plane (R, B) detail; a
  lapse-rate pair likelihood (eps from test-retest: about 0.02 for H and C, 0.2 for R).

## 5ah. RAW Noise rb_sn vs black-strip Ln (eagle 2026-10-18; `notes/eagle/2026-10-18-rawnoise-blackstrip.md`, protos `2026-10-18-blackstrip-*.py`)

Picks **human**; stage-B target u = pair-fit blur (**human**-derived).
- rb_sn (sharplib noise_sigma: median sd(Y - G1 Y)/0.62 of the flattest quarter of 16 px blocks of the Scoring-Tone grey)
  is NOT texture-contaminated on burst R52_9494..9510 (ISO 640/800). The flat-field prediction at the used blocks' grey
  is 0.64-1.21x the measured value. It moves 2.0-2.1 stops inside the burst because the AF box moves (192-1941 px) between
  a black starling (m_G 47-108 DN) and bird + sky (371-554 DN). tone_m puts the box median at 0.18, so a dark box is
  amplified, and the flattest blocks sit in shadow (sRGB slope 3.3-4.8x mid grey) or on sky (0.4x).
- sn_pred (the runtime chain on a flat synthetic mosaic at the box's per-plane median, var a m + b_strip) reproduces rb_sn
  within -0.21..+0.53 log2: noise at the box's own signal is content (exposure) dependent too. sn_ref (same quantity at
  m_ref = 0.0826 (white - black), K 30.33) is flat in the burst (0.04-0.05 stop) and monotone in ISO (log-log slope about
  0.5); rb_sn / sn_pred are non-monotone in ISO across shoots.
- Pairs (validate.py rules, burst bootstrap), paired vs merged12b:
  - crops, 2382 pairs: sn_pred +0.1, burst medians +0.0, sn_ref -0.0 [-0.4, +0.4], no noise -0.7 [-1.3, +0.0];
  - AF box (no GD/BL), 1274 pairs: sn_pred +1.0 [+0.0, +2.2] (R +1.5 [+0.2, +3.1]), sn_ref +0.3, no noise -1.7; at ISO
    >= 6400 no noise is -7.2 [-14.7, -0.5].
  Crop Ln barely moves in a burst (median sd <= 0.056).
- Stage-B LOBO Spearman (283 R rows): rb_sn 0.661, sn_ref 0.658 (b_Ln 0.457), no noise 0.618. Ln carries the
  between-burst level and the interactions, not the within-burst order.
- Recommendation: replace Ln's input by sn_ref with its own s0/lo/hi and a stage-B refit; do not drop the term.

## 5ai. Stack refit against a geometric blur target (eagle 2026-10-18; `notes/eagle/2026-10-18-stack-refit.md`, protos `2026-10-18-stack-*.py`)

Picks **human**. Level words on stack 9641-9670 (9655/56 sharp, 54 likely, 53/57/58+ soft or worse) are **human**.
u_geo (fitted from picks + anchors + sweep geometry) is **human**-derived.
- Geometry D = hypot(A_side |i - x0|, hypot(airy, F)) per stack, anchors fix px. beta 12 (H), 24 (C). u_geo agrees 95.4 %
  (H) / 99.4 % (C) in-sample. Median A 2.9 px per step. Floor D0 1.40-1.55 px on 12 of 20 H stacks at f/5.6 (predicted
  hypot(airy 1.22, pixel 1.20) = 1.71). 8 H stacks D0 4-12 px. Fit stacks: 20 H + 6 C (b118-b122, b223), all ISO >= 2000.
  B0187-B0193 and stack0929 have no owner pairs.
- Stage A refit on u_geo loses pairs (H+C LOSO -2.2 [-3.7, -0.9], C -6.1). Absolute refits are unidentified: stacks span
  ISO >= 2000 only, and C is median-centred (a stack's median frame is defocused). Leaving one ISO band out explodes them;
  on the validation set they give 98.6-100 % very soft.
- The inverse calibration C = alpha_b + g u_geo near focus gives b_C = 1/g = -0.330 (shipped -0.260). M6 (merged12b with
  that b_C) has pairs +0.0 / +0.1 [+0.0, +0.3] and geometric-level exact 79.1 % vs 75.2 % (option B, no floor). With
  bands 0.5 / 1.25 / 2.0 it matches the owner's 6 level words; the likely/soft edge sits at du 1.21-1.26 (knife edge).
- The airy floor (merged12c) is wrong: stack sharp share 13.4 % vs geometric 6.9 %, exact 66.7 %. Under geometry the owner's
  likely frame is 4.1 px, so the caps need a physical absolute stage. merged12b u_hat is 3x below u_geo near focus on H
  (bias -1.67 log2).
- p = sigmoid(k (log2 3 - u_hat)) disagrees with the level (M6: 9654/57 p 0.68-0.71 at likely/soft). p_lvl =
  sigmoid(k min(d1 - du, log2 hypot(L1, airy) - u_hat)) gives 0.08-0.09 there and 0.58-0.65 on the sharp frames.
- Burst terms (GD + BL) swing the stack-crop logit by a median of 2.15 (p90 6.4, max 14.7).
- Recheck 2026-10-18 (owner viewer, shipped merged12, option B, stack 9640-9672, airy 1.22 px): levels 55/56 sharp, 54 likely,
  57 soft, 53/58 very soft match the owner's words; p (P(D < 3 px)) is 0.97-1.00 on all of them. A du floor on hypot(2^u_hat,
  airy) turns 53-57 sharp (4 frames vs the owner's 2): rejected, same failure as merged12c. Fix p (p_lvl), not du.
- p_lvl (merged12p, branch p-level) cross-stack check against u_geo (**human**-derived), 26 stacks (20 H, 6 C), 633 frames,
  cross-stack pairs |du_geo| >= 0.5, stack bootstrap: H+C agreement p 80.6 -> p_lvl 85.6, diff +4.9 [-1.0, +10.8]; C alone
  -8.6 [-23.9, +5.0] (6 stacks); AUC of the geometric Sharp level 0.915 -> 0.939, +0.024 [-0.031, +0.061]. No CI below 0.
- N AUC cannot be rerun: park1 / park30sep raws are on no mounted drive; only cam0929-card1-b9 resolves (one burst,
  where p_lvl ranks as p by construction).
- R-set file collision: R picks (made 2026-10-12/13, park1 100EOSR5/101EOSR5) resolve through the card root to frames shot
  2026-10-14/16 with the same names (EXIF dates checked on 8 of 10 card bursts). R pair numbers scored that way are invalid.
- Stack 9641-9670 in a scratch viewer (AF box): a 30- and a 33-frame folder give the same u_hat (9640 and 9671-72 split
  off as their own bursts). 9654 du 0.85 (soft) here, 0.70 (likely) in the owner's viewer: every u_hat differs 0.03-0.12,
  so the target or the burst-relative inputs differ. Median centring cancels in du. 9654 sits at the 0.75 knife edge.

## 5aj. Empty Target: the no-detail rule (eagle 2026-10-18; `notes/eagle/2026-10-18-no-detail-rule.md`, proto `2026-10-18-no-detail-rule.py`)

Picks **human**. Content descriptions are **agent**.
- Viewer burst 129 is R52_9823-9832 (card 100EOSR5). The viewer numbers are `burst.group` + 9 on the card heads; the
  cause was not checked. R5 II, 400 mm, f/6.3, 1/1000 s, ISO 100-160. The AF box is on empty sky (crow elsewhere).
  merged12n gives p 0.53-0.77, all likely (no-edge cap). The logit 0.63 = intercept 0.417 + Ln +0.232 (clipped low) +
  stand-ins +0.024 / -0.045: no measured reading. Band Ladder on cloud gives -0.24 / +0.61 on 9828 / 9829.
- Reading: G1 x G2 cross power, detrended, Tukey 0.25 window, fx = 0 and fy = 0 lines left out. Bands coarse
  [max(0.008, 1/side), 0.03), mid [0.03, 0.08), fine [0.08, 0.25] cycles per sensor px. Noise-only SD = kappa sigma^2
  sqrt(N_B) / N with kappa = sqrt(N sum w^4 / (sum w^2)^2): 1.944 for Hann, 1.16 for Tukey 0.25. Checked: null z sd
  0.92-1.11. The modulation lower bound is L = max_B sqrt(max(S_B - 3 SD, 0)) / m.
- Sky (320 boxes, ISO 100-25600): L <= 0.80 %. Low-ISO cloud is significant (z_coarse up to 468) but faint. Real targets
  (pairs H / C / P): judged crops min 0.88 % (1 of 869 under 1 %, ISO 51200), AF boxes min 1.23 % (288). The centre
  160 px of the crops withholds 4 of 869 at 1 %. A whole-band z fails on deep defocus (z_all 0.6-2.9 against z_coarse
  9-22 at ISO 51200). Hann loses edges at the box border: real AF-box min 0.57 % with Hann, 1.23 % with Tukey.
- Proposed C_MIN 1.0 %. Below it the frame is unrated and leaves the burst statistics. The margin is thin (1.25 x above
  the sky). Sky L grows with box area (0.48 / 0.65 / 0.80 % for 160 / 320x144 / 480 px).
- The No-Edge Rule cannot replace it: 346 of 575 judged H crops have no edge tile. The `pairs.content_reading` gate reads
  only above 0.06 cycles per px (blind to deep defocus) and runs only in Pair Rating.

## 5ak. Target ROI, burst terms on the ROI, absolute score (eagle 2026-10-19; `notes/eagle/2026-10-19-target-roi-score-spec.md`, protos `2026-10-19-*.py`)

Picks, N grades and the stack level words are **human**; u_geo is **human-derived**; main-shoot shares carry no labels.
- GD / BO per-frame ROI test (H+C+P, 1478 pairs, 68 bursts; Fusion with the variant's terms, other inputs on the judged crop;
  parity 93.5 = shipped). vs the registered judged 480 crop:
  - registered 240 px ROI -0.9 [-1.7, -0.1] (H -1.2; GD alone -4.5 on H);
  - per-frame drift +-24 px -1.5 [-2.5, -0.6], +-48 px -3.8 [-5.4, -2.3] (BO alone -6.0);
  - own unregistered AF box -1.8 [-5.0, +1.5];
  - reference forced to 1st / 2nd / 3rd frame -2.7 / -1.5 / -2.4 (CIs touch 0); reference change: within-burst Spearman 1.00;
  - no GD / BO -35.4.
  Rule: the burst terms read the reference ROI moved by the registration shift, never each frame's own ROI.
- Composition: trim a stack to frames within 1 log2 of focus and the best frame's shipped u_hat rises +1.73 log2 (median, 21
  stacks; random halves |d| 0.25). Without GD/BO -0.22 (0.07). Cause: median-centred C with weights 2.90 / 3.94. Synthetic
  reproduces +1.5.
- No reading tracks the best frame's absolute blur across 26 stacks (Spearman with u_geo min: u_hat 0.31, es_n50 -0.33, x_E
  -0.08, fa_tile75 -0.21).
- Anchored level u_abs = u_one(best alone, no GD/BO) + (u_hat - u_hat(best)): composition shift 0 by construction.
  - Cross-stack vs u_geo 85.8 [79.6, 91.8] with limit and BETA, vs p_lvl 85.6 (+0.3 [-3.7, +3.7]); u_abs alone 87.2;
    shipped u_hat 80.6.
  - At-focus sd of e 0.62 vs 0.94.
- Limit hypot(0.9 px, airy) + 0.12 Ln:
  - D_PIX 0.9 = median stack floor F (F 0.66-0.99 on 17 of 26 stacks);
  - BETA = slope of the burst-best (u_one - limit) on Ln, 507 field bursts: 0.12 [0.04, 0.21]; the stacks gave 0.24
    (confounded); full cancellation (b_Ln 0.457) over-corrects.
- S = 100 x 2^-max(0, e). Main shoots (park1 6811 + park30sep 1147 AF-box frames): S median 60, 13.6 % at 100.
  - Owner's words on 9641-9670 (AF box): S 83 / 74.5 / 46 / 30 / 26 / 20 for 55 / 56 / 54 / 57 / 53 / 58.
  - Bands 74 / 45 / 28 fit the words 6 / 6; N sharp BA 0.704; shares 30 / 41 / 14 / 15.
  - The owner's 5 / 15 / 35 / 45 guidance needs the limit at 0.68x physical: words 2 / 6, N BA 0.58. Conflict, to the owner.
  - N AUC sharp vs rest: e 0.765, shipped u_hat 0.741 (188 frames, AF-box proxy; 7 bursts were graded on head / eye).
- Absolute blind spots: H crops at focus S 24-47 (indoor ISO >= 6400); two ISO 25600 C stacks with best frames of 8.3 / 3.9 px
  score 100.
- Resolution: park1 / park30sep raws are on the offload SSD (`r52/r52-raws-offload/shoots`). Scoped roots only and MAGPIE_RAWS
  unset avoid the card collision; N EXIF dates 2026:09:24 / 09:30.
- Runtime on 3 workers: park1 7318 files about 11 files/s.

## 5al. Single-shot deep-research report, checks (eagle 2026-10-19; `notes/eagle/2026-10-19-single-shot-research-review.md`, proto `2026-10-19-ssr-checks.py`)

Outside AI output. Its headline numbers (84-89 % single-shot pair accuracy, rho 0.78-0.86 vs u_geo) have no source or experiment.
- Edge-width CRLB SD >= 2 pi^(1/4) sigma_n sqrt(sigma) / (A sqrt(L)) (A, B, x0 known) is right (checked). With A, B, x0
  unknown on a +-8 px window: x1.08 at sigma 1 px, x1.25 at 2 px. R5 II sigma_n at m 1000 DN (lines of 4, 5u): 137 / 209 / 320
  DN at ISO 6400 / 12800 / 25600. A 100 DN, L 50 px, sigma 1: bound 0.56 / 0.85 / 1.31 px (the report used sigma_n 14-40,
  10x low).
- Integrated DoG energy of a step goes as (sigma^2 + s^2)^-1/2. The inversion sigma^2 = (s2^2 - R s1^2)/(R - 1) (peak law)
  reads true 0.7 / 1.0 / 2.5 px as 1.64 / 1.94 / 3.77 (s 0.8 / 2.0 px); the sqrt law reads 0.68 / 0.98 / 2.46. Lines break
  both (content exponent: the x_E p guard).
- Cross structure tensor (G1 x G2, 16 x 16 plane-px tiles, isotropic 1/f^2 texture sd 60 DN, no motion): median anisotropy
  0.21 noise-free, 0.76 at sigma_n 137, 1.00 at 326; lambda2 < 0 on 84 / 188 of 256 tiles. The eigenvalues are noise-biased
  (false motion); the expectation of the tensor is not.
- Facts (cited): DPRAW on the R5 II arrived with firmware 1.3.0 (May 2026); 1.3.2 (Sept 2026) fixes a restart with DPRAW on.
  ExifTool: AFConfig is 0x4028; FocusDistanceUpper/Lower are CanonShotInfo 19/20. The LPC-SI table is from Hassen, Wang and
  Salama (TIP 2013). RealBlur-Tele and OMoBlur (CVPR 2026, 20,000 pairs, programmable-sensor blur) exist; DP5K was not found.
  Canon states the 16-point OLPF for the 1D X III and the R5; nothing found for the R5 II.
- Our limit's airy 0.958 um N / pitch is about 4 sigma of the Airy Gaussian (an equal-disc diameter), not a first-zero
  diameter.

## 5am. RAW Detail history and its normal-ISO record (eagle 2026-10-19; `notes/eagle/2026-10-19-raw-detail-history.md`, protos `2026-10-19-rawdetail-*.py`)

Picks and grades **human**; the stack ordering by `logit_crop` is a model proxy.
- No code change broke it at normal ISO. The definition was fixed from 2026-09-28 to its retirement:
  - Frame Noise a: `lum_r2post` +-0.002;
  - Diffraction shift: constant inside a burst;
  - Edge Gated Cross (`768284c`, Gemini co-author): reverted after 3 days (`f576df5`).
- Scope history: the main model ran only at ISO >= 1600 (J5 below) until merged10 (`971db56`, 2026-10-11). merged10
  put RAW Detail into every CR3 frame, with the fit still on ISO >= 1600 rows. The 854 set below ISO 1600 was 50 frames,
  all sharp; round 3 below ISO 1600 gave v1 0.07, JPEG 0.93 (n 14).
- `lum_r2post` is U-shaped in defocus (C and H stacks; synthetic check). Two causes: the posterior pulls a noise-level
  fine band to the prior -1.5, inside the sharp-outline range; and the defocus disc's MTF side lobes lift the
  fine/coarse ratio past the first zero (raw r2 -2.52 at d 8 px to -1.88 at d 16, ISO 200). A floor prior of -3 does
  not make it monotone. `lum_z2_log10` is monotone.
- Pair re-cut (2026-10-18 cache, burst bootstrap):
  - `lum_r2post`: C gap rows ISO < 3200 76.7-83.3 %; field P+V ISO <= 3200 80-88 %; C classic full-sweep rows ISO
    1600-3200 38.6 % (3 bursts); H 48.3 %.
  - `lum_z2_log10`: C gap rows 91.7-95.3 %; C classic 88.4 %.
- Compression (EXIF): C is all C-RAW, H all lossless RAW, so compression does not explain H against C.
- Coverage: on crops, RAW Detail needs `own_ok`. It is missing on 43 % of C frames below ISO 800 and 1 % at ISO >= 6400
  (a pair-scoring artifact; the runtime used the folder chain).
- Add-on to the shipped crop logit, burst-centred, one weight per held-out burst (1550 pairs): z2 -0.6 [-1.9, +0.0]
  below ISO 1600, -0.3 overall; r2post +0.0. The retirement holds. It rested on H, the full-sweep rows and redundancy,
  not on a normal-ISO drop.
- Open: J5 against the shipped score on ISO < 1600 pairs (merged10 replaced J5 untested); z2 as a single-frame reading
  against u_geo.

## 5an. Through-focus stacks on the owner's card (eagle 2026-10-19; `notes/eagle/2026-10-19-card-stacks.md`, `analysis-scripts/stacks/find_stacks.py`)

Detection and kinds are **agent**; pick counts are **human** (owner's Pair Rating rows).
- Signal: Canon 0x4058 word 1 float32 (fd_mm, field/meta.py). Moves every 2nd frame, 1-20 mm steps at 6-50 m, steady
  through a sweep. FocusDistanceUpper/Lower are ~20 % bins (8.4 / 10.03 / 12.37 m): useless for stacks. Brackets also
  carry FocusBracketing On. As blur coordinate c = K/d (K = f^2/(N pitch), EXIF), bracket steps are 4.3-5.6 px/frame
  at f/5.6 and 4.6-4.7 at f/16 (2026-10-16), 5.2-7.6 at f/5.6 (2026-10-14): step in blur nearly constant with N (measured).
- Tag jitter up to 1.2 px against 5 px steps: run tolerance must be relative (0.35 x median step), a fixed 0.6 px split runs.
- Card (9,900 CR3, 3 folders): 80 sweeps (>= 10 frames, >= 30 px), 31 short AF hops (>= 12 px). Sweeps: 26 fit (reproduced
  exactly by >= 30 picks rows), 41 rated (12-frame gap windows, ~11 rows / 6 decided pairs each), 13 new.
- At ISO <= 1600: 27 sweeps (21 high confidence), 24 rated + 3 new, none in the fit; ~7 outdoor scenes, all 400 mm f/5.6,
  6-50 m. They were found on 2026-10-17 (card set C) but rated too thinly for the geometric fit.
- Viewer burst numbers = field/burst.group over the opened root (a folder change starts a burst). "b302-310" = 101EOSR5
  opened alone = card-set b460-b468 (R52_2429-2828, ISO 100-25600, all away, 80-162 px). In 100+101 numbering b302-310 are
  2-6 frame bursts. B0187-B0193 = card bursts 187-193 (101 R52_0174-0351), brackets on a walking crow; 193 pans.
- Open: tag lag 2.5 stills was measured at 30 fps; unchecked at 8-12 fps.

## 5ao. merged14: no Green Detail / Burst Octaves in the score (eagle 2026-10-19; `notes/eagle/2026-10-19-merged14-design.md`, protos `2026-10-19-m14-*.py`)

Picks and N grades **human**; u_geo and the R pair-fit u **human-derived**; card-sweep geometric u **agent-derived** (0x4058
tag, thin lens, c0 = the owner's favoured window frame); content words **agent**.
- R is not lost: park1 / park30sep raws are on the offload SSD; scoped roots score all 44 R bursts (903 pairs, 285 stage-B
  rows). Sparrow's spike (4 R bursts) missed this. The 11-term refit then reproduces merged13 (A_ho 85.5 vs A 86.3).
- Held out (LOSO, 2381 pairs, 112 bursts), vs B (merged13 with GD/BO zeroed, 61.6): 8 single-frame terms (T8) +3.3 [-1.6,
  +8.2] (C -9.0, cross-stack 51.7); T8 + Detail SNR from the Empty Target reading (tdf, tdm: log10 max(z, 0.3) of the
  G1 x G2 shared power in [0.08, 0.25] / [0.03, 0.08] cycles per sensor px over kappa sigma^2 sqrt(nb) / N) +18.0; with
  1/sqrt(pairs per burst) row weights +18.4, C +4.3 [+1.1, +8.0]. Adding the coarse band wins H but loses ISO 3201-6399
  (-4.2..-7.4) and puts 37-39 % of park frames at very soft. z2 on top +0.8 (V +6.9, CI spans 0).
- merged14 (T8 + td, sqrt, JPEG box below ISO 1600): vs B +18.7 [+14.0, +23.5]; < 1600 +6.9, 1600-5000 +5.9, >= 6400 +25.3,
  3201-6399 -0.9 [-3.7, +2.9]; V (never fitted) +5.6 [-2.7, +13.9]. vs merged13 -6.0 (H -10.5). Cross-stack 80.7 (A 85.8).
  Stage B 1.4704 + 0.4355 Ln - 0.3684 C - 0.3479 med z_t - 0.2628 med z_x, LOBO sd 0.719 (K 2.522), Spearman 0.685;
  within-burst slope on R crops 0.932.
- Levels, park AF boxes (7958 frames): 31.6 / 27.5 / 16.4 / 24.5 (merged13 29.8 / 41.2 / 13.6 / 15.3). N: AUC 0.757 (A 0.765),
  but 11 of 129 human-sharp frames at very soft (A 1): the Detail SNR swings when the subject moves inside a fixed AF box.
  A level-only spread factor of 0.8 gives 36 / 30 / 16 / 18 and 2 of 129 (an option, fitted on 7 bursts).
- Low-ISO box input (merged14, held out, vs shrink): pruned decode -4.2 [-7.9, -0.4] below 1600 (killed); JPEG box in the main
  model +2.3 [-0.8, +5.5] below 1600 (+V +3.9 [+0.7, +7.2]; field bursts R +5.1, V +12.2; C flat), -1.7 at 1600-3200; J5
  alone +1.9 on pairs but sweeps Spearman -0.10 (0.83 vs 0.93), no u_hat. The JPEG z-map uses J5's mu / sd.
- Item 1b (RAW Detail fold): the raw lum_r2post is anti-monotone over full sweeps (rho -0.44 below ISO 1600, 26 sweeps) and
  U-shaped on 17 of 26 u_geo stacks. Gated or reflected on the far side of the fine-band disc zero, it rises to +0.38..+0.47
  (cross-spectrum cutoff side detector). As an add-on: +1.2 [+0.1, +2.2] in-burst, -2.0 cross-stack, and it needs the
  retired RAW Detail sums. Killed.
- **Cross-spectrum cutoff frequency** (the highest f with G1 x G2 bin z >= 2, single frame): median rho +0.88 with u_geo,
  monotone on 26 of 26 stacks (z2 +0.43, x_E -0.21, r2post -0.18). It adds nothing as a stage-A term over td. It is the
  candidate reading for the absolute stage (open question 1).
- GD/BO by Content Stability (registered-crop NCC >= 0.9 = static): all 9 scored P bursts have static or perched content
  (agent look). The 11-term model minus T8 gives R static +3.6, R moving +7.1 [+1.3, +12.9] (R partly in GD/BO's fit), V
  static +3.2, V moving -9.8 [-23.5, +2.9] (never fitted).
- Card sweeps (agent target): merged14 u_hat Spearman with geometric u 0.93 below ISO 1600; best-frame e model minus
  geometry median +0.09 log2.

## 5ap. Cross-spectrum cutoff as a single-shot absolute reading (eagle 2026-10-20; `notes/eagle/2026-10-20-spectral-cutoff-research.md`, protos `2026-10-20-cutoff-*.py`)

U = 26 fit stacks, u_geo **human-derived** (633 frames, ISO 2000-51200); S = 36 card sweeps, u_geo **agent-derived** (1076
frames, 19 sweeps at ISO <= 1600, all C-RAW); owner pick rows **human**; semi-synthetic = known added blur, no labels.
- Estimator facts: on the half plane (fx > 0, axis lines out) z = sum Re X / sqrt(sum Im X^2) needs no noise model
  (Var Re = E Im^2 for a fixed scene; null z sd 1.075, checked). The m14 code summed both Hermitian halves: its z was
  sqrt(2) high.
- **Killed as u_abs.** Near focus (u <= 3), LOSO-calibrated cut_run residual sd = sd(u) (U 0.73 vs 0.71, S 0.77-0.79 vs
  0.78-0.82); cross-stack pairs 47.5 % (U, 3328 pairs), 52-59 % (S); fit and curvature variants the same or worse. All
  frames: U cross-stack 77.1 [63.5, 88.1] vs u_abs 85.8 (5ak); best-frame Spearman +0.23 (u_hat +0.31). After a global
  calibration no near-focus frame lands sharp or likely.
- Relative use holds: within-stack Spearman +0.92 (U, 26 of 26 > 0.5), near focus +0.90 (9 stacks); agreement with the
  owner's decided picks 69-82 % at du < 0.5, 95-100 % at du >= 1.
- Why: (1) at ISO <= 400 the cutoff sits at the green Nyquist 0.25 cycles per px for any added disc below about 3.5 px
  (semi-synthetic 0 vs 2.5 px order 51-56 %); (2) real defocus has no disc zero. Within a sweep the MTF^2 ratio
  S_D / S_0 keeps a flat 1-3 % pedestal to Nyquist at D 16-36 px, 2-3x higher on the c > c0 side. Its main lobe fits a
  disc of about half the agent D. The cause (spherical aberration or other depths in the crop) is not separated.
- Content (semi-synthetic, 17 in-focus sources, ~7 scenes): cut_run is content-robust from 2.5 vs 5 px up at ISO <= 1600
  (92-100 % across content), not at ISO >= 12800 (68-75 %). With an exact disc the alpha-free spectral fit is
  content-robust (across-source sd 0.05-0.14 log2 at d >= 3.5; 0 vs 2.5 px 80-91 %). On real stacks it fails (within
  +0.55), because the disc is the wrong PSF. Scene exponent at focus: alpha 1.0-4.0 (10-90 % 1.8-3.25, 32 frames). The
  sharp / likely split needs about 0.3 (derived).
- Uncertainty: the parametric bootstrap SE of x_cut matches the two-seed repeatability at ISO >= 6400 (0.05-0.09 log2)
  and under-reads at low ISO. The tile jackknife SE does not predict the absolute error (Spearman -0.29..+0.11; median SE
  0.04-0.12 vs median abs error 0.5-2.0 log2). Owner ties follow |du|, not the cutoff (1314 rows).
- ROI: the relative order holds to 160 sensor px at ISO <= 6400; at 12800-25600 a 160 px window loses 6-20 points and the
  repeatability sd doubles (0.07 -> 0.15). Absolute thresholds must be set per window size.
- Motion: sector-cutoff anisotropy, line vs disc AUC 0.58-0.62 (ISO 100, L 5-12 px), 0.64-0.79 (ISO 1600). The real
  static near-focus content anisotropy p90 is 0.41 / 0.58 / 1.10 (ISO <= 1600 / 2000-12800 / >= 25600), as large as the
  motion signal. Direction found in 49-68 % (chance 25 %). It does not separate motion from defocus on one frame.
- C-RAW: noise-only spectrum ratio rho (measured Var Im over the noise-line expectation) at 0.15-0.25 cycles per px is
  0.96-1.05 for C-RAW and lossless alike (>= 25600: 0.98 / 0.96 vs 0.96 / 0.94). No dead-zone suppression is visible.
  This also checks the Frame Noise line. No paired lossless / C-RAW scene exists on the card.
- Candidate, low priority: Not-Sharp Cap *(proposed)*: ISO <= 12800 and f_cut < 0.10 means at most soft. It fires on 2 of
  60 geometric sharp or likely frames (agent labels) and 601 of 1152 very soft frames. At 0.15 it fires on 7 of 60 (4
  human-derived, low-contrast H crops). Not valid at ISO >= 25600. Validation plan in the note, section 9.

## 5aq. JPEG vs RAW Box below ISO 1600: the tone, not the detail (eagle 2026-10-20; `notes/eagle/2026-10-20-jpeg-vs-raw-low-iso.md`, protos `2026-10-20-jl-*.py`)

Pairs **human** (owner picks, 299 decided below ISO 1600: C 113, R 137, V 49; 40 bursts; P has none); curves, kernels,
shifts, gains, tags **agent-derived**, label-free. Frozen merged14 (shipped weights), burst bootstrap.
- Gap reproduced: JPEG box 85.3 vs shipped RAW Box (shrink, Scoring Tone) 80.9, +4.3 [+1.8, +7.2]; field (R+V) +6.5; C (static
  cards) +0.9. Univariate J vs S: fa_p +0.3, tile75 +3.3, es_n50 +2.0.
- Cause: the Scoring Tone (window median -> 0.18, clip, sRGB). 22 % of low-ISO frames have > 10 % of the box at 255 (JPEG 2 %).
  Bursts where it lifts the crop >= 0.5 stop over the camera exposure (log2((0.18 / median) / 2.18)): J - S +11.1 (11 bursts,
  72 pairs); elsewhere +2.2. Synthetic edge (dark 0.012 / sky 0.45): 10-90 rise 1.48 / 2.55 / 3.73 px for true 2.56 / 5.13 /
  7.69 (clipped); exposure-anchored 2.58 / 4.74 / 7.10.
- Ablation (minus S, model): oracle JPEG tone on our RAW +3.7 (gap -0.7 vs J); JPEG through our tone -2.3 vs J; any absolute-
  exposure curve +0.7..+3.7 (17 variants); any window / burst median normalisation -0.3..+0.7 (10: burst-constant gain -0.3,
  so not in-burst jitter; soft shoulder +0.7, so not the clip alone); USM +0.3; JPEG-fitted 7x7 kernel adds 0 over tone;
  bilinear demosaic -2.7; full decode vs shrink 0 with the Scoring Tone, but with the Exposure Tone the shrink is needed
  (F_tN +0.7 vs S_tN +3.7).
- Canon Fine Detail (Sharpness 4, Fineness 1, Threshold 1) is NOT a sharpening advantage: least-squares RAW -> JPEG kernel is
  a blur core (0.37 centre, 0.17-0.20 neighbours) with a -0.02..-0.04 ring at 2 px; the best-fit USM amount is negative.
- Exposure Tone (proposed): grey = 275 v / (v + 1), v = (y / 0.1058)^1.10, y the absolute linear luma (1.0 = white after WB);
  log-logistic fit of the pooled Canon curve, rms 2.5 grey. On the shrunk decode: 84.6, -0.7 [-2.8, +1.3] vs J, +3.7 [+1.2,
  +6.4] vs S; field +5.9 [+2.1, +10.5] vs S. 0.9 ms / 544^2 window (tone_m 4.0 ms). Acceptance: held-out m14 lowiso refit,
  kill rules in the note (not yet run). Multiple-comparison caveat: about 20 pipelines on one pair set.
- Owner's settings (22,030 CR3, exiftool): Fine Detail 4/1/1 on 21,952; High ISO NR Off; C-RAW 21,262; Distortion / DLO /
  Peripheral / CA correction Off on every frame of the owner's own shooting. Embedded JPEG is full resolution (R5 Mark II 8192 x 5464 =
  RAW crop area, origin 272, 176; R1 6000 x 4000).
- Geometry (runtime map JPEG px = sensor px - crop origin, no warp): pair crops 0.02 px median, 0.17 max. Distortion
  Correction On (body samples only): RF28-70mm F2 L at 28 mm 17 px mid-field, 26-30 edge, 48-55 corner; 35-38 mm 4-10 / 7-18
  / 12-36; RF24-70mm F2.8 at 24 mm 16 / 23 / 35, at 42 mm 19-23 everywhere off-centre. DLO or peripheral only: <= 0.2 px.
  Peripheral illumination: JPEG corners +0.1..+0.7 stop (rough). No RF 28-70mm F2.8 IS STM frame on any root.
- The runtime never reads DistortionCorrectionSetting; AF boxes are scaled maker-note areas in JPEG px. AF coordinates are
  presumably uncorrected sensor coordinates (inferred), so with correction On the JPEG box is the misplaced one.

## 5ar. Exposure Tone acceptance test: killed (eagle 2026-10-20; `notes/eagle/2026-10-20-exposure-tone-acceptance.md`, protos `2026-10-20-et-*.py`)

Picks **human**; R pair-fit u and u_geo **human-derived**; sweep u **agent-derived**. merged14 harness (T8+td, sqrt weights),
held out by scene with stage A and B refit; V scored with the all-rows fit; burst bootstrap.
- Harness reproduces merged14: JPEG box minus shrink below ISO 1600 +2.3 [-0.5, +5.0], V +12.2, sweeps 0.933.
- Exposure Tone (5aq) below 1600, J5 z-map: minus JPEG -1.1 [-3.7, +1.2] (rule 1 pass); minus shrink +1.1 [-0.8, +2.9]
  (rule 2 FAIL, bar +1.5); V below 1600 minus JPEG -6.1 [-16.7, +2.4] (rule 3 FAIL, bar -3); sweeps +0.004 (pass).
  V below 1600 (49 pairs): shrink 61.2, Exposure Tone 67.3, JPEG 73.5. The frozen-model +3.7 (5aq) shrank to +1.1 once refit.
- Post-hoc MAIN z-map arm: +1.9 vs shrink, -0.4 vs JPEG, V -4.1: still fails rule 3; not adoptable (chosen after the fact).
- At every ISO: ISO 3201-6399 -4.2 [-7.0, -1.1], other bands flat: do not extend above 1600.
- Measurement trap: since merged14, track.measure returns the JPEG's es_n50 below ISO 1600; a RAW-only arm built from its
  output carries a JPEG input.
- Decision: keep the JPEG box below 1600; add the fallback to the RAW Box when DistortionCorrectionSetting is On.

## 5as. Cutoff vs Green Detail / Burst Octaves, in-burst, static vs moving (eagle 2026-10-20; `notes/eagle/2026-10-20-cutoff-vs-gdbo.md`, protos `2026-10-20-cgd-*.py`)

Pairs **human** (H, C, P, R, V1 + V2: 2453 pairs, 132 bursts); Content Stability (NCC >= 0.9 static) **agent-made**, label free.
- NCC labels all 21 H and 10 of 38 C tripod stacks "moving" (defocus and noise lower it): motion is meaningful only on R, V.
- Single readings, R+V moving (35 bursts, 533 pairs), paired on pairs both order: cut_run - gd_z -5.1 [-10.9, +0.4], - bl_rel
  +4.5 [-7.5, +14.5], - merged14 -4.8. R+V static: - gd_z -10.0 [-15.4, -3.5]. Static -> moving fall: GD 11.7, cutoff 6.6,
  merged14 7.1, BO 6.0 points. Cutoff vs Detail SNR overall -1.0 [-3.3, +0.9] (same spectrum).
- The 40-bin first-run cutoff ties 25 % of pairs (R 44 %: pinned at the green Nyquist); z = 3 crossing interpolated 18 %.
- Add-ons, held out (LOSO, refit base 80.0): +cut +1.2 [+0.0, +2.3] (H +2.3 [+0.8, +3.7], >= 6400 +2.0, R+V moving +0.9
  [-1.9, +4.2], V +2.8 [-2.7, +7.9], no CI below 0); +gdbo +4.4 [+2.7, +6.1] (H +8.1, R+V moving +1.3, V -4.2 [-8.7, +0.0]).
  +cut - +gdbo: R+V moving -0.6 [-4.9, +3.4], V +6.9 [+0.0, +12.9]. GD/BO's gain sits on H and R, both partly in their fits.
- Cost, one core, decode excluded: 8.6 ms at 490 px, 2.7 at 300, 1.3 at 240, 0.6 at 160; the Empty Target FFTs already hold
  the spectrum (40-bin binning 0.03-0.2 ms).
- Verdict: cutoff = Stage-A candidate for the next refit (kill: CI below 0 in any set or band on the grown V, or gain < +0.5);
  it does not beat GD on moving content, it matches GD/BO there and beats them on never-fitted V.

## 5at. Own JPEG / JPEG XL / AVIF encode of the RAW Box grey below ISO 1600 (eagle 2026-10-20; `notes/eagle/2026-10-20-own-jpeg-encode.md`, protos `2026-10-20-oj-*.py`)

Picks **human**; R pair-fit u **human-derived**; sweep u **agent-derived**. 5ar harness (T8+td, sqrt, LOSO refit; V all-rows
fit), local roots; reproduces 5ar exactly (262 fit pairs / 29 bursts below 1600, V 49 / 13, 17 sweeps).
- Canon embedded full-size JPEG: ONE fixed table on 124 files (R1, R5, R5 Mark II, R8; RAW and C-RAW; ISO 100-65535); 4:2:2,
  baseline. Luma = Annex K x 0.3725 (IJG Q81.4): best IJG fit Q82 (sum |err| 44, max 5; Q81 62 / 4), ImageMagick %Q 82; chroma
  Q82 (err 7). Owner's "81": approximately right, no earlier note held it. Grid: 8 x 8 at JPEG px (0, 0); re-quantising the
  camera grey on that grid changes it 0.015 grey (off-grid 0.92) on 529 crops. R8 lossless RAW: reader returns only the
  1620 x 1080 preview (Q98-like table), not investigated.
- 44 RAW-only arms (shrink S or Exposure Tone E grey through Canon-table numpy DCT, IJG q 50-95, DCT soft-threshold NR, JPEG XL
  d 0.5-3, AVIF q 50-90 with and without CDEF / denoise+grain; fixed pooled Canon curve P): fit < 1600 84.0-87.8, V 59.2-71.4;
  no trend with bpp or rms change for any codec. E arms beat S arms on V (median 67.3 vs 63.3); codec choice moves V by 1-2
  pairs. 2 arms pass all 4 rules (E_jx2: +1.9 / -0.4 / V -2.0; E_av90: +1.5 / -0.8 / V -2.0), isolated, neighbours fail rule
  3, pass by one V pair: chance level for 44 arms. Canon DCT on E: fit -0.4, V +1 pair; on S +0.8, V +2 pairs; on the oracle
  tone -0.3, V -1 pair.
- Oracle per-window tone O (reads the JPEG): fit 86.6 (+1.5 vs shrink, -0.8 vs JPEG), V 69.4: the best RAW-based input; fixed
  curves (P 84.0, E 86.3) are below it, so the unexplained rest is local tone and V noise (49 pairs, CI +-10).
- Frozen merged14 numbers on V favour JPEG-like inputs (O_dC frozen 75.5 -> refit 67.3; E 71.4 -> 67.3): never accept on a
  frozen model.
- Synthetic: Canon table on an Exposure-Tone edge leaves the 10-90 rise unchanged; removes 25 % of flat noise sd at low-ISO noise
  (4.5 -> 3.4 grey), none at 16 grey.
- Cost per 544 px crop: numpy DCT 12.7 ms, Pillow JPEG 1 ms, cjxl+djxl 62-79 ms, avifenc+avifdec 107-141 ms (Pillow AVIF 38).
- Decision: JPEG box stays below 1600; no codec dependency; next candidate is a RAW local tone operator, after V grows.

## 5au. Low-ISO RAW-path pair set: sizing and freshness (eagle 2026-10-20; `notes/eagle/2026-10-20-lowiso-pairset.md`, `analysis-scripts/pairval/build_lowiso_set.py`, proto `2026-10-20-lp-sizing.py`)

Picks **human** (V1, V2, R copies, sizing only); arm orders, discordance, box proxy **no label**; burst / pair choice **agent**.
- Only discordant pairs move an arm difference: d_X = q_X (1 - 2 pi_J), |d_X| <= q_X. Frozen-weight discordance with J on
  the judged frames of V+R below ISO 1600 (21 bursts, 373 pairs): E 5.4 %, E_jx2 5.6 %, E_pj50 5.9 %, any 7.5 %; on the 182
  decided pairs 7.1 / 7.7 / 8.2 / 10.4 %. Owner cannot-tell: 21 % on discordant, 13 % on concordant pairs. Frozen agreement
  on the 182: J 80.2, S 73.6, E 78.6, E_jx2 79.1, E_pj50 78.6.
- Sizing (derived, DE 1.5 assumed): 80 % power at |d| = 3 needs 41 decided X-discordant pairs enriched vs 732 random decided
  pairs. Simulated HT-ratio + burst bootstrap: 60 bursts -> 94 asks, +-2.0; 150 -> 238, +-1.4; 250 -> 370, +-1.1 points.
  A fresh burst holds about 0.4 discordant pairs: about 150 fresh low-ISO bursts are needed.
- Local roots (5146 CR3) hold almost no fresh low-ISO field bursts: every low-ISO burst is in a set, picks, N or the 854 path
  list; fresh are 6 small bursts (2026-10-02 review copies, 2 cam0929), f300 b467 and a 9-frame burst that do not register
  (1/12, 1/9), one card sweep (b619 scene). 3 discordant pairs in all. Tranche 1 = 7 items, 16 asks.
- Off the local disk (tables, no drive read): park1 31, park30sep 31, card 10-16/17 190 fresh low-ISO bursts, 1684 window
  frames, about 42 GB: the decisive tranche, owner copy needed.
- The b560 scene (owner-excluded from C, two subjects) also spoils its new sweep: foreground branch sharp, bird soft.
- Pre-registered (note section 4): A = E, B = E_jx2, C = E_pj50; rule 3 on this set with the HT estimator; replace needs the
  98.3 % CI lower bound > -3; A already fails 5ar rule 2 on the fit sets (+1.1 < +1.5).
- Tranche 2 (2026-10-19, note section 10): 1684 frames (42 GB) copied from the offload SSD and the 10-14..17 card; 236
  candidates, 16 gated, 209 registered (74 % of window frames), seeded draw of 150 -> 148 items, 362 asks (196 random, 166
  discordant stratum). Frozen discordance on all 2215 t2 pairs: E 6.3, E_jx2 7.0, E_pj50 6.4, any 9.4 %. Simulated on the real
  design (t1 + t2, 370 asks): 95 % CI +-1.15-1.34, 98.3 % +-1.40-1.64 points (proto `2026-10-19-lp-t2-ci.py`). The card mounted
  as EOS_DIGITAL1 on 10-19 is another card (ISO >= 2000, no sweep); 196 names repeat with other capture times.

## 5av. Probabilistic score: Timestral-123M and an ordered-probit baseline (eagle 2026-10-20; `notes/eagle/2026-10-20-prob-score-proto.md`, protos `2026-10-20-prob-*.py`)

- Labels: owner pair picks (HUMAN); held out by scene on the merged14 harness (131 bursts, 2733 pairs, 281 cannot-tell).
- Ordered probit on the latent difference with per-frame spread (numpy, Nelder-Mead): same ordering as merged14, so identical pair agreement (all 80.3 %); EXIF mean term a = 0.014 log2 px. Adds calibrated pair probabilities (3-class log loss 0.703).
- Owner "cannot tell" (10.3 %) follows |du| (18-22 % in the lowest tercile, 0-5 % in the highest). Interval width alone is anti-predictive (AUC 0.412); z = |du|/sigma adds +0.005 AUC over |du|. Abstaining by |du| at the same share matches the model (85.8 vs 86.3 % agreement on the rest; cross-stack 85.0 vs 84.9 at 71 % coverage).
- Timestral-123M (README sizes 5M, 28M, 123M, 209M) as a leave-one-frame-out burst forecast: prior covers 69 % at nominal 80 %, median error 0.60 vs 0.53 log2 px for the neighbour mean, and lowers pair agreement by 8.2 points (V -18). Not shipped; needs torch and 490 MB. 144 ms per forecast, about 288 ms per frame under 4 cores.
- Circularity: a forecast of a score from its own inputs measures consistency, not error against the truth.

## 5aw. Low-ISO INTERIM on local labels; 854 set revived as supplementary (eagle 2026-10-20; `notes/eagle/2026-10-20-lowiso-interim.md`, protos `2026-10-20-li-*.py`)

Picks, grades (854 set G, near-miss N) and stack level words (W) **human**; R pair-fit u **human-derived**. Owner decision
2026-10-20: the 854 set may be used as supplementary labels ("Revive the old 854 image set if required"). INTERIM, not the
5au pre-registered test; tranche-1 answers not read. 5at harness reproduced exactly (2452 pick pairs).
- Local labels below ISO 1600 beyond V: 9 grade pairs (N, park1 b246 / b251, ISO 400), all concordant for every arm.
  G has 0 pairs below 1600 even on the drive (its 50 low-ISO frames, 4 bursts, are all sharp); G is 96 of 854 frames local
  (all >= 1600). Rater round 5 has 2 low-ISO grade pairs on zone crops (not scored).
- Pooled V + N below 1600 (58 / 15): A - J -5.2 [-14.3, +2.1], B -1.7 [-10.9, +4.7], C -5.2 [-14.8, +2.1], S -10.3 [-20.0,
  -1.9]: V diluted, discordant pairs are V's only (A +1/-4, B +1/-2, C +1/-4). The interim moves nothing.
- Grade pairs are easy pairs: 95-100 % agreement for every arm (picks at the same ISO 87 %), discordant 0-4 % (picks 5-8 %).
- Grade pairs in fit scenes are scored with the fit that leaves out every fit scene of the same shoot in the burst's frame
  range (18 of 20 windows; 13 extra fits per arm).
- Switch point, arms applied up to 3200 and refit (not pre-registered), ISO 1600-3200: fit sets S - J -0.6 [-2.5, +1.9],
  A -1.2, B -2.0, C -1.4 (346 / 26); grade pairs (104 / 5) S, A, B, C beat J by 3-4 discordant pairs, lose 0 (3 bursts).
  No JPEG-box advantage at 1600-3200; RAW-only arms = shrink there. It does not transfer below 1600 (5aq tone regime).
- Full 854 set after a drive copy: 0 pairs below 1600; at 1600-3200 at most about 660 scored grade pairs, about 25
  discordant: a switch-point check only (+-4 points).
- File names repeat across shoots: stack 9641-9670 (owner's words) is C's b118 window on the 10-16 card (ISO 2000, f/5.6);
  namesakes in cam0929-card1 (ISO 8000, f/14), park1 and validation park1-b160 are other shoots. Resolve by shoot, check EXIF.

## 5ax. JPEG-box switch on sn_ref instead of EXIF ISO (eagle 2026-10-20; `notes/eagle/2026-10-20-noise-switch.md`, protos `2026-10-20-ns-*.py`)

Picks **human**; R pair-fit u **human-derived**; sweep u **agent-derived**; sn_ref / EXIF / body numbers no label. Local roots.
- Quantity: sn_ref (Ln's input; K sqrt(a m + b_G) / m at m = 8.26 % of white - black_G1): sensor state only, bit depth and
  levels cancel, per-pixel (not per-area). Missing sn_ref = J5 anyway (merged.which), so the switch is moot there.
- R5 Mark II, 12,012 frames (pair sets + park1 / park30sep af_field rb_sn_ref): medians ISO 1250 1.625 (max 1.685), 1600
  1.853 (min 1.721); CV 1-2.4 % at ISO >= 1600, 3-7 % below (adjacent ISOs overlap there). Cut SN_JPEG_MAX = 1.70 (range
  1.685-1.721) changes 1 frame (park30sep R52_1065, ISO 1000, own slope outlier a 3.80 -> 1.748); pair sets 0 frames. Per-
  burst-median rule would move 67 frames, all in auto-ISO bursts straddling 1250/1600 (ISO rule mixes sources there today).
- Equivalent cuts (per frame, fewest flips): ISO 800 1.189 (16 flips), 1250 1.482 (21), 1600 1.703 (1), 2000 1.952 (11),
  3200 2.495 (0).
- Held out (5ar harness, T8+td sqrt, LOSO refit, V all-rows fit, 2452 pairs, 131 bursts; reproduces 5ar exactly): sn<1.70 =
  iso<1600 on every pair (0 bursts change side). Sweep vs iso<1600: 800-eq fit +0.1, V -5.6 [-12.0, +0.0]; 1250-eq fit +0.0,
  V -1.4; 2000-eq identical; 3200-eq fit -0.1, fit ISO 1600-3200 -1.4 [-4.3, +0.8], V +1.4 (1 pair), sweeps +0.007. Same
  pattern for ISO cuts. Keep 1600-eq; the data cannot separate 1600 / 2000 / 3200 better than about +-2 points.
- Dark Strip variance / ISO^2 steps down at ISO 200, 400, 800, 1600, then flat (~55e-6 DN^2): ISO 1600 is the R5 Mark II's
  ISO-invariance point (inferred). Read noise is 3-10 % of the variance at m_ref.
- Bodies (single-file sn_ref via measure_file, 0.4-0.6 % from stored rb_sn_ref; crossing ISO extrapolated, inferred): R5 1080-
  1355 (ISO 1250 near the cut), R1 2400-2800, R8 about 2350 (1 file), RP no noise line (slope fit fails at ISO 100). No R6-
  family file local. 24 MP bodies cross about 0.8 stop above 45 MP ones (pixel area predicts 0.9).
- Caveat: 5aq puts the low-ISO JPEG lead in the tone regime; if it follows exposure, not noise, ISO is the better key on
  the low side. Single-body pairs cannot tell.
- Constants: merged.SN_JPEG_MAX 1.70, ISO 1600 fallback when sn_ref missing, per frame in rawgate.merged_inputs, MODEL_V bump
  (merged14n proposed), weights unchanged.

## 6. Open questions

*History: the current open questions are in section 00.6 (2026-10-26). Items below may be answered or obsolete.*

- Absolute stage (5ak): which per-frame reading places a burst's best frame in px across scenes (none on 26 stacks)? Needs
  through-focus stacks at ISO < 1600 and outdoor scenes, and a subject-ROI pair set (eye / head) to calibrate the ROI offset.
  The card has them (5an): 27 sweeps at ISO <= 1600 in ~7 scenes, rated only as 12-frame gap windows; full-sweep pairs needed.
  The G1 x G2 cross-spectrum cutoff (5ao) was tested and killed for this (5ap): relative only, chance across stacks near
  focus. Next candidate: a per-lens defocus PSF family (main lobe plus the measured pedestal, both sides of focus) with a
  scene-spectrum prior, on stacks from a second lens. Open: is the pedestal lens aberration or depth structure? Is the
  agent sweep D about 2x high near focus?
- merged14 (5ao): does the AF-box very-soft excess (11 of 129 human-sharp N frames) come from subject motion inside the box?
  Does V, once larger, confirm z2 or the spread factor? Do GD/BO lose on moving field bursts (V says maybe)?

- Refit (5af): why does BL lose on field bursts (registration, subject motion, eye crop vs 288 px zone)? Does a label-free
  stability gate recover it? Does the F4 refit hold on the validation set? Absolute stage needs anchored sharp-end frames.

- Beat-BL (5ae): head / eye box answered (killed standalone, null in the mixture). Does a head box with more area (head plus
  its outline on the sky, noise-weighted) or a full-frame detection change it? Needs more bird-plus-twig scenes (2 now). Does a
  defocus-side-invariant blur-extent reading fix the hard-disc rim errors (H4)? Does BL + RB hold on new scenes outside H?

- Is the round-3 low-ISO false sharp of v1 (section 3) partly flat-area noise ratio or scene slope (5ac)? Textured soft
  zones (beta near 2) read sharper than outline-dominated sharp ones (beta 3-4) at equal blur: check beta on those 14 zones.

- R5 Mark II sensor physics (sections 4, 5u-5aa): PARKED by the user on 2026-10-15. One-file summary:
  `notes/eagle/R5M2-SENSOR.md`.

- Registered Green Detail (5r, 5s): adopted. Open: chained frame-to-frame registration for long bursts (spec 2.5, kill
  test there); a clip of x_rel; refit W when new Pair Rating bursts arrive; why pool scaling is sub-linear.

- R2: does Tracking Sensitivity or Accel./decel. change the pulse / miss rate? Untestable on field data (confounded,
  section 5o); Set 8 capture. Does a current reading (Fusion p, RAW Box) beat es_rel's LOBO 0.78
  as the departure detector? (The 2-state HMM was tried and killed, 5o.)

- The user's pairwise discrimination step W (log2 D at 75 %) and whether 1.5 px is visible to him on 100 % crops:
  measure on capture Set 1 known pairs before sizing rating rounds (2026-10-12, sharpest region note 7.2).

- Sensor-anchored levels: refit the Blur Estimate LOBO on v2 grades and collect 30+ v2 soft / very soft grades to
  calibrate the Slight and Soft limits in px (2026-10-12, burst 46).

- Burst verdict at high ISO: the es_rel >= 0.75 cut calls every frame of park30sep b34 (ISO 12800) sharp while the level
  and RAW Detail rank it well (human near-miss grades). Should the cut scale with the burst's es_rel spread or the noise
  band? Human near-miss labels now live in `analysis-scripts/testsets/noise_bands.json` (`user_grade`).

- RAW Edge Width: does it add to the Fusion Score with its own Ln interaction (LOBO, 785 rows), keep ISO >= 6400, and
  move FB tiles to sharp on the common reference? Does the noise-gated No-Edge rescue hold on new human labels? Is
  there G1/G2-shared row-pair banding on the R5 Mark II that the mirror null cannot see? (Design note section D.)

- Edge Spread answered the old question (no; 0.488). Next: does the split-green steepness (S1 of the second Gemini
  review) keep e1's low-ISO locality and v1's high-ISO strength? Does edge-gated v1 (S2) fix FB tiles?
- Why real edges misfit an erf even on a +-5 px core (chi2r 3-4): PSF shape (4-spot OLPF, defocus disc), neighbouring
  structure, non-step profiles; not separated.
- Low-ISO false sharp in v1 (round 3, n 14): is it texture energy, sharpening-free RAW detail on soft subjects, or a
  zone-vs-subject mismatch?
- Motion blur (answered 2026-10-24, 5bg: energy-weighted per-orientation widths read content, killed; steepest-edge form kept). Was: Smear Ellipse (5e) on real labels: does it separate motion from defocus (static stack null, Motion
  tags vs graded soft) and does a gated penalty beat the Blur Meter's precision 0.37? Hair/fur needs the p guard.
  Burst-relative form proposed (5t): the sector ratio against the registered burst median cancels feather anisotropy;
  blocked on cause tags in registered bursts (P has 6 Motion-marked frames).
- NOISE_A vs per-frame a: within-band neutral (preview); pending a Fusion refit (design note 2026-10-07, kill
  criterion there). Per-plane g_k in v1 untested.
- Per-body a ranges disagree between the r1 probe and the v2 spike.
- Problem statement quotes an edge sigma of about 0.4 half px; e2 measured about 1.9 sensor px on R52_9726. Physical
  floor (below) is 0.7-0.8 sensor px = 0.35-0.4 half px, so 0.4 half px is the in-focus floor, not a typical value.

## 7. Optics and Canon facts

Derived (not measured):
- Airy PSF Gaussian sigma about 0.42 lambda N (lambda 0.55 um): f/2.8 0.65 um, f/8 1.85 um.
- Pixel aperture (100 % fill box) sigma = pitch / sqrt(12) = 0.29 sensor px = 0.144 half px (half-res sampling does not
  widen the aperture; the second Gemini report's 0.289 half px is wrong by 2x).
- OLPF: 4-spot birefringent filter, spot spacing about one pitch; Gaussian-equivalent sigma about 0.5 sensor px
  (inferred; Canon does not publish the strength).
- Sum in quadrature: in-focus floor about 0.7-0.8 sensor px on the R5 Mark II at f/2.8-f/5.6. Discrimination needed:
  sharp 0.7-0.8 vs slightly soft 1.0-1.5 sensor px.
- Thin-lens defocus blur: circle of confusion c = A |s - s_f| / s * f / (s_f - f) (A aperture diameter); sigma about
  c / 4 for a disc.

Cited (Canon specifications and reviews; checked 2026-10-07):
- EOS R5 Mark II: 45 MP stacked back-illuminated CMOS, pitch 4.39 um, low-pass filter fitted.
- EOS R1: 24.2 MP stacked BSI, pitch 6.00 um, low-pass filter, cross-type dual-pixel AF.
- EOS R6 Mark III: 32.5 MP, pitch 5.16 um, low-pass filter; 12-bit RAW at 40 fps electronic shutter.
- EOS R5: 45 MP front-illuminated, 4.39 um. EOS R8 5.98 um, RP 5.76 um, EOS R 5.36 um.
- C-RAW is lossy (CRX wavelet quantisation); published comparisons show noise-spectrum differences only at ISO >= 25600.
- Local CR3 files checked (9,401 files, `notes/2026-10-06-raw-bit-depth.md`): all 14-bit. park1 (7,389 frames, the 854
  set) and park30sep are Quality CRAW (lossy); every 854-set result is on C-RAW (section 5g).
- LibRaw R6 Mark III: black level issue, true black 512 (`notes/libraw-r6-mark-iii.md`).
- Dual pixel: the CR3 main image is the sum of the two photodiodes; no DPAF trace in the R1 summed RAW (r1 probe:
  per-site gain difference < 0.010 % at ISO 100, direction response inside the control spread).
- R1 masked areas: 128 columns left and 120 rows top; Dark Strip columns 8-118 (r1 probe).

- Camera level tags (checked 2026-10-15 on park1 R52_7040-7044, R5 Mark II, exiftool): the maker notes carry RollAngle
  and PitchAngle in 0.1 degree steps and no yaw. They were identical across a 5-frame burst. At 600 mm on a 4.4 um
  pitch, 0.1 degree is about 240 px, so they cannot measure camera motion within or between frames, and a pan (yaw)
  is invisible to them. The Burst Registration shifts are the useful camera-motion measure. DPRAW on the R5 Mark II
  arrived with firmware 1.3.0 and, by the user's recollection, allows no continuous shooting; firmware 1.3.2 may add DPRAW bursts (user, unconfirmed).

## 7a. Diffraction and aperture (eagle, 2026-10-07; plan `notes/eagle/2026-10-07-diffraction-noise-plan.md`)

Readings and N:
- No rating-path reading sees N, focal length or pitch: fa_p, Detail Contrast, J5, v1, Fusion, Gate, sharp.py.
- Only the display Blur grades (`field/blurscale.py`) and the excluded Lens Floor see N.
- Two Airy conventions are in use. `blurscale.airy_px` is the disc diameter 2.44 lambda N / pitch. `lensfloor.airy_px`
  is the Gaussian sigma 0.42 lambda N / pitch, 5.8x smaller.
- sharplib has no optical constant except the pixel box 1/12 (`defocus.cpp:15`).
- The sharplib grain cap uses an R5 Mark II NR-off ISO prior table (`grain.cpp:41-49`); the texture prior
  `tex_prior.h` and the JPEG NLF template `nlf2` (`internal.h:107-109`) are R5 II engine calibrations too.

Excluded by the user (2026-10-07): the Defocus Map is not used. The Lens Floor (median Defocus Map sigma) and e3 go
with it. Nothing in the rating path depends on them.

Canon EXIF: FNumber already includes the extender factor. An RF100-500 at f/7.1 with the 1.4x reports FNumber 10 and
MaxAperture 7.1. FocalPlaneXResolution 5773.08 per inch gives a pitch of 4.40 um.

Exact polychromatic diffraction MTF against the Gaussian approximation:
- Derived, and checked numerically on a synthetic 1/f texture: measured against predicted delta_r2 was -0.142/-0.146
  at f/7.1, -0.213/-0.221 at f/10, and -0.328/-0.342 at f/14.
- Expected v1 r2 shift delta_r2 = log10(<D^2>_B2 / <D^2>_REF), R5 Mark II, code bins: f/5.6 -0.106, f/7.1 -0.140,
  f/10 -0.212, f/14 -0.332.
- The Gaussian approximation under-predicts by 2x at f/5.6. Use the exact MTF for spectral ratios.
- D(0.2 cyc/px) is 0.775 at f/7.1, 0.684 at f/10 and 0.563 at f/14.

854 set by N (R5 Mark II only; **human**, the user's grades):
- 5.6: 20 frames; 7.1: 529; 10: 305.
- Every f/10 frame is the 100-500 with the 1.4x extender at 700 mm, in 11 bursts. N is fully confounded with the
  extender. No labelled frame is above f/10.
- N >= 10 and ISO >= 6400: 110 frames (92 sharp, 18 not sharp), in 4 bursts.

AUC (f/7.1, f/10, f/10 at ISO >= 6400):
- J5: 0.904, 0.729, 0.630;
- es_c50: 0.886, 0.673;
- ob_q25: 0.805, 0.576;
- lib_p: 0.859, 0.665;
- v1: 0.873, 0.909, 0.873;
- Fusion: 0.918, 0.934, 0.849.

At f/10 and ISO 1600-5000, J5 and fa_p are both 0.896. The JPEG loss is in the f/10, ISO >= 6400 cell only.

User-graded sharp frames reaching J5 >= 0.9:
- f/7.1: 98 % below ISO 1600, 13 % at 1600-5000, 8 % at ISO >= 6400;
- f/10: 0 % in every band.

J5 >= 0.7 at f/10, ISO >= 6400: 13 %. This confirms the user's memory: the JPEG rated none sharp, and RAW recovered.

Oracle offset by N alone (upper bound):
- No gain at ISO 1600-5000.
- At ISO >= 6400: J5 0.590 to 0.813, lib_p 0.652 to 0.848.
- Fusion and v1 unchanged.
- So the effect is an N x noise interaction (diffraction, then in-camera NR), not a constant diffraction shift.

Sharp-median shifts from f/7.1 to f/10, against the predictions:
- v1 r2: observed -0.062, predicted -0.075.
- ob_q25 width ratio: observed 1.16, predicted 1.137.
- Both are confounded with the extender and with the median ISO (3200 against 1600).

A correction that depends on N alone is monotone inside an N band. It cannot change the AUC inside a band. It changes
only the pooled ranking, the levels and the calibration.

## 8. Contradictions in the record (to resolve, not to quote blindly)

- v1 0.879 (lum_r2post) vs 0.882 ("v1 total" with Ln); ISO >= 6400 0.877 vs 0.906 for the same two.
- Fusion 0.909 / 0.903 (cross-validated variants) vs 0.924 (in-sample).
- JPEG "about 0.87" (= JPEG-only Fusion) vs J5 0.834 / refit 0.797 univariate.
- n4 numbers before and after the grid fix are both in notes.
- M1 band comments in code vs the bands the code uses (REF 0.0625-0.1125, B2 0.1625-0.25 cyc/px in code).
- The v2 spike says "no human labels locally"; the 854 set and the round picks are human.
- 2026-10-17 retirement vs 2026-10-20 owner decision: the 854 set is retired as ground truth, but may be used as
  supplementary labels (5aw). It still gives no pair below ISO 1600.
- The problem statement asks for "a few ms" per zone; the user dropped the CPU budget on 2026-10-07 (results first,
  optimisation later).
- `optics.n_eff` returns None when the magnification is unknown, which drops any N_eff-based term. At bird distances
  m is about 0.03, so N_eff = N with a flag is better (proposal in the diffraction plan).

## 5ay. Cutoff integration review (eagle 2026-10-20; `notes/eagle/2026-10-20-cutoff-integration-review.md`, proto `2026-10-20-cutoff-spec-ref.py`)

Synthetic checks only; pair numbers cited from 5ao, 5ap, 5as (picks **human**).
- Shipped variant = cut_i: half plane, 40 bins to 0.25, Tukey 0.25, plane detrend, z = sum Re X / sqrt(sum Im^2 X) >= 3 from bin 2, linear crossing, 0.25 when the run reaches bin 40, fallback fc[2]/2 = 0.0078125; x = log2 f. No noise line needed. Reference vectors (ISO 100 d 0 -> 0.25000; ISO 1600 d 8 -> 0.13760; ISO 12800 d 8 -> 0.11209).
- Correction to 5as: the Empty Target does not store the spectrum (three band sums only; band edges 0.03 / 0.08 are not 40-bin edges). Sharing the FFT is possible; a new stored field (S, V per bin) and GATE_V / CACHE_V bumps are needed.
- m14 harness (cut_m14, z >= 2 both halves): T8 + td + cutoff 79.8 vs 80.1 without; cgd harness (cut_run): +1.2 [+0.0, +2.3]. Variant versus harness not separated (control arm requested).
- Window: all tests are 480 px square crops; relative reading holds to 160 px at ISO <= 6400, 240 px above; synthetic ISO 1600 d 8 reads -0.04 log2 at 240 px. Mask ROI untested.
- Open: no-Ln arm never run; tdf / tdm redundancy unmeasured (single-reading tie -1.0 [-3.3, +0.9]).

## 5az. Edge / texture push-pull: RAW tile class map (eagle 2026-10-20; `notes/eagle/2026-10-20-edge-texture-pushpull.md`, protos `2026-10-20-pp-*.py`)

Picks **human** (H, C, P, R, V1 + V2 copies); u_geo **human-derived**; class maps **agent-made**, label free.
- Class map per 32 px tile, from G1 x G2 cross-gradient energies at sigma 0.6 / 1.5 / 3.0 half px over a derived noise SD (var1 var2 V, V 93.66 / 0.362 / 0.00444 for 16 x 16 plane px; pure noise z sd 0.89-1.08, 222-223 of 224 tiles flat at ISO 100-25600). Classes: flat (no z >= 3, no core), defocus (z_m >= 3 and the pooled sharpest-compatible blur >= max(3 px, 2 s_ref)), edge (core >= 8, coherence >= 0.6), texture (z_f or z_m >= 3), coarse. Ramp-free energies (tile-mean gradient product removed) are needed: sky gradients otherwise read texture.
- Defocus needs the fine scale; its SNR is lowest on blurred content: synthetic recall 0.89 (ISO 100) to 0.11-0.38 (6400-12800) with guided 5 x 5 pooling and a mid / coarse step bound on edge tiles. The mid / coarse ratio alone confounds blur with structure size (3-12 px bars, feathers) on non-edge tiles. Smooth dark plumage can read defocus.
- Texture family reads sharper than the edge family on the same content: label-free median y_T - y_E -0.15 (crops) / -0.10 (AF boxes) log2; synthetic -0.2..-0.3.
- R52_0501 (owner's debug frame): blurred branches do not drag x_E (whole -0.25, edge tiles -0.16, push-pull -0.24); the *likely* comes from stage B. Whole-window x_E sits at the 0.40 px table floor on some texture-dominated or small boxes (R52_1325, R52_0562) where edge tiles read 0.55 / 1.79 px.
- Refit gives x_E stage-A weight ~0 (z_x_E -0.01, Lx -0.03): x_E acts only through stage B; no x_E variant can move pair agreement.
- Held out (5ax harness), judged crops (2452 pairs): every class-masked arm within -0.8..+0.6 of merged14n; Box Edges on edge tiles -4.1 [-6.3, -1.9] at ISO 1600-5000, Detail SNR on edge + texture -2.1 [-3.7, -0.6] there. Camera AF boxes (1242 pairs, 88 bursts, H none; m14n 73.0 vs crops C 91.6 -> 89.6, R 72.2 -> 66.8): Detail SNR on texture tiles +1.7 [+0.1, +3.5] (burst; scene [-0.2, +3.5]), ISO >= 6400 +4.1 [+0.2, +8.5]; push-pull + edge/texture Detail SNR + masked cutoff +2.0 [+0.1, +4.4] (scene); V -1.4 (CI +-6-9). 15 arms x 2 targets: chance level; pre-registered for the grown V (kill rules in the note).
- In-burst pairs barely see background masking (the background is constant in a burst); the use is display and absolute level. Predicted loss: backfocus with a sharp background inside an AF box.
- C++ spec `sharp_raw_classmap` with test vectors (`2026-10-20-pp-vectors.py`); numpy 190-254 ms per window.

## 5ba. Sharpness bias: score readings on EDGE + TEXTURE tiles only (eagle 2026-10-21; `notes/eagle/2026-10-21-sharpness-bias.md`, protos `2026-10-21-sb-*.py`)

Picks, N / G grades (G = 854 local part, supplementary) and stack words W **human**; u_geo **human-derived** (fit to picks); class maps, subject masks (YOLO) not labels.
- Readings moved by the class mask through one code path (control parity: es_n50 exact, x_E 5.7e-14, heatbox q75 2.2e-8; the subject-mode mask path and the box path differ by a level, e.g. fa_p 0.369 vs 0.348, so never mix paths).
- R52_0501 (card 2026-10-16, ISO 2500, AF box, shipped weights, frame alone): merged14n S 66.4 likely; EDGE + TEXTURE only 67.7 likely; whole subject mask 76.9 sharp (x_E -0.25 -> +0.06, fa_p 0.35 -> 0.60, tile75 0.242 -> 0.252). The drag (~10 points) comes from soft branch edges the class map keeps as EDGE (DEFOCUS is relative: >= max(3 px, 2 s_ref)). **Correction to 5az**: "blurred branches do not drag x_E" holds only for the class mask; the subject mask shows a +0.30 log2 drag.
- Front focus in the same burst (R52_0491-0517 is a focus sweep; 0495-0497 focus 24.3-25.2 m vs crow 27-28 m): a twig reads EDGE / TEXTURE, the crow DEFOCUS; the bias takes 0497 from S 24.6 very soft to 79.7 sharp (burst best). Subject mask: 8.0.
- Absolute (camera AF box, N + G 230 frames / 162 owner-sharp, 21 bursts, burst bootstrap): bias vs merged14n AUC +0.008 [-0.031, +0.046], level accuracy +5.7 [-1.5, +15.4], owner-sharp at soft or below -2.5 [-9.2, +2.4] pts. Subject ROI (no bias) vs AF box: accuracy +11.3 [+1.4, +25.4] (shipped weights), AUC +0.057 [+0.007, +0.095] (AF refit). Bias inside the mask vs mask: AUC -0.028 [-0.048, -0.009] (refit).
- Shipped merged14n on G's local AF boxes: 19 of 66 owner-sharp at very soft (N 2 of 96); the AF-box refit of stage B: 1 of 162 (shares then 5.7 % very soft). Cause is the absolute stage on AF boxes, not the background. Untested follow-up.
- Pairs (scene bootstrap): full bias killed on crops (P -6.4 [-13.9, -2.0]; its Detail SNR part H -2.3, P -4.3); FLAT-only rejection killed (crops H -3.5 [-9.2, -0.4]; AF C, < 1600, 1600-5000); box terms only neutral (crops +0.3, AF +0.0). Subject ROI vs AF box +1.7 [-0.4, +4.4] (C +1.9 [0, +3.6]); bias inside the mask +0.2 [-1.0, +1.3], V -4.2.
- Backfocus guard (u_geo C stacks, 109 frames >= 1 log2 off focus, 36 stacks): S up >= 10 on 15 frames (5 stacks) AF-box bias, 14 (4) FLAT-only, 0 Subject ROI, 3 (1) bias inside the mask. Over u_geo's level: 25 merged14n AF box, 33 bias, 13 Subject ROI. Second mechanism: removing FLAT sky raises per-area readings (ISO 25600 stack R52_9765-9776: S 33-49 -> 74-97 with FLAT-only rejection).
- Not-in-focus test: the relative DEFOCUS class never fires on a uniformly blurred target (0 of 3177 frames); the absolute count (fewer than k(n) = max(4, 0.01 n + 3.1 sqrt(0.01 n) + 1) EDGE + TEXTURE tiles narrower than 3 px, at least k(n) tiles proven >= 3 px) fires on <= 1.3 % of frames.
- Local park frames (758, AF box, shipped weights) shares: merged14n 29.8 / 29.6 / 18.5 / 22.2, bias 33.6 / 29.8 / 18.3 / 18.2, Subject ROI 35.4 / 27.3 / 17.2 / 20.2 (owner's expectation about 30 / 41 / 14 / 15).
- Verdict: no tile-selection bias ships on either target; the Subject ROI is the reading that removes the background. Kill rules for a re-test in the note, section 7.

## 5bb. Pair Rating: ranking whole bursts (eagle 2026-10-21; `notes/eagle/2026-10-21-pair-ranking-design.md`, protos `2026-10-21-pr-*.py`)

Picks **human** (scratch copies of H, C, P, R; low-ISO picks not read); simulated answers come from an owner model fitted on them.
- Owner consistency (in force, owner exclusions applied): triad cycles H 6/418 (1.4 %), C 0/90, P 0/10, R 57/798 (7.1 %);
  repeated frame pairs same/flip/decided-vs-tie/tie-tie H 42/1/4/2, C 149/3/6/1 (mostly across the bulk rerate), R 49/14/18/7
  (classic MAX_PAIR repeats of close pairs). Ties H 4.0, C 6.5, P 15.2, R 13.2 %.
- Owner model (Laplace evidence, strengths free per burst): Davidson **nu 0.6** (runtime NU 1.0), **lapse 0**. PPC: cycles 5.2 % sim
  vs 4.8 % obs, flips of decided repeats 19 vs 14 %, ties 11.8 vs 9.3 %; a 3-6 % lapse fits worse. Visible gap (owner picks the
  sharper frame with P 0.8) d = 2.52. 47 dense bursts: strength sd median 3.7, adjacent gaps quartiles 0.21 / 0.61 / 1.37.
- Hybrid-MST (read in full): GM EIG below one standard trial n(n-1)/2, MST batches only after it; our budgets are 0.3-0.7 standard
  trial, so Hybrid-MST = plain EIG there; coverage must be added. ASAP: sorting not clearly worse on SROCC in its own simulations.
- Rank mode (proposed): random spanning path, then max EIG (3-outcome I(y; d) by Gauss-Hermite) over never-asked, non-implied
  (P < 0.95) pairs; stop when every adjacent pair is P >= 0.9 or answered, cap n log2 n. Simulated answers per burst: n 3 2.7, 5 7.5,
  8 16.1, 12 32.1, 20 76.5, 30 144, 45 248, 60 355; visible pairs misordered per burst 0.26-0.45 (n 8-30), 1.37 at 60. Merge sort
  with a similar budget: 0.61, 1.38, 4.7, 11.2, 42 (n 8, 12, 20, 30, 60). Gap Pairs (6 answers): 2.8 / 6.8 / 17 and 2.6 / 6.7 / 15
  frames never shown (n 8 / 12 / 20). Coverage path, 5 % repeats, a lapse in the fit: no gain; fit NU 1.0: worse.
- Low-ISO set (real t2 design, simulated owner): full ranking (about 1410 answers) gives CI half-width 1.21-1.32 points vs 1.17-1.21
  for the 370 listed HT asks; discordant pairs are close and stay undecided. Amendment 1: listed pairs first, HT primary unchanged,
  full-order (P >= 0.9 labels) as a secondary, rerate refused, tranche-1 answers kept.

## 5bc. Low-ISO pair set: pre-registered result (eagle 2026-10-22; `notes/eagle/2026-10-22-lowiso-pairset-result.md`, protos `2026-10-22-lr-*.py`)

Picks **human** (owner, lowiso-raw-2026-10-20 t1 + t2, Rank mode, read once); arm orders, GD, BO **no label**; R pair-fit u **human-derived**.
- Census: 155 items, 825 frames, all ISO 100-1250; 1283 answers in force, 300 ties (23.4 %; eig 29 %, cover 18 %, listed 23 %;
  listed disc stratum 28.7 %, random 20.0 %, above the 21 / 13 % sizing assumption); 22 motion-marked frames, 43 skipped frames
  (17 in Preview), 0 unratable bursts, 29 undo. Listed 378, first-answered 350 (268 strict); 26 lost to skips. Primary: 260
  strict listed field pairs, 134 items. Rank stop: 143 recomputed, 133 review rows. Per-item tie share median 0.06, p90 0.57.
- Harness rebuilt (B / C fit readings rescored); 5ar / 5at rules 1-2 reproduce exactly (262 / 29).
- Primary HT X - J: A -1.2 [-2.5, +0.0], B -1.5 [-2.8, -0.5] (98.3 % lb -3.1), C -1.2 [-2.5, -0.0] (98.3 % lb -2.8); S +0.4
  [-4.1, +5.1]; agreement J 82.9, S 83.3, A / C 81.7, B 81.4. Verdict as registered: **C passes rules 1-4 and replace**; B misses
  replace by 0.1; A fails rule 2. Full order (A2): A -0.9, B -0.9, C -0.4, S -0.3 (no A3 flag). Scene proxy (44 clusters): C lb
  -2.4. All RAW-only arms sit about 1.2-1.5 below J: non-inferior at the 3-point margin, not equal. S ties J on fresh field
  bursts (fit sets: J +2.3), so rule 2's premise did not repeat.
- Exploratory: owner ties follow the frozen J gap (tie 32 / 25 / 13 % by tertile, AUC 0.63), weakly GD gap (0.57), not BO
  (0.50). Strict pairs: GD - J -4.0 [-7.2, -1.1], BO - J -13.5 [-17.8, -9.4]; in J's smallest-gap tertile GD -7.4, BO -13.7. "J
  unless smallest J gap, then GD / BO": -2.2 / -4.0. Only 17 of 300 ties are ordered by the other answers (n too small). GD / BO
  as tie-breakers: not supported. Ties are pair information (sub-visibility difference), not model noise.

## 5bd. focusdb: static-subject focus bursts per noise band (eagle 2026-10-22; `notes/eagle/2026-10-22-focusdb.md`, `analysis-scripts/focusdb/`, proto `2026-10-22-fd-smear-synth.py`)

Classes, roles, flags **agent**; owner motion marks and verdicts on low-ISO list items 34 / 55 / 56 **human** (scratch copy of
`pairs-lowiso-state/picks.csv`; the motion-screen variant was chosen while looking at them: not held out). Local roots only
(SSDs away): 7538 unique frames, 773 bursts, 406 screenable (>= 4 one-box frames), all R5 Mark II.
- Shipped Burst Registration alone (+-120 px search, NCC gate) registers < 75 % of frames in 217 of 406 bursts: hand-held framing
  moves more, and strong defocus drops the template NCC under the gate (park b290: soft frames NCC 0.60 at < 30 px shift). A
  camera-JPEG phase correlation at 1/4 scale over 2048 px as second centre and fallback placement fixes it (MEAS_V m3).
- sn_ref bands (rule b1, PROVISIONAL): fixed cut 1.70, median split below, 3 equal-count above: 1.1 / 1.7 / 2.9 / 4.9 (125 / 114 /
  53 / 61 / 53 bursts; ISO 100-640 / 400-1250 / 1250-3200 / 4000-10000 / 10000-25600). line_ok passes on 394 of 406 middle frames,
  even at ISO 100; body slope R5 Mark II a / ISO 0.00264.
- Burst-relative sector smear (G1 x G2 power per 8 sectors, log ratio fit c_band + p cos 2t + q sin 2t): synthetic 0 of 360
  defocus frames flagged; L 12 px found at ISO 400 / 3200 (4/4, 3/4), not at 12800 (1/4); L 8 px never. Real tripod sweeps
  (agent-static): burst-median reference floor 0.38 log2 (25 % flagged at 0.4); nearest-3-in-Green-Detail reference, bands
  0.05-0.14 cyc/px: frame AUC vs owner marks 0.69 (sweeps) / 0.72 (unmarked set frames). Shipped s2 (amp >= 1.0, z >= 6, block
  NCC < 0.80): 11 of 19 measured owner-marked frames flagged, 26 % of 718 unmarked set frames (mostly flying / turning birds).
  The relative form beats the single-frame one (5ap) but stays weak.
- Owner verdicts reproduced: 34 motion-pool (9/9), 56 motion-pool (flying bird, 10/12), 55 mixed with its static rest
  rejected-low-contrast (cutoff median drop 0.07 log2).
- Profile rules: Green Detail scale from W_TERM (dA <= 0.28 as sharp, >= 0.63 visibly soft); cutoff 0.25 / 0.5 log2. Spearman
  over all frames is a bad agreement test (soft-frame order is noise, pinned cutoffs tie): 104 of 235 profiled bursts rejected on it at 0.5;
  sharp-vs-soft pair concordance (>= 75 % of cutoff-decided pairs) leaves 13 disagreements.
- fd_mm traces of in-camera brackets jitter back by up to ~1 step (5.3 px vs median 7): a strict monotone test fails them; near-
  monotone = |Spearman| >= 0.9 and no fall-back beyond one median step (direction not flipped). The tag stops a few frames before
  the end of long bursts (NaN tail).
- First build: clean 70 sub-bursts (44 bursts, 26 fd splits), motion pool 257, low-contrast 132, pulsing 27, disagree 13, other 8,
  jumpy 4. 13.3 frames/s at 8 workers (decode + registration + readings).
- Second request (2026-10-22): owner overrides file (`overrides.csv`, **human**: exclude R52_4335, R52_4355, R52_9558 -> 3
  unsplit clean bursts to owner-excluded) and a subject-ROI rescreen (s6, YOLO11m-seg exact headless, 0.3 s/frame). 49 of 153
  rejected bursts have a subject that moves little (mask IoU median >= 0.8, min >= 0.6, size ratio <= 1.3, residual move <= 0.25
  of its size); the G1 x G2 readings inside the feathered mask turn 2 ISO 25600 sweeps with an empty AF box (Green Detail ~0) into
  smooth profiles (masked z 6.7 -> 146 -> 6) and 4 clean-subject sub-bursts; 47 stay low-contrast (AF held). Smoothness must skip
  steps between frames both deep on the noise floor (ln(z + 0.1) swings 1-3 units there).
- Owner review (2026-10-22, **human** verdicts in `overrides.csv`): the fd tag sits ~2 steps off on the first frames of card
  sweeps (531 -> 543 -> 533 px): leaving the first 2 frames out of the near-monotone test turns 6 sweeps into stacks (p7). The
  AF-box read of stack 101EOSR5 R52_3946 peaked on another object (fd 8346-8383 mm) while the subject peaks at 8064-8098 mm:
  the owner's "back half has no sharp frame" was the read point, not the splitter (43 pairs, all anchored). A 240 px square
  chosen by the largest through-burst range of the G1 x G2 detail z recovers 8 of 10 owner-named stacks at ISO 25600
  (stack0929, mostly at the AF box centre: the 480 px crop diluted it); 2 have no square above z 10 in 1440 px. Forced
  inclusions failing the unchanged rules: 4 of 9 (jumpy 2, low-contrast 2; one is a pinned cutoff, one a subject with no
  visible change).
- Pair set from the clean pool (s8, 2026-10-20, PAIRSET_V ps1): `<magpie-data>/pair-sets/focusdb-<date>.json` plus a blind agent-label side file
  `-labels.csv`; 88 items (clean 82, clean-subject 6), 693 pairs (sharp-soft 448, soft-soft 176, sharp-sharp 69; 291 with dA gap < 1,
  mostly soft-soft); crop pinned on the best sharp frame at the read region; later runs extend the latest set (earlier items verbatim).

## 5be. Gemini sharpness commits 5659309..e9bc7a7 (eagle 2026-10-24; `notes/eagle/2026-10-24-gemini-math-review.md`)

Pair picks, N, debug-zip verdicts **human**; u_geo **human-derived**.
- Edge sigma vs u scale: a uniform disc of diameter D has LSF sigma D/4 (numeric, D 1/3/6). merged18-24 compared raw ew_s with
  equal-disc limits (2-octave lenient). merged25 (01c513e, not merged) uses u = log2(4 ew_s) + hypot limit, no se discount.
- The order-stability table (1478 pairs, 73.68 %) came from the frozen merged11z score file without ew_*, tdf, tdm, sn_ref: blind
  to merged17-24. 1415a70 / CADG gains: in-sample or set-label oracle on 45k focusdb verdict-expanded pairs. Wiener k attenuation,
  the se discount and the raw-sigma anchor are credits that rise with noise.

## 5bf. Level-reading study: which reading carries the absolute level (eagle 2026-10-24; `notes/eagle/2026-10-24-level-reading-study.md`, scripts `<magpie-data>/eagle-level-study/`)

u_geo **human-derived** (59 H + C stacks, 823 frames, all f/5.6, readings recomputed from RAWs at 01c513e on the pair crops);
N **human** (134 local frames, AF box); scenes **agent**-inferred (18).
- In-focus (D < 2 px, 73 frames, 40 stacks) floor spread across stacks after a log2 sn_ref regression, in octaves of blur
  (resid sd / near-focus slope): ew_s 1.28, x_E 1.36, cut 0.92, fa_p 1.10, fa_tile75 0.64, tdf 1.36, tdm 1.34, es_n50 1.20,
  one-frame stage B 0.96, glued own stage A+B 0.87 (burst-relative u_hat 0.50). Floor residuals are shared across readings
  (rho 0.4-0.97; ~0 with the stack's F): a per-stack common cause (content or the u_geo px scale), not averageable.
- Hard cross-stack AUC D < 2 vs D 3-8 px: 0.73-0.87 for every reading (best fa_tile75 0.866, stage B alone 0.863, ew_s 0.815, cut
  0.803); inside a stack 0.92-0.98 (ew_s 0.78). Easy AUC (D > 3): cut 0.931, glued 0.944; sn_ref alone 0.79 (ISO confound).
- ew_s: log2 ew_s = 0.41 + 0.23 u_geo; D 1.4-2 px median 1.35 px (q10 0.40, q90 2.02), D > 12 px 3.01; quadrature k runs to its
  bound (30 vs disc 4). 4 ew_s puts the median in-focus frame at 5.4 px. LOSO inverse resid sd 1.8-3.8 octaves. Pinned at the
  0.40 px floor: 9 of 65 in-focus, 18 of 411 at D > 12 px, 24 of 96 N human-sharp: the floor is no sharpness proof.
  **ew_s cannot carry the level** (in-stack order only); in a joint model it adds 0 (hard AUC 0.831 without vs 0.829 with).
- Correction to my review section 5: raw_cut is best only on the easy split; near focus it is no better than others (agrees 5ap).
- Shares by u_geo band, sharp / at least likely (%): merged24 rule D < 2 81/96, D 3-6 43/74, D > 6 20/39; merged25 26/37, 12/24,
  5/10; pilot joint one-shot ridge on u_geo only (LOSO scene, lambda 3) 41/75, 7/30, 1/4; hard AUC 0.829, within-stack rho 0.90
  (45/59 >= 0.8 vs shipped u_burst 56/59). Shifting the limit +0.25 octave: 55/84, 16/43, 1/7.
- N AUC sharp vs rest (134): all readings 0.65-0.80, CIs overlap (stage B alone 0.791, glued 0.799, ew_s 0.725).
- Open: aperture term untestable (all f/5.6); content vs u_geo-scale cause of the shared floor; pair rows in the joint fit.

## 5bg. Motion in the rating: shipped rule review, Smear Check design (eagle 2026-10-24; `notes/eagle/2026-10-24-motion-detector-design.md`, protos `2026-10-24-edge-rose.py`, `2026-10-24-directional-edge-width.py`, scripts `<magpie-data>/eagle-motion/`)

Labels: motion **human** (owner Pair Rating Motion marks lowiso 23 + val2 1, key-5 tags still local 18 of 97, near-miss
`motion` grade 5, diag R52_0009: 48 rows / 45 frames, 39 at ISO < 1600, 8 at >= 6400); negatives **human** near-miss graded
non-motion (field 135) and **human-derived** tripod stacks H + C (823, sharp/soft by owner pair win share). Sharp = one-frame
S (track.measure, motion cap patched off). Not held out (design-time rows).
- Owner motion rows reading Sharp with no cap: 40 of 48. Shipped rule (JPEG box_mb >= 0.2 & min es < 0.135 | blur_px >= 30)
  leaves 27 at Sharp and caps 10 of 360 non-motion Sharp frames.
- The shipped cap never runs on user boxes, subject zones or pair crops: track.measure's row has no box_mb (checked).
- Blur Meter arm: +1 motion row, +115 false flags (5 of 7 field-sharp at ISO < 1600). Remove from the cap.
- es = |grad| / local range is contrast-normalised; 0.135 is an absolute worst-axis width in px (not contrast); it carries the
  specificity (mb >= 0.2 alone: field-sharp 10/96 flagged, with it 0/96). Fixed 40-grey floor: on the RAW grey at ISO >= 6400
  the selected "edges" are noise (sharp max-bin es 0.40-0.46 vs 0.22 at 1600-5000).
- JPEG input: static box_mb median 0.126 / 0.055 / 0.027 (ISO < 6400 / 6400-25600 / >= 25600); grows with box_std (0.030 /
  0.055 / 0.111 by tertile); ISO 25600 burst R52_9743 flagged on JPEG (one steep bin), not on the RAW grey. Same rule on the
  RAW Scoring Tone grey (full decode): motion 20/48 vs 19/48, static flags 16 vs 29 of 823.
- KILLED: per-orientation RAW Edge Width (G1 x G2 energies per 45-degree bin, ellipse, joint jackknife): AUC motion vs
  field-sharp 0.51 [0.35, 0.66]. Energy-weighted widths read content (texture-state windows); per-bin jackknife se under-reads
  at the table ends. Synthetic: L >= 8 px found at ISO 1600, not at 12800.
- Principle (derived, confirmed): the PSF bounds the STEEPEST edge of each orientation; content only widens. Steepest-edge
  statistics carry motion; mean/energy widths carry content. Remaining one-frame ambiguity: an orientation with no sharp
  scene edge. Co-located comparison (48 px blocks holding both orientations of a pair, p90 es per block and bin) cuts
  static flags 44 -> 14 of 823 vs the per-bin global form at similar recall (15 vs 16 of 48).
- Pick, Smear Check *(proposed)*: arm S (shipped rule on the RAW grey, noise-scaled floor) OR arm R (co-located Edge Rose,
  DELTA = log2(100/74) = 0.434 octave from the Sharp band, bootstrap z >= 3): 19 of 40 motion rows left at Sharp, 11 of 360
  non-motion Sharp frames capped (shipped 27 / 10). Case 9 (R52_0004) not capped; R52_0009 capped by arm S (arm R A 0.39 z 4.1).
- Limit: 0 of 8 motion rows at ISO >= 6400 seen by any single-frame anisotropy reading; low-ISO misses are anisotropic but
  below DELTA (R52_3393 A 0.26 z 6.7) or isotropic. Those rows read S 92-100: a level-reading problem (5bf), not detection.
- Open: es_lim calibration (steepness at the system limit, to replace 0.135); tone-slope noise floor from the noise line;
  owner relation labels (labels-todo.txt) as the held-out test; camera shake in the 400 mm tripod stacks (counted as false).

## 5bh. MTF Score: natural-edge e-SFR on the RAW greens vs the system MTF (eagle 2026-10-24; `notes/eagle/2026-10-24-mtf-score-design.md`, proto `2026-10-24-mtf-score.py`, scripts `<magpie-data>/eagle-mtf/`)

u_geo **human-derived** (59 stacks, 823 frames, f/5.6); N **human** (134, AF box); diag **human** (50, camera AF box, checks
only); motion rows **human** / static **human-derived** (motion study rows, 1119). No agent labels.
- Units (checked): f[cy/px] = f[lp/mm] x pitch[mm]; R5 II 30 lp/mm = 0.132 cy/px, Nyquist 114 lp/mm; 24 MP FF 30 lp/mm =
  0.179 cy/px. Gaussian MTF50 = 0.1874/s; disc MTF50 = 0.7052/D (equal-MTF50 disc D = 3.76 s vs 4 s by LSF moment). R5 II
  system MTF50 (pixel box x 4-spot OLPF d 1 px x exact polychromatic diffraction) 0.280 / 0.252 / 0.229 / 0.202 cy/px at
  f/2.8 / 5.6 / 8 / 11. Olaf lens-only 30 lp/mm guidelines at pixel-level scaling (f/5.6): 0.5 / 0.3 / 0.2 = defocus D 3.5 /
  4.7 / 5.3 px = system-ratio 0.61 / 0.50 / 0.46; shipped band edges (S 74 / 45 / 28) = ratio 0.86 / 0.66 / 0.46, owner line
  D_tot 3 px = 0.71. Olaf's "very sharp" sits at the shipped likely edge.
- Estimator (checked synthetic): split-plane ESF at true positions, 0.25 px bins, cross MTF^2 = Re(F1 F2*)/(F1(0)F2(0));
  MTF50 by a fit of exp(-ln2 (f/f50)^p) to MTF^2 (first crossing is biased -0.35 octave at C/sigma 5). Recovery within 2 %
  at C/sigma 25, sd 0.15-0.37 log2 at C/sigma 5 over 32 px.
- **Envelope = system ceiling** (real edges, SNR >= 20, sd <= 0.15, n 1094-1099): ratio to system MTF50 q99 0.88-0.95, max
  1.05; MTF(0.25/0.375) at the envelope 0.46-0.52 / 0.27-0.29 vs model d 1: 0.51 / 0.22, d 0.8: 0.57 / 0.32: OLPF d 0.8-1.0 px
  (inferred, mostly one frame). The physics model is right; the lens at f/5.6 reaches it on some edges.
- **Level: killed as a standalone level.** Coverage 52-78 % below D 12 px (cannot-measure 27-45 % in focus). Hard AUC D<2 vs
  D 3-8 cross-stack 0.77-0.86 (best SNR >= 8 variant 0.861 [0.745, 0.942], 289 frames); on its own frames the MTF reading is
  below ew_s / cut / stage B. Floor spread 0.98-1.31 octaves, residuals shared with ew_s / cut / stage B (rho +0.2..+0.73):
  the content offset survives (edge SFR = MTF x edge-profile spectrum, a lower bound only). u_mtf_tot - u_geo +1.07 near
  focus, -0.61 past 12 px (slope ~0.6). N AUC 0.64-0.68 (< 0.74). Physics bands (0.71 / 0.50 / 0.35): fail the level-study
  criteria with either window. As Joint Level inputs: hard AUC -0.008..+0.008, no gain.
- Texture: path A (spectrum vs assumed alpha 2) within-stack rho +0.21 on texture-only boxes: killed. Path B (ridge on
  texture readings, label = edge u_mtf, LOSO): held-out residual 0.87-1.14 log2, no transfer to N / diag, inherits the label
  offset: killed. tex_r2 (cross band 0.07-0.11 / 0.02-0.04 cy/px) has the smallest floor (0.49 octave) but rho pooled +0.21.
- Motion: directional-MTF arm (steepest credible edge per 45-deg bin, orthogonal pair, DELTA log2(100/74), z 3) leaves 36-40 of
  40 motion-at-Sharp rows and caps 23-70 of 360 non-motion Sharp (Smear Check 19 / 11); OR with Smear Check saves <= 3 rows for
  23-91 more false caps; 16 px global falsely detects Case 9. Killed; Smear Check carries the runtime. Cause: sparse edges
  (undecidable 28-34 of 40), content anisotropy, per-edge bootstrap sd blind to content scatter.

## 5bi. Box Shrink (Wiener) strength at high ISO: Gemini's k law measured (eagle 2026-10-24; `notes/eagle/2026-10-24-wiener-review.md`, proto `2026-10-24-wiener-line.py`, scripts `<magpie-data>/eagle-wiener/`)

u_geo **human-derived** (59 H + C stacks, 823 frames, level-study boxes); N **human** (134, AF box); pairs **human** (1478);
diag verdicts **human**. Recomputed from RAWs at 950c1ad. H = lossless RAW; C, N, diag R52_0491 / 0517-0524 = C-RAW.
- Filter: crxfast_shrink_hf = per-coefficient empirical Wiener g = clip(1 - k v gain2 / E3x3, 0, 1) on the L0 5/3 bands of
  each Bayer plane, v from the Frame Noise slope + Dark Strip. Feeds only rb_* (fa_p, fa_tile75, es_n50, rb_tiles); not
  ew_s / x_E, tdf / tdm, raw_cut, box_mb. numpy copy reproduces crxfast k 1 exactly (R52_0491).
- **Library View "RAW" picture = pruned decode** (libview._grey -> box_grey without shrink): no L0 at all; it erases lashes /
  hair at any ISO. libheat draws k 1 regardless of the score's k (shrink_plan called without full).
- e61adc4 law k = max(0.35, 1.70 / sn_ref) above 1.70, stacks >= 6400 (28 stacks, 632 fr), paired vs k 1: es_n50 AUC D<2 vs
  D>3 0.725 -> 0.599 (-0.123 [-0.202, -0.051]), within-stack rho 0.57 -> 0.22; fa_tile75 coverage 298 -> 136 (AUC 0.883 ->
  0.851); fa_p n.s. Readings rise more on defocused than in-focus frames (es_n50 +0.070 vs +0.046): a noise credit.
  In-focus >= 6400 frames with no edge tile: k1 5, gem 9 of 20. N fa_tile75 pooled 0.863 -> 0.728. R52_0518 box p
  0.997 -> 0.116. Pairs (shipped weights): k1 vs gem p_blur3 +0.2 [-0.2, +0.7] (9 flips +6/-3, top-5 4 flips +3/-1), S +1.0
  (scene CI +0.0, +2.1).
- k 2 vs k 1 at >= 6400: es_n50 +0.043 [+0.020, +0.065], fa_tile75 common frames -0.032 [-0.074, -0.003], N fa_tile75 0.765;
  pairs p_blur3 +0.1, S -0.5. Mixed: not a default. k 0 (no shrink): es_n50 -0.183, fa_tile75 coverage 77 of 632.
- KILLED: Oriented Wiener (max of 4 oriented 5-tap energies, k 1.61 for equal white-noise leak): within +-0.005 of k 1 on
  every reading; synthetic line retention equal to box3 at equal leak.
- Synthetic (1-px line, c/sigma 2): L0 energy kept 0.19-0.32 at k 1, 0.51-0.62 at k 0.5; white-noise leak 0.072 vs 0.309.
- Verdict: keep k 1 at every ISO (revert the law). At >= 6400 the green-pair Detail SNR (tdf 0.859, tdm 0.836 AUC, no shrink)
  beats every box arm except fa_tile75 on its 298-frame subset.

## 5bj. Eyelash debug R52_0491: the level model, not the lashes (eagle 2026-10-24; `notes/eagle/2026-10-24-eyelash-debug.md`, proto `2026-10-24-line-width.py`, scripts `<magpie-data>/eagle-eyelash/`)

Diag verdicts **human** (owner, checks only); all readings agent measurement, recomputed at 5659309 and HEAD 90883a9.
- 0491 (ISO 5000, C-RAW, f/2.8, burst of one, camera AF box 284 px, eye area 23 %, lashes ~4 % by eye): every stage up to the
  box readings is normal for an owner-sharp eye box (fa_tile75 0.180, 22/49 tiles all on the eye, es_n50 0.154, tdf 1.51).
  First wrong stage = the absolute level. 5659309: one-frame u = stage-B prior 1.470 + 0.291 (Ln 0.67) + 0.178 (z_t75 -0.51)
  + 0.015 (x_E missing: own_ok contam 0.968 < 0.97) = 1.953, S 29.7; Detail SNR / es_n50 / fa_p weigh 0 alone (stage A is
  burst-centred). Same prior puts owner-sharp 0031 / 0032 / 0348 / 1145 / 1343 / 2193 at S 25-46: regression to the mean.
- HEAD merged26: S from log2 max(0.9, airy, ew_s 2^-min(se,0.5)): ew_s (sd) vs D_PIX (disc); S 100 whenever s_eff <= ~1.3 px
  sd. 0491 ew_s pinned 0.40 -> 100; owner "kinda soft" 0522 100; **owner-soft 0805 98.6 at k 1** (18 under Gemini's k only
  because its tiles vanish): the Box Shrink k 1 revert fails Case 3 unless the level fix ships with it.
- C-RAW at ISO 5000: L0 HL step ~20 DN vs HL noise sd ~136 DN: no loss (derived). Catchlights unclipped (8127 / 16383 DN).
- Small-block G1 x G2 fine/mid max: picks catchlights (point sources), not lashes.
- Line Width (proposed; oriented g'' x along-Gaussian sd 3, gamma 3/4 -> sigma_sel = line sd, z >= 5 on the noise line):
  synthetic noiseless 0.53 / 1.24 for sd 0.5 / 1.2 (expected 0.58 / 1.23), noise only 0 lines. Diag q10: 0491 1.04, owner-sharp
  eyes 1.05-1.39, owner-soft 0805 2.39; 6/6 owner in-burst orders right (not a validation). Lashes read 0.9-1.1 px, catchlights
  0.5-0.7 px. Open: test as a Joint Level input on u_geo stacks / N / pairs (kill: no paired hard-AUC gain, floor >= 0.64 oct).

## 5bk. Protocol audit, Content Router, per-path Joint Level, noise rule (eagle 2026-10-24; `notes/eagle/2026-10-24-protocol-audit.md`, proto `2026-10-24-content-router.py`, scripts `<magpie-data>/eagle-audit/`)

u_geo **human-derived** (59 stacks, 823 frames); N **human** (134); picks **human** (H 1108, R 902, C 323, P 47 decided); diag
**human** (checks only); contact-sheet content labels **agent**; scenes **agent** (59). RAW Box readings at Box Shrink k 1.
- Reliability for the one-shot level (hard AUC D<2 vs D3-8 cross-stack / floor oct / N AUC): fa_tile75 k1 0.891 / 0.70 / 0.853
  (cover 59 %); es_n50 k1 0.837 / 0.91 / 0.694 (0.976 / 0.925 below 6400, 0.684 at >= 6400); raw_cut 0.803 / 0.92 / 0.742; Band
  Ratio (tdf - tdm, z_f >= 3: noise and contrast cancel) 0.810 / 1.03 / 0.831 (cover 50 %); fa_p 0.815 / 1.25 / 0.742; ew_s 0.815
  / 1.28 / 0.725; tdf / tdm 0.785 / 0.734, floors 1.35 (best in-stack order, poor level); class-masked 0.77-0.80; lum_z2 0.810 /
  1.70; Empty Target L 0.589 (content gate); ew_se 0.445 (no blur information); 5az masked cutoffs defective on 480 px crops.
- Content split: the same readings lead on edge and texture stacks (differences inside CIs); ISO band is the real stratifier.
- Box size: within-frame slope per doubling of side tdf +0.20, tdm +0.14, tdfT/F +0.27 log10 (derived +0.30), cut +0.03 (+0.11
  at >= 6400), box readings / ew_s ~0. Fitted models' size bias <= +0.16 octave at 192 px.
- Noise bias at fixed blur (scene FE + piecewise u_geo + Ln): tdm -0.56 [-0.90, -0.31] log10/Ln (derived -0.602: SNR ~ 1/sigma^2),
  tdf -0.35, tdfT/F -0.5, cut -0.34, ew_s -0.32 (reads sharper with noise), yT -0.36, yE -0.19, es_n50 +0.26, fa_tile75 +0.024,
  fa_p -0.02 (none). u_geo floor F: log2 F = 0.04 + 0.47 Ln [0.16, 0.81] (59 stacks) vs shipped BETA 0.12.
- Content Router (k(n) noise-tile count, signal share of EDGE vs TEXTURE tiles at 0.5): stable in stacks (median 100 % on one path,
  48/59 >= 0.8); agrees with eagle's blind visual labels 36/60 (kappa 0.34, leans texture); unreadable = 59 frames, all ISO >= 6400
  and D > 6 px. **Routing in the score killed:** hard -3.2, blend -2.9, pooled -3.7 points vs merged25, kill cells H, H >= 6400.
- Joint Level held out (k1, classical calibration u = (u_pred - c0)/c1, which fixes ridge regression-to-the-mean: uncalibrated D<3
  29-38 % sharp): single JL, no direct Ln, de-biased readings, BETA 0.12: stack criteria all pass (D<3 59/80, D3-6 19 % sharp, D>6
  6 % s+l, D>12 93 % vsoft), hard AUC 0.859, N 0.713 [0.61, 0.86], 0/96 sharp at vsoft, pairs 79.4 vs merged25 81.3 (-1.9 [-3.7,
  +0.4]), no kill cell, top-5 flips 66 (+33/-33). Direct Ln: N 0.737, JL2 (pair rows) 80.6 (-0.7 [-2.2, +1.1]); without Ln the pair
  rows give nothing (-1.9). BETA 0.47: 2 criteria fail (D>6 12 % s+l). merged25 (k1): 3 criteria fail, N 0.546.
- Diag (checks): every Joint Level arm puts owner-sharp 0031/0032/0348/1145/1343 at soft-vsoft and 0491/0608/2193 at soft; merged25
  sharp on them but S 99 on owner-soft 0805 at k1. Stacks + N and diag disagree on the level of small low-contrast boxes at ISO
  3200-6400 (content floor); owner decision.

## 5bl. Joint Level v2: Line Width in JL, per-frame noise ceiling, unreadable at most soft (eagle 2026-10-25; `notes/eagle/2026-10-25-joint-level-v2.md`, protos `2026-10-25-resolvable-blur.py`, `2026-10-25-point-width.py`, scripts `<magpie-data>/eagle-jl2/`)

u_geo **human-derived** (59 stacks, 823 fr); N **human** (134); picks **human** (2380 decided); diag **human** (checks only); scenes
**agent**. All readings re-measured from the RAWs at main d5594b9 (Box Shrink k 1 native, GATE_V g21): equal to the audit's k 1 arm to 0
on every reading (es_n50 present on 40 more frames); numpy cross-spectrum oracle = library raw_cx to 5e-11.
- **Line Width in JL: KILLED** (pre-set rule). Reading alone (q10 of selected sd over z >= 5 line px): cover 93 %, hard AUC 0.784
  [0.65, 0.89] (< 1600 0.878, 1600-5000 0.916, >= 6400 0.588), floor 1.45 oct (rule: < 0.64), N AUC 0.811. At >= 6400 noise makes
  false thin lines: D > 12 px stack frames read 1.34 px vs in focus 1.45. In JL: paired hard AUC +0.0006 [-0.008, +0.008]; pairs -0.5
  vs JL (kill cells R, C < 1600); N AUC 0.715 = JL; diag unchanged or lower (0491 32 -> 27). N sharp median 0.95 px, slight 1.28.
- Point Width (catchlights) by Hessian scale selection: biased below ~1 px sd on the pixel grid (misses s 0.4/0.7); needs a sub-pixel
  moment fit. Not used.
- **Resolvable Blur** *(proposed)*: D_n = 4 sqrt(1 / sqrt(I)), I = sum_j 16 pi^4 f_j^4 n_j s_j^2 / (2 s_j N + N^2) (pair Fisher
  information on the Gaussian blur variance, d' = 1), s_j = c0 f^-2 M_sys^2 (c0 from bins 1-2 of the frame's own G1 x G2 cross
  spectrum), N from the frame's noise line (sum w^2 (a m + b)); u_lim = log2 hypot(D_PIX, airy, D_n). Synthetic: simulated d' 0.98 /
  1.00 / 0.69 at sigma 10 / 40 / 120 DN; slope d log2 D_n / d log2 sigma 0.07 -> 0.89 with noise (0.5 near SNR 0.3 at Nyquist); D_n
  ~ A^-1/4, falls with contrast. Real: in-focus stack D_n 0.12 / 0.23 / 0.49 px (< 1600 / 1600-5000 / >= 6400 pair crops), diag
  eye boxes 0.26-0.93. Bins 2-5 for c0 failed blur independence (D > 12 / in focus 3.8x); bins 1-2: 1.43x, within rho +0.90.
- **The 0.47 floor trend is an artifact.** Stack floor F medians 0.90 / 0.92 / 0.96 px by ISO band; Theil-Sen slope 0.01 [scene CI
  -0.02, 0.21]; OLS 0.47 carried by 10 stacks with F 3.5-12 px (9 H at >= 6400), vertex inside the sweep, F not noise-driven (scene
  H4: ISO 6400 F 12.3, ISO 51200 F 0.92); without them slope 0.00. Ceiling predicts hypot(D_PIX, D_n) medians 0.91 / 0.93 / 1.00
  (Theil-Sen 0.08, OLS 0.10) with no fitted constant (D_PIX = median F by construction; the test is the rise, +0.13 oct predicted
  vs +0.09 measured). Neither BETA 0.47 nor 0.12 is supported by the robust floor.
- Held out (JL de-biased, calibrated): stack criteria all pass with BETA 0.12; with the ceiling D < 3 s+l 77 % (1 fail; >= 6400 near
  focus 30 % sharp / 45-55 % s+l with either limit: a reading problem). Hard AUC 0.859 [0.79, 0.93] (>= 6400 0.633). N 0.715, 0/96
  sharp at vsoft. Pairs 79.2 vs merged25@k1 81.3 (-2.0 [-3.8, +0.2]); kill cells H and H >= 6400 (-3.6 [-6.1, -0.1]); top-5 66 flips
  (+33/-33). Ceiling moves S only (rank unchanged); by S JL 77.5 % (0.12) / 75.7 % (ceiling) vs merged25 69.4 % (813 ties).
- Unreadable (router): 59 pair frames (58 at >= 6400), 0 N, 0 diag; all 57 stack ones already very soft: "at most soft" changes no
  frame here. A Detail SNR proxy (tdf, tdm < log10 3) disagrees (92 extra flags): the rule needs the 5az class map.
- Diag (checks): no arm moves owner-sharp 0031/0032/0348/1145/1343/2193 out of soft/very soft; 0491 soft (JL); the ceiling adds
  0-0.1 oct there (D_n 0.26-0.56 px). The stacks + N vs diag level disagreement stands.

## 5bm. Eye-box conflict: content floor, Content Augmentation, Verified Line Width (eagle 2026-10-25; `notes/eagle/2026-10-25-eye-box-conflict.md`, proto `2026-10-25-verified-line-width.py`, scripts `<magpie-data>/eagle-eyebox/`)

u_geo **human-derived** (59 stacks, 823 crops); N **human** (134); picks **human** (2380); diag + card frames 0009-0014 / 0055 **human**
(checks only); owner card 101EOSR5 (2286, portraits, RF 70-200 f/2.8, ISO 1600-6400): **owner statement, card level** ("mostly sharp,
some motion"); Oct 21 saves (69, birds / mice): **owner-saved**; content labels, co-focal check, scenes **agent**. Owner decision
2026-10-25: "Diag wins".
- Composition: 0/59 stacks and 0/13 N bursts hold faces / skin (agent visual); crops 480 px, N boxes median 943, eye boxes 135-284.
- Eye boxes vs in-focus stack crops: low-band G1 x G2 SNR log10 2.85 vs 3.79; low-band exponent alpha 3.52 vs 2.39; no thin
  high-contrast lines. JL v2 gap 1.17 oct = es_n50 0.57 + raw_cut 0.51 + fa_tile75 0.26. On the card, face boxes every arm reads sharp
  are glasses rims (agent).
- Stack sub-windows (10,699; co-focal = window's own through-focus peak on the crop's in-focus frame, 51 %): in-focus 160 px windows
  read u +0.25 median vs crop (240 px +0.08); 26 % read above the eye boxes' JL u 2.14; lowest content-SNR tercile +0.6 oct. Fixed-blur
  slopes per decade of low-band content SNR / per doubling of side: raw_cut +0.55 / +0.21 log2, tdf +0.65 / +0.26, tdm +0.85 / +0.26
  (derived +1 / +0.30), fa_p, fa_tile75, es_n50, Band Ratio ~0 / ~0. Within-frame window spread: raw_cut 0.42, es_n50 0.45, Band
  Ratio 0.49 oct.
- KILLED: free-slope spectral shape fit (power law x Gaussian blur): hard AUC 0.626, within rho 0.30 (disc blur past cutoff = alpha-5
  envelope; defocus goes into alpha). Band Ratio puts eyes at the 35th pct of in-focus crops (N AUC 0.831) but covers 50 %.
- Content-SNR de-bias (slopes above, replaces Ln de-bias): pairs 80.1 (-1.2 [-2.7, +0.4]) vs merged25 81.3, H cell -1.4 n.s., kill
  C < 1600; eyes move <= 4 points except 2193 22 -> 40.
- Content Augmentation (co-focal windows in the level fit, parent u_geo) + Band Ratio: stack criteria all pass (66/83, 22, 7, 88), hard
  AUC 0.865, N 0.761, N human-sharp 94/2/0/0; pairs 78.6 (H -6.0 [-7.6, -4.6] kill); eyes 28-46 (from 16-33); 0805 9.
- Verified Line Width (cross-plane sign + z 2.5 check per line px): removes 10-20 % of line px; at >= 6400 D > 12 px frames still 17 %
  with q10 <= 1.2 (unverified 36 %): the thin lines are shared by G1 and G2 (pattern noise? untested). Line Bound (q90 u_geo of stack
  crops with q10 <= q, two noise groups) lifts 1600-5000 eyes ~0.1-0.4 oct, none at >= 6400 (bound 32-64 px). Verified q10: eyes
  1.11-1.53, in-focus stacks 1.30-1.47, 0805 1.98, card median 1.36 (57 % <= 1.4 vs in-focus stacks 59 %, D 3-6 5 %).
- Card levels (sharp/likely/soft/vsoft %): merged25 69/25/6/0; JL v2 4/15/31/50; candidate (aug + Band Ratio + verified bound)
  9/32/48/11. Saves: JL v2 61/28/7/4, candidate 77/19/4/0. Smear caps 154 card, 4 saves. Owner-graded card frames read one level
  under the owner (0010, 0014, 0055 sharp -> likely 70 / 55 / 50).
- u_geo scale: within-stack spectral ratio (disc MTF fit, content cancels) D_spec / D_geo 1.66-2.19 for D 1-12, 1.54 (12-24), 1.01 (> 24);
  free gain no change. Unresolved.
- Open: owner grades of 29 card face frames (list in the note, pre-registered accept / kill rule); split rank (JL v2 u) / level (augmented
  u); de-striping for a >= 6400 line bound.

## 5bn. Card 2: 1/120 s 70-200 Z shoot, smear detector and level paths (eagle 2026-10-24; `notes/eagle/2026-10-24-card2-picks.md`, scripts `<magpie-data>/eagle-card2/`)

Labels: none human yet; owner statement card-level ("plenty sorta-sharp with minor smearing"); all frame verdicts **agent**
(eagle visual, embedded JPEG at 100 / 200 %). Owner eye-box grades (28 frames, **human**, magpie note 2026-10-24-eyebox-grades-result):
main 26/26 within one level; JL v2 and the eye-box candidate killed (12/15 owner-sharp read soft / very soft).
- Data: R5 II, 2625 C-RAW frames, 2525 at 1/120 s, RF70-200 Z 2472 + RF50 F1.4 153, ISO < 1600 1431 / 1600-5000 1135 / >= 6400 59,
  single AF box 2507; people on stage, focus distance median 7.7 m. Briefed card (EOS_DIGITAL 100EOSR5, 1273) had no 1/120 frames:
  500 mm / 50 mm at 1/30-1/50, ISO 6400+ 1155, 1082 multi-point (unrated).
- merged26 at main (Blur Meter off): Sharp 1032 / likely 1014 / soft 397 / vsoft 178; the box smear rule fires on 881 (34 %), moves
  274 Sharp -> likely; 0 of 57 fires at ISO >= 6400; box_mb missing on 35. Blur Meter >= 30 px on 610.
- Agent visual: of 32 random Sharp->capped frames ~12 smear, 5 slight, 7 sharp (false caps: sharp eyes in 150-250 px boxes, long lid
  edges), 8 soft / unclear. Of 22 main-Sharp frames with Blur Meter >= 40 px: 16 real smear (most heavy), 5 sharp, 1 unclear.
- **Level paths (derived + checked on readings):** u_one = log2 max(0.9, airy, ew_s 2^-min(se,0.5)) when RAW Edge Width has a
  reading (2399 frames; 54 % Sharp uncapped), else stage-B u_hat (222; 7 % Sharp, 82 % soft/vsoft). ew_s pinned at 0.40 on 380
  frames, all Sharp, including heavy linear smear (102/R52_0101 S 98): a min / best-edge width is blind to linear motion because
  edges along the smear keep the system width. Fallback frames: sharp-looking eyes at ISO 400-1600 read S 20-45. Two-path
  discontinuity explains both directions of main's misses on the eye-box grades.
- Expected smear (derived, assumed omega 0.03 rad/s / 2^5 IS): shake 0.12-0.35 px at 1/120; subject 15-41 px per m/s lateral speed:
  the card's smear is subject motion.
- 59 picks (S1 8, S2 12, M1 6, M2 5, F 11, bursts 13, supplement blinds / window edges at 500 mm 4) for owner grading. Open: owner
  grades; Blur Meter in the cap (kill: < 60 % owner motion on its main-Sharp >= 40 px frames, or >= 3 owner-sharp flags); a level
  reading that is orientation-aware (worst-orientation width) instead of the best-edge ew_s.

## 5bo. Card 3: static lines, whips, pans vs the smear detectors; smear-to-defocus check (eagle 2026-10-24; `notes/eagle/2026-10-24-card3-straight-lines.md`, scripts `<magpie-data>/eagle-card3/`)

Labels: camera motion L_exp **agent-derived** (inter-frame phase correlation of the static scene, L = |v| t; direction checked by
visibility: across-teeth smear visible, along-teeth smear invisible); verdicts **agent**; card-2 grades **human** (owner, 55).
- Data: 313 frames, 280 mm f/4 (70-200 Z + 1.4x) only, comb (thin parallel teeth, 195) and night railings (118), roll 0 / -45 / -90,
  t 1/1000..1/2, ISO 200-25600. RollAngle / PitchAngle latched per sub-burst: no per-frame gyro data in the CR3. 1/1000 is not
  static (whips of 8-38 px at 1/1000).
- Box rule: fires 7 % quiet vs 9 % clear (blind to motion); box_mb falls with smear on lines (rho -0.26): content anisotropy.
  Eye false caps reproduce on sharp horizontal / diagonal teeth (box_mb 0.21-0.27, min es 0.118-0.134) and on a blank field.
- Blur Meter: quiet false flags 9/81 at >= 30, 3/81 at >= 40; 6 of the 9 sit at exactly 30 = exp_s x V_MAX cap at 1/1000 (>= 30
  fires on every capped 1/1000 frame). Defocused parallel lines give 214-288 px false lengths, direction along the lines. Clear smear
  hits 29 % (63 % of frames with a reading; 67/124 no reading). Pans along bars: 0 hits (and the bars stay sharp).
  blur_px vs L_exp: log2 ratio median -0.12, IQR -1.67..+0.75; saturates above ~80 px; direction within 30 deg on 41 %.
- Px-length candidates: only blur_px is a smear length; worst-axis width 1/min(es) tracks L (rho +0.51) but equally tracks defocus.
- CHECK (owner card-2 grades): D_tot = hypot(2^u_abs, k blur_px) with k 0.25-1.155 (equal variance 4L/sqrt12) puts 17/18 owner-slight
  motion frames at very soft (owner: none very soft). Owner blur_px: sharp median 6, slight-motion 12-98 (median ~41), soft-motion
  24-142 (median ~64), soft vs slight AUC 0.77. Physical equal-variance conversion contradicts the owner's smear tolerance (inference:
  one-axis smear keeps across-smear edges; or viewing scale). Owner-calibrated soft edge ~60-70 px blur_px, needs held-out grades.
- Fallback level burst context: card-2 S1 - S on stage-B frames median +0.3, q10/q90 -21/+15; RAW Edge Width path identical.

## 5bp. Burst Smear: target registration with burst neighbours (eagle 2026-10-25; `notes/eagle/2026-10-25-burst-smear-design.md`, protos `2026-10-25-burst-smear.py`, `2026-10-25-smear-length.py`, scripts `<magpie-data>/eagle-smear/`)

Owner 2026-10-25: smear detection may read neighbouring frames (motion only); level stays one-shot; smeared never Sharp; Soft at a
grade-calibrated length. Labels: card3 owner tags + chat directions, card2 grades **human**; card3 L_exp **agent-derived**.
- Method: frame k's target window (box x1.5, 256-768 px, 1/2 scale) phase-correlated into k-1, k+1 around the whole-frame (1/8)
  camera shift; v = shift / dt (SubSec times), L = |v| t. Pan-tracked target reads ~0 while the background moves. Guards: dt > 0.5 s,
  flat, NCC < 0.6, peak ratio < 1.5 (periodic; camera prior wins ties), border, aperture (NCC curvature ratio < 0.15 -> lower bound),
  accelerating (rule uses L_lo). Synthetic: L 2.50 / 2.01 recovered, pan 0.00, periodic refused.
- Card3: vs whole-frame L_exp rho +0.78 (52 unflagged), direction < 20 deg 94 %; owner picks: L >= 10 hits 8/8, false 1/14 (2834, a
  vertical pan along bars graded sharp); along/across 8/8. Card2: card not mounted; only picks as copies: 38 bursts of one (incl. all
  7 false-capped eyes), readable 0625 sharp 8.3, slight-motion 10-12.5, soft 0200 16.8 (one-neighbour, dt 2-3 frames).
- Rule: Lr = L x 8192 / image width (viewing-scale assumption) >= L_min -> never Sharp (evidence ~8-12 px), >= L_soft -> Soft (not
  identified: card2 soft 16.8 vs card3 along-line slight 116). Fallback Blur Meter >= 40, never a capped value alone.
- Cost: python 0.63 s/frame (decode 0.84 s per 3-frame set dominates; PC 89 ms global, 35 ms target); C++ est. 30-40 ms/frame.
  Blocks: track.bg_shift, regdetail.register_frame / rgdlib.match_part (Burst Registration positions give v directly), sharplib
  klt_core PC seeds, ptrack xcorr.
- One-frame Smear Length (steepest-edge widths per orientation, W^2 = w0^2 + L^2 cos^2): synthetic L 6/12/24 -> 5.3/11.2/19,
  >= 48 undecidable on 384 px; lines undecidable (no false length). Parked; fallback candidate.

## 5bq. Edge-path saturation: mechanism, Band Ratio level killed by N, cross-set conflict (eagle 2026-10-25; `notes/eagle/2026-10-25-edge-saturation.md`, proto `2026-10-25-band-ratio-level.py`, scripts `<magpie-data>/eagle-edgesat/`)

N (134, owner grades, f/7.1-14, ISO 3200-12800), card1 (23) / card2 (28) non-motion owner grades **human**; diag acceptance only;
constants from stacks only (u_geo **human-derived**). Pre-registered kill rule in the note.
- Mechanism: merged26 edge path e = log2 max(D_PIX 0.9, airy, ew_s 2^-min(se,0.5)) - u_lim, S = 100 2^-max(0,e): sd vs disc (x4,
  ~2 oct lenient), limit = median in-focus floor, se credit up to x0.71, ew_s floor 0.40, + BETA Ln; on N the airy disc 2.4 px.
  S = 100 on 93 % N owner-sharp, 88 % slight, 4/4 soft; N AUC(S) 0.546, pairs 52 %. 0805: ew_s 1.37, se 0.49 -> 98.6 (70.4 without
  se credit). Removing the se credit fails Case 8 (0031 66.9); censoring the floor reads 0491 / 0608 / 0609 / 0010 at 30-54.
- Readings: Band Ratio BR = tdm - tdf ranks in all sets (N 0.831 / pairs 83 %, card1 0.765, card2 0.750); owner medians sharp 0.93 /
  0.82 / 0.90, slight 1.06 / 1.11 / 1.12, soft 1.49. fa_tile75 (N 0.853) and u_fb (0.811, pairs 84.8 %) carry a card offset.
- BR level (stack q50 limit, pre-registered): card2 owner-sharp->soft 7 -> 1, 0805 -> 59.5, but N AUC 0.61 / pairs 61 %: KILLED. Post hoc
  q10: N pairs 78.5 % but diag owner-sharp eyes 1145/1262/1343/2193 soft: killed. Set-held-out logistic: rank transfers, threshold not.
- Derived BR physics: dBR_diff vs f/5.6: f/2.8 -0.037, f/10 +0.063, f/14 +0.125; blur D 2/3/4/6 px adds +0.07/0.14/0.23/0.45 (owner
  sharp/slight step ~ D 3 px = P_PX). Diffraction-corrected owner-sharp BR agrees across sets (0.86-0.94); owner-slight boundary ~0.15
  stricter on N; diag owner-sharp eyes BR 1.16-1.28 sit above card owner-slight (1.15) and near owner-soft 0805 (1.22): one-shot
  conflict in the labels' standards. Owner decision needed (sheet); u_fb rank ready.

## 5br. Band Ratio level + Verified Line Width bound: killed (eagle 2026-10-25; `notes/eagle/2026-10-25-br-linebound.md`, scripts `<magpie-data>/eagle-edgesat/h_brlb.py`, `i_shares.py`)

Owner blind sort of 17 plain crops (**human**): diag eyes 1145/1262/1343/2193 Sharp again, 0805 Slight, card grades repeat; owner: N
grades were made in Band Octave / burst views (stricter). Pre-registered kill rule in the note.
- Candidate: D_BR from the derived Band Ratio curve (diffraction-corrected), u = min(log2 hypot(D_lim, D_BR), VLW line bound), S on the
  shipped bands, one fitted floor. Floors (f/5.6 eq.): cards 1.175, N 0.960 (N stricter by 0.215 = label-standard difference).
- Killed on all three rules: N held out AUC 0.618 / pairs 62 % (with per-view offset LOBO 0.762 / 78 %); cards held out owner-sharp->soft
  13/41, within-one 67 % (main 9/41, 82 %); diag eyes 1145/1262/1343/2193 Soft. VLW bound binds only on already-blurry frames.
- Level scale: with consistent units the bands 74/45/28 sit at D_tot ~1.2/2.0/3.2 px on the D_PIX 0.9 reference, while the owner's
  sharp/slight line is ~3 px: Probably sharp share collapses to ~5 % (card2 shoot 57/5/16/22 vs main 49/28/16/7). Main hides this with
  its ~2-octave-lenient edge path. VLW numpy cost 5-9 s per 512 px box (C++ needs ~100x).

## 5bs. One-shot numeric score arms: u_fb wins the pre-registered rank rule (eagle 2026-10-25; `notes/eagle/2026-10-25-numeric-score.md`, script `<magpie-data>/eagle-edgesat/j_num.py`)

Owner: number first, bands later. Labels: N / card1 / card2 owner grades, blind sort **human**; stacks u_geo **human-derived**.
- Arms (log2 px disc): A0 main u_one, A1 log2 4 ew_s, A2 Band Ratio D (derived curve, floor 0.60), A3 u_fb (stage-B one frame), A4 ridge of
  A1-A3 + Ln on u_geo (LOSO). Within-stack Spearman 0.740 / 0.829 / 0.700 / 0.900 / 0.778; N AUC 0.546 / 0.725 / 0.830 / 0.811 / 0.762, N pairs
  52.2 / 79.6 / 83.0 / 84.8 / 84.6 %; card AUC card1 0.72 / 0.73 / 0.78 / 0.77 / 0.60, card2 0.45 / 0.60 / 0.62 / 0.67 / 0.53; blind sort
  +0.13 / -0.06 / +0.08 / +0.49 / +0.65; ties at best 0.32-0.46 (A0), 0.16-0.23 (A1), <= 0.09 others.
- Winner A3 u_fb (eligible A1, A3; best N pairs). Offsets owner-sharp median u: A3 N 1.17 vs cards 1.65-1.67 (+0.5 oct eye content floor);
  A2 has the smallest cross-set spread (2.10-2.33). Diag order: A3 fails 0609>0608 by 0.03 oct; A2 ties 1969/1966 under its floor.
- 5bs addendum (A5 own Stage A, one-shot; SA_ref = per-column PHI mean over 1283 pair-set crops): pairs H/C/P (stored readings, same picks)
  mg_rank 86.81 %, A3 u_fb 58.4 % (-28.4), A5 83.8 % (-3.0 [-5.1, -0.2]; top-5 flips 17), A5b (no own z, post hoc) 87.35 % (+0.5, 10 flips,
  0 top-5). A5 N pairs 85.0 %, card AUC 0.754 / 0.707, diag order all pass; fails the replacement rule (pairs). A5b fails Case 4 and card1 by
  0.005. Both unusable as an absolute scale: owner-sharp median u N -1.17 / card1 3.05 / card2 0.09 (raw tdf / tdm / les Stage-A terms are
  content- and noise-dependent; burst centring is what made them work).

## 5bt. Content Router v2: contrast + edge share classes, offsets, view-swap grading set (eagle 2026-10-25; `notes/eagle/2026-10-25-content-router-v2.md`, scripts `<magpie-data>/eagle-router2/`)

Labels: N / card1 / card2 owner grades **human**; stacks u_geo **human-derived**; class rules **agent**. Nothing fitted on owner grades.
- alpha_lo (low-band exponent) is blur-confounded (stacks: smooth class 7 % in focus, 43 % beyond 6 px): rejected as a class axis.
- Coarse modulation m_c = sqrt(2 sum_{f<0.03} S / sum w^2) / level (G1 x G2, noise-unbiased, exposure-invariant): within-stack sd 0.035 vs
  across 0.303 log10 (blur-invariant in magnitude), Spearman with Ln -0.18. log10 m_c: N 2.06, stacks in focus 1.90, card1 1.51, card2 1.65,
  diag eyes 1.29-1.62, 0805 1.12.
- Classes L (log10 m_c < 1.70) / E (share_E >= 0.5) / T / U: N 34/58/8 % E/T/L, card1 graded 86 % L, card2 62 % L. Stability: all-same 30-50 %
  of bursts, modal 0.79-0.82 (route softly).
- Within L, owner-sharp u_fb N 1.49 / card1 1.61 / card2 1.56 (spread 0.12 oct; overall 0.5): the N-vs-eyes offset is mostly content (N mostly T,
  u_fb 1.06). Best reading per class: E Band Ratio (AUC 0.85), T u_fb / Stage A (0.83), L none (0.70). L stacks (9, no skin): A1-A3 invert,
  A5 0.83. Missing data: a through-focus stack of a low-contrast skin-like target.
- View-swap grading set picked (50: 30 N -> plain crop, 20 card eyes -> Band Octave view); judging pre-registered (cross-class spread <= 0.25 oct).
- 5bt results (2026-10-25, owner view-swap + 446 Band Octave burst grades, human): view effect N Band Octave -> plain -0.27 level (9 milder /
  30), card eyes plain -> Band Octave +0.06 (18). Owner-sharp median u by class on the plain standard: u_fb spread 0.50 oct (T 1.17 vs E 1.68),
  Band Ratio D 0.23 oct (meets criterion 1), router class pick 1.16; router with held-out class offsets spread 0.79 + class-change jumps
  median 0.40 oct: router KILLED. Band Ratio alone: N pairs 83.0 % (mg_rank 80.2), AUC N 0.830 / card1 0.844 / card2 0.760; pair table pending.
- Full bursts (44 with pairs; dynamic = < 80 % verified registration links: 37 dynamic, 30 static-ish): within-burst pairs mg_rank 69.8 %
  (static 66.1 / dynamic 71.4), u_fb 65.4 (77.8 / 60.2), Band Ratio 61.5 (76.9 / 54.9), A5 70.2; CIs overlap. Gated relativity (burst path
  inside verified chains, 84 % of frames) = mg_rank (69.8); pairs inside chains 70.5 vs across 69.4: mg_rank errors are not where content
  mismatches. One-shot level readings degrade on dynamic content; the Stage-A order does not (portrait bursts; BIF untested).

## 5bu. Library View artefacts: crosshatch and Scoring Tone clip (eagle 2026-10-25; `notes/eagle/2026-10-25-libview-artefact.md`, proto `2026-10-25-plane-nr-crosshatch.py`, scripts `<magpie-data>/eagle-libview/`)

Owner reports and grades **human** (1681-1684 sharp, 2052-2054 sharp); all readings agent measurement at 1e61d18.
- Library View crop (CR3) = `rawcrop.box_grey` with the score's shrink plan = the rb_* input (`libview._grey`, `rawgate.py:361`).
  Only rb_* (fa_p, fa_tile75, es_n50, tiles, rb noise sigma) read it; ew_s / x_E, tdf / tdm / Band Ratio, raw_cut, lum_z2 do not.
- Crosshatch: per-plane L0 removal (pruned decode, strongest) or Wiener shrink leaves low-frequency, plane-independent residual
  noise; the full-res demosaic puts R - G / B - G onto the (0.5, 0) / (0, 0.5) carriers (2-px grid, blotchy). Carrier / 0.25 notch:
  JPEG 0.09-0.12, full decode 0.22-0.29, pruned 2.3-2.6, shrunk 0.8-1.4 (ISO 20000-25600). Synthetic: 16.8 vs 0.77 raw vs 2.1 NR
  after demosaic. Cycle spinning keeps it (not decimation). Present on 8/8 frames >= ISO 5000 (102EOSR5). Notching it moves es_n50 /
  es_c50 <= 0.0008, es_q75 ~ -0.01, noise sigma -5 %: the score barely sees it.
- Decimated shrink speckle, not the grid, empties the tile test at ISO >= 20000: cycle-spun shrink tiles 0 -> 2 / 9 (2 frames).
- Scoring Tone clip above sn_ref 1.70 (RAW Box in the score): dark-majority box with a bright subject (face under black hat, median
  luma 0.013, gain 13.5): 23-24 % of the box at 255, JPEG 0.003 %, RAW 13373 / 16383 DN. Unclipped arms: es_n50 -0.024..-0.035
  (clip edges read steep), noise sigma 7.4 -> 2.3-3.0. 4/41 frames at ISO 1600-5000 > 10 % clipped (102EOSR5).
- Proposals untested: carrier notch in box_grey; Scoring Tone gain cap (p99.9 < white). Exposure Tone lost -4.2 at 3201-6399 (5ar).

## 5bv. Bird-in-flight bursts and the underexposed debug frame R52_2706 (eagle 2026-10-25; `notes/eagle/2026-10-25-content-router-v2.md` section 6, `notes/eagle/2026-10-25-underexposure-2706.md`, scripts `<magpie-data>/eagle-bif/`, `<magpie-data>/eagle-underexp/`)

Owner BIF grades **human** (normal view; 116 frames, 3 bursts); 2706 owner-sharp.
- All 3 BIF bursts dynamic by registration (verified links 3/21, 18/44, 21/46). Within-burst pairs (146): mg_rank 67.8 %, u_fb 87.7, A5 82.2,
  Band Ratio 73.3, gated 82.2; pooled AUC mg 0.467, u_fb 0.833, A5 0.837. Per burst mixed (one burst's 38 pairs hang on 1 frame).
  wrongpart frames: mg_rank median rank pct 0.39 (as sharp as owner-sharp 0.42, 3 in top 3); one-shot arms 0.64-0.76.
- 2706: target median 32 DN above black (0.2 % FS, 6.5 stops under mid-grey); JPEG box median grey 6, 21 levels. merged14n JPEG-box switch
  (ISO 200) reads the JPEG: no edge tile, es_n50 0.031 vs RAW 0.113: exposure-dependent BUG (fix target rawgate.jpeg_box: JPEG box only
  if p99-p1 >= 32 grey and median 32-223). RAW Box Scoring Tone gain x70, bit-exact under x8 gain (invariant). Main u_hat 6.60 (S 2.2) ->
  4.43 on RAW Box; remaining driver: burst-centred Detail SNR tdf/tdm (-6.2 logit; target level spans 43-2609 DN in the burst), an SNR
  magnitude used as blur = direct noise penalty; Band Ratio of the same frame 1.17 vs owner-sharp 1.28 (sharp). Proposed: Band Ratio
  (z_f >= 3) in place of tdf/tdm in Stage A, noise only via a target-level limit (Resolvable Blur D_n); needs refit + pair table.

## 5bw. Stack sharp reference: single-shot sharp vs soft on u_geo stacks (eagle 2026-10-25; `notes/eagle/2026-10-25-stack-sharp-reference.md`, scripts `<magpie-data>/eagle-stackref/`)

Truth: 59 u_geo stacks H + C (823 crops; geometry fitted to focus steps + owner picks, **human-derived**); diag **human** acceptance only.
Not truth: focusdb, stacks-card, validation rankings (agent); stack0929 has no labels (needs a fit); park1-blindkey = owner blind ratings
of the park1 era (retired lineage). Classes D_def = A_side |i - x0|: sharp <= 1 px (68), soft >= 4 px (605), gap 150.
- AUC sharp vs soft: A5 0.957, raw_cut 0.942 (51 % of sharp at its top saturation), fa_tile75 0.938 (cover 0.52), tdf 0.929, tdm 0.916, lum_z2
  0.911, u_fb 0.908, fa_p 0.866, ew_s 0.864, main S one-frame 0.844 (24 % sat.), x_E 0.838, es_n50 0.787, VLW 0.691, Band Ratio 0.546 (0.45 at
  >= 6400). Patch-level (Green Detail peaks) same order.
- Rule winner A5 (threshold 3.03, BA 0.886; diag 3/13 owner-sharp soft); no second reading joins. Not recommended: tdf/tdm SNR magnitudes are
  exposure/noise dependent (+0.29-0.46 gap per Ln; 2706). Exposure-clean pick: raw_cut, soft at cutoff <= 0.118 cy/px (BA 0.866, all bands
  >= 0.87, noise slope +0.09; diag 11/13 sharp, 0805 soft). ew_s 1.95 px threshold BA 0.713.
- 5bw step-4 checks (2026-10-25): raw_cut at 0.118 cy/px on owner sets (check, human): AUC N 0.735, N plain 0.656, card1 picks 0.511 (6/15
  owner-sharp read soft), card1 bursts 0.593 (29/87), card2 picks 0.750, card2 bursts 0.544 (122/126 not-sharp read sharp), BIF 0.655, blind
  sheet 0.730: does not transfer. R52_2706: cut 0.0738 at gain x1/2/8/32 (exactly gain-invariant) but SNR-limited (z < 3 from 0.075 cy/px)
  -> reads the underexposed sharp frame soft. stack0929: readings peak at bracket frame 4-9 (not frame 0), so thin-lens labels from focus
  distance with object = frame-0 focus are wrong; raw_cut missing on 6/8 brackets (240 px min side at ISO 12800); needs owner picks or a
  measured distance to join the truth. cut / f50_sys does not collapse f/5.6 vs f/11-16 (0.48 vs 0.74; n sharp 8). Proposal: cutoff deficit
  vs the frame's expected noise-limited cutoff (Resolvable Blur logic).

## 5bx. Signal gate for RAW Edge Width / RAW Detail; the edge-mask selection bias (eagle 2026-10-25; `notes/eagle/2026-10-25-signal-gate.md`, protos `2026-10-25-sg-*.py`, outputs `<magpie-data>/eagle-signal-gate/`)

Labels: 2026-10-25 stack card, Burst Octaves peak frames (owner-endorsed reference, **not per-frame owner ratings**); 44 stacks,
880 frames, sharp 44 / soft 633 (>= 4 after peak), 8 scenes; diag frames **human**, acceptance only.
- RAW Edge Width pin at 0.40 px: the mask selects px where both greens' noise gradients pass t and align, and the energies are
  summed on those px: conditional noise products are positive, strongest at SF (regression slope on SD 2.97, SC 0.16; derived),
  so L1 runs past the table (0.844), `s_from_step_L1` clips (rawedge.py 299, rawedge.cpp 133-137), all LOO clip -> se 0 -> MIN_SE
  0.03. Stack 25 f19: core 318 px, core-only L1 1.43, E_f z 7.6. merged27 takes x_E >= 0.70 as in-focus proof (merged.py 746-757):
  a blank frame scores S 100. 23 card frames pinned, all deep defocus. Replay = stored C++ (44 stacks).
- Texture -> edge jump is p (L2-fitted profile exponent) collapsing 1.47 -> 0.5 with defocus, not the state label; same p makes
  in-focus card frames read 1.3-2.3 px (median 1.83).
- RAW Detail z_B2: Hann bin correlation not in its SD (null SD 1.81-2.02, synthetic); G x RB carries an offset G1 x G2 lacks
  (deep tail z_B2 median 2.45 where z_f < 1.5; cause inferred: adjacent-pixel shared noise, untested).
- Gate z_f (fine-band G1 x G2 SNR = 10^tdf) >= 3: null N(0,1) checked (sd 0.92-0.98). EW rebound > 60 %: 24 -> 1 stacks; RD 9 -> 1;
  in-focus lost 1/44 (ISO 51200, z_f 1.6). AUC miss=soft: EW 0.831 -> 0.952, RD 0.868 -> 0.933; read-only AUC falls.
  Diag: passes all owner-sharp (min z_f 7.1, 0032), withholds 0805 (2.1). R52_0055 (Case 1) missing from diag-2026-10.
- Core detected on R / B, energies G1 x G2 (variant x): no U ungated (rebound 0.17, AUC read 0.931 vs 0.748, Spearman vs BO +0.78
  vs -0.22), 0/44 in-focus lost, 346/633 soft no reading; x5 (p held 0.5, post hoc): AUC 0.971, peak within 1 40/44, but 25/44
  in-focus at the 0.40 floor (ties: 0608/0609, 1261/1262, 1966/1969). x widens diag 0031/0032 by +0.51/+0.85 log2 (Case 8 risk).
- Added info, LOSO logistic over Box Edges(+missing) + Spectral Cutoff (base AUC 0.947): EW gated +0.010 [-0.030, +0.053], RD gated
  +0.008 [-0.028, +0.050], tdf +0.023 [-0.008, +0.056], EW x +0.033 [-0.003, +0.061], EW x5 +0.044 [+0.003, +0.072] (post hoc).
  RAW Detail adds nothing in any form. Pair-set test (H, C, P) not run; arms and kill rules in the note, section 6.

## 5by. Decision confidence vs noise: S is uncalibrated at high noise, the rank is not (eagle 2026-10-25; `notes/eagle/2026-10-25-noise-confidence.md`, protos `2026-10-25-nc-quadrant-spread.py`, `2026-10-25-nc-level-evidence.py`, scripts `<magpie-data>/eagle-noise-confidence/`)

Picks H/C/P **human** (1478 pairs, 24 inferred scenes); owner re-asks **human**; card stacks = Burst Octaves peak (owner-endorsed
reference, not per-frame ratings). merged27 at main (rescore parity 0/869) and the merged28 v1 cache.
- Gap units: S gap = |log2 S_a/S_b| (octaves), rank gap = |d logit| / K (octaves of u_hat). Logistic logit P = |g| (b0 + b1 Ln), scene
  bootstrap: rank b1 +0.02 [-0.46, +0.34] (75 % gap 0.49 oct at every Ln); S b1 -1.06 [-1.88, -0.57] (75 % gap 0.37 oct at Ln 0, 1.25 at
  Ln 2, 5.4 at Ln 2.64). S agreement by Ln band 92.9 / 74.4 / 65.6 / 65.9 / **48.7 [38.6, 58.8] at ISO 51200** (195); rank 94.6 / 86.0 /
  86.9 / 85.7 / 81.6.
- Cause = path: S edge-edge 71-97 % at every noise; fallback-fallback at ISO >= 6400 29 % (m27, 372: ungated x_E pin, 17.8 % on 264) /
  45 % (m28, 614); below 6400 those pairs agree 72-92 % (few). Edge share of pair frames 79 / 55 / 18 % (Ln < 1 / to clip / above clip).
  Prior-only fallback (no tile, no x_E with z_f >= 3) at Ln > hi: S = b0 + b_Ln Ln (~20-28) = a direct noise penalty. m28 median fill:
  prior-only v fallback-with-tile 32.6 % (95), a hidden credit; top-5 flip R52_0818/0827 (P, ISO 1000) is that defect.
- Card ISO ladder (same scene + step, ref ISO 1600-3200): near-focus S bias +0.15..+0.25 oct, scatter 0.16-0.18 at 6400-25600; 51200 bias
  -0.99, scatter 1.24 (4/7 in-focus frames fallback). AUC S sharp v soft 0.90-0.98 to 25600, 0.47 at 51200; own Stage-A 0.92 at 51200.
  Deep-defocus z_f median 2.36 at 51200 (0.6-1.0 elsewhere): fine-band G1 x G2 offset, gate z_f >= 3 marginal there (cause untested).
- Quadrant replicates (4 x 240 px, sigma_d = sd of the quadrant pair gap / 2): S 0.06-0.22 oct, rank 0.09-0.46, flat in ISO. Synthetic: 0.7-0.85
  of Monte-Carlo truth unsaturated, 0.5-0.6 once the reading saturates. Owner pairs: S inside 1.645 sigma_d = coin flip (50.4 % at >= 6400),
  outside 72.9 %; rank inside 68.8 %, outside 92.1 %. Decision noise ~2-3 x sigma_d: model / content error, not sampling noise.
- Owner floor: decided re-asks flip 2-5 % (H 42/1/6 cannot-tell of 49; C 12/0/5; V2 7/2/6; C rerate 108/110); not a coin flip.
- Cannot-tell rule, S, merged27 + Q4: 912 kept, 77.91 %, top-5 87.38 %, 38 % dropped (H 40.6 %: dropped agree 49.3 [44.5, 55.6]; < 1600
  36.8 %: 69.6 %). EVIDENCE rule: 81.19 % kept 670; m28 80.18 %, 1 top-5 flip. 5/6 merged28 top-5 S flips inside every band.
- Rejected: PATH-SIGMA / COMBINED (s_B on every fallback frame) drop pairs agreeing 61-77 %; fallback-fallback = cannot-tell hides the m27
  inversion (41 %); any noise band on the rank drops pairs agreeing 68-74 %.
- Proposed Level Evidence (measured / blur-evidenced / noise-limited) via expected fine-band SNR from the coarse band (alpha_max 3.5):
  synthetic sharp never blur-evidenced except 1/40 at 10 DN; stage-1 proxy (no coarse band) misfiles 49-65 % of card soft frames at ISO
  800-1600 as prior-only. Untested on real frames (coarse bins of raw_cx not in pair scores).

## 5bz. Level v3: Box Edges + Spectral Cutoff posterior; cutoff noise drift; eye-box floor persists (eagle 2026-10-25; `notes/eagle/2026-10-25-level-v3-design.md`, proto `2026-10-25-level-v3.py`, scripts `<magpie-data>/eagle-level-v3/`)

Labels: card stacks = Burst Octaves peak (owner-endorsed reference, not per-frame ratings); 42 clean u_geo stacks **human-derived**; pairs
H/C/P, N (134), diag **human** (diag acceptance only). Owner 2026-10-25: retire x_E, ew_s, lum_z2, Band Ratio as level inputs; two-pass Box
Edges (120 + 240 px grids, median of es_q75); noise-limited = z_f < 3 and sn_ref > 8.94 (option A).
- Forward response dx/du (u_t = log2 hypot(max(0.9, airy), D_def)): Box Edges near focus 0.46, far 0.43 (ceiling ~3.5); cutoff near 0.06
  (pinned at Nyquist on 28/32 low-noise sharp frames), far 0.63; es 0.47 / -0.05; fa_p noise-dominated.
- Card ISO ladder (same scene + step, vs ISO 1600-3200), near focus: cutoff +0.17 / +0.33 / +0.82 / +1.39 log2 at 6400-51200 (fits 0.218
  max(0, Ln)^2; reads blurrier, NOT noise-de-biased; exposure-blind since sn_ref is exposure-referenced); Box Edges -0.12 / -0.25 / -0.33 /
  -0.37 (-0.199 per Ln), scatter flat 0.10-0.15; es far frames -0.32 (sn 3.8) to -2.03 (51200); fa_p scatter 0.8-9.6.
- Censored-likelihood posterior (Tobit forward models on u_geo, LOSO; drift from ladder; K_SIG 1.57): card AUC S sharp v soft 0.978 [0.96,
  0.99] vs merged27 0.851; 51200 0.861 vs 0.338; within-1 0.93 vs 0.41. Old LOSO AUC 0.977 vs 0.882, in-focus u error rms 0.55. Edge Steepness
  adds nothing (0.978 vs 0.977); stored vs two-pass Box Edges equal within 0.01.
- First pair check (stored Box Edges, frames2 readings): S agreement 82.2 % vs merged27 68.2 % (+14.0 [+8.2, +19.2]); < 1600 +2.4 [-0.4, +4.9];
  u_abs ranking 87.5 % (rank logit 86.7 %); top-5 flips 26 (+21/-5). N AUC 0.735 vs 0.516, graded pairs 72.3 vs 52.3 %.
- Level scale: e = u_abs - u_lim, N owner-sharp median -0.37, slight +0.20, soft +1.04; old in-focus +0.03; card peak +1.34; diag owner-sharp
  eyes +1.72 (q10 0.53, q90 2.67); 0805 +3.75. Diag Cases 2, 4 (level), 5, 6, 7, 8 FAIL, orders pass, Case 3 passes. No band set reconciles
  eyes and N (cut at e 2.7 passes 86 % of eyes and calls all N soft Sharp). merged27 passed them only via the retired ew_s pin / se credit.
- Open: content floor for eye boxes (m_c or best-feature tile); stage-2 cutoff deficit vs expected cutoff from coarse bins (exposure-clean);
  two-pass pair-set run; owner level grades of card peak frames.

## 5ca. Content correction for the level (option b): source split, cutoff content SNR, RAW Edge Width bound (eagle 2026-10-25; `notes/eagle/2026-10-25-content-correction.md`, protos `2026-10-25-cc-boxedges.py`, `2026-10-25-content-correction.py`, scripts `<magpie-data>/eagle-content-correction/`)

Labels: pairs H/C/P, N, eye boxes (26), card-peak grades (12 + 4), diag **human** (last three acceptance only, never fitted); u_geo
**human-derived**; card stacks Burst Octaves (agent reference, owner-endorsed). All constants from u_geo (LOSO) or the label-free ladder.
- numpy replay of Box Edges (|grad Y| / 22 px local range RG, coherence >= 0.7, RG >= 40, top-10 % median per 160 px tile, 16 grids, q75)
  = library rb_es_q75 to 0.000 log2 (all sets).
- **v3 defect: Box Edges source mix.** JPEG box (sn_ref < 1.70) reads 0.55 log2 steeper than the RAW grey near focus, ~0 far (o_jpeg(u) =
  -0.66 + 0.38 u); v3's constant -0.06 left RAW-path in-focus u_geo crops at e_be +0.60 (18) vs JPEG-path -0.10 (32). Split fixes it:
  pairs 82.75 vs 83.09 % (u_abs order), card AUC 0.978 equal, N AUC 0.750 vs 0.742.
- Over-read is shared by both readings at nominal matched blur: e_be / e_cut diag eyes +1.60 / +1.92, owner-sharp eye boxes +2.16 / +2.97,
  owner in-focus card peaks +1.08 / +1.10, u_geo in focus -0.02 / +0.12. Cutoff part = content SNR: x_cut slope -1.52 per decade of coarse-band
  (< 0.03 cy/px) G1 x G2 detection z c_zc at fixed blur (u_geo, LOSO -1.63..-1.23; derived -1.0..-1.5 at alpha 2.5; numerical -1.21);
  c_zc eyes 1.99-2.09, card 2.05-2.12, u_geo 2.72 -> predicted x_cut +0.9..+1.25 (~2 oct of u). Box Edges part unexplained: best tile
  (eyes -0.09 vs u_geo -0.23; eye boxes have 9-17 overlapping tiles), size (~0), range contamination RG/A (eyes 1.6-1.85 vs 1.29; slope +0.24
  -> +0.1), alpha (wrong sign). Synthetic: a bright dot 6 px from an edge halves Box Edges (x 0.62).
- e vs f-number over human-labelled in-focus groups: f/2.8 +1.6..+2.6, f/4 + 1.4x +1.0..+1.3, f/5.6 0 (only calibrated aperture), f/7.1
  -0.1..-0.2, f/10 -0.35..-0.46, f/14-16 -0.6..-0.7; Gaussian-core vs disc LSF peak ratio 1.25 (0.33 log2, derived). Confounded with content.
- RAW Edge Width on eyes: owner-sharp eye boxes 5/15 at the 0.40 floor (all z_f >= 10, not the blank-frame pin), 9 genuine 0.51-1.56 px;
  diag 0608/0609 floor, rest 0.92-1.87; in-focus floors u_geo 1.33, N sharp 1.08, eyes ~1.2, card peaks 1.83. Forward x_ew = 0.067 + 0.46 u
  (sd 0.63, 216 rows). ew_s is a profile sd, 4 ew_s is not comparable with D_lim (merged27's leniency).
- Arms: content SNR in the order costs pairs 6400-12800 -6.2 [-9.2, -3.5]; one-sided EMG content likelihood: lambda 5.7 / 3.4 (stacks carry no
  one-sided spread) -> eyes unchanged; RAW Edge Width in the likelihood product is outvoted. Best A4r = level min(u2, u_ew) (gated z_f >= 3),
  order u1: card peaks pass (0/12 Soft), diag 6/7 (0031 S 48), eyes 18/26 within one, 2/15 owner-sharp Soft+, 1 Very soft (2179, z_f 2.4,
  184 px) -> fails accept, not killed; card AUC ISO 800 0.930 vs 1.000 (depth scene: sharp feature at another depth), N AUC 0.671 vs 0.742.
  Kill criterion fires. Motion-tagged owner-slight eyes read Very soft under every arm. Content-aware Level Evidence (z_f_exp, sd 0.8 px,
  alpha 3.5) over-flags (0805, 3 controls not measurable).
- Open: through-focus stack of a portrait-like target at f/2.8 (70-200) and f/4 + 1.4x (content floor and aperture term); calibrated z_f_exp;
  grades on the camera AF box (2/26 graded boxes differ).

## 5cb. Content correction round 2: C4 passes eye boxes and card peaks; S27 fa_tiles mismatch; diffraction units (eagle 2026-10-25; `notes/eagle/2026-10-25-content-correction.md` sections 10-11, protos `2026-10-25-cc-round2.py`, adapter `analysis-scripts/levelcheck/cand_a4r.py`, scripts `<magpie-data>/eagle-content-correction/q_round2.py`, `s_motion.py`)

Labels as 5ca; card2 / card3 grades **human**. Stored Box Edges arm refit (u_geo LOSO); levelcheck harness for eye / card-peak / diag / N.
- **S27 mismatch** (R52_3875 18.4 vs 62.7): the card_A score files carry a different fa_tiles count (0 on 11/900 card frames where the
  runtime parity count is > 0); merged27 takes the edge path only with fa_tiles > 0 or fa_tile75 > 0. Use the harness merged27, not eval_rows S27.
- R1 (not measurable via expected fine band from the coarse band, T_ref = q05 of u_geo in-focus fine/coarse per-bin power 2.3e-4,
  median 1.26e-3): FAILED its check (411/633 card soft unrated, pairs -11). R1b (z_f < 3, no RAW Edge Width, no cutoff -> not measurable;
  smear-detected rated by R2): 0 card / N / pair changes, 4 eye boxes unrated (post hoc).
- R2 (smear-detected held in [Soft, Probably sharp]): motion eyes 0273/1703/1777 to Soft; 0237/1702 not detected (box_mb 0.11/0.10). The
  detector fires on 30 deep-defocus card frames (Very soft -> Soft; card AUC 6400 -1.3).
- R5 diffraction units: AIRY_UM 0.958 = 4 x 0.42 lambda N, equal-disc units (not first zero, not sigma); D_PIX is in u_geo px (~1/1.9
  physical, 5bm) -> u_lim = log2 hypot(D_PIX, k_d airy): u_geo profile best k_d 0.6 (LL +2.5, flat 0.3-0.8), derived 0.42 (0.80 LSF-peak / 1.9).
  Explains the narrow-aperture side (N e +0.35..+0.41), not f/2.8-4 (+0.1..0.2 of +1..+2.6). l_lens = 0 everywhere, v3 ignores it.
- C4 = min(u2, u_ew) + R1b + R2 + R5, order u1: eye rule PASS (21/26 within one, 0/15 owner-sharp Very soft), card-peak PASS, diag all but
  Case 8 (0031 S 53); pairs 82.68 vs 82.75 (3 flips, 2 top-5); card AUC ISO 800 0.953 vs 1.000 (best-feature depth scene), 6400 0.977 vs
  0.998; 43/633 card soft frames Probably sharp (content term at high ISO 32, RAW Edge Width 11); N AUC 0.688 vs 0.735 (RAW Edge Width
  lifts 7 owner-slight N frames; S saturation). Without RAW Edge Width eyes KILL; without the content term 20/26 and 2 sharp Very soft.

## 5cc. Burst order, one-shot: merged27's order is one-shot up to its missing-term fill (eagle 2026-10-25; note section 12, script `<magpie-data>/eagle-content-correction/u_rank.py`)

Owner pairs H/C/P **human** (1478), runtime readings at main; burst bootstrap.
- v3 note's 87.5 % = v3 u_abs order without noise-limited ties (recomputed 87.4 %); the runtime 82.48 % counts ~170 pairs touching a
  noise-limited / not-measurable frame as ties (owner rule); merged27 with the same ties 83.2 %.
- merged27 rank logit: u_hat = b0 + bN Ln + b_C C + burst medians; in-burst order = own Stage-A sum bN Ln + b_C sum A_j phi_j, burst-relative
  only through the burst-median fill of missing les / tdf / tdm. One-shot form (fixed pooled-median fill) m27-1: 87.1 % [85.1, 89.5], 10 flips
  (+7, -3), 0 top-5 flips vs shipped 86.8 %.
- u1 87.3 %, u_abs 87.4 % (156-157 flips, 24-26 top-5; H +0.8, C cells -1.5..-3.9); C4 level u 81.7 % (not an order). Best one-shot order:
  m27-1 (equal agreement, fewest flips).

## 5cd. Box Edges tile statistic: q75 vs q90 / two-pass / DOF share / cluster (eagle 2026-10-26; `notes/eagle/2026-10-26-box-edges-dof.md`, proto `2026-10-26-box-edges-dof.py`, scripts `<magpie-data>/eagle-box-dof/`)

Labels: eye boxes (26), owner card peaks/controls (12 + 4), N, H/C/P pairs, diag **human** (eyes, peaks, diag acceptance only); u_geo
**human-derived**; card Burst Octaves peaks agent (owner-endorsed). Box Edges alone on the RAW Box grey; numpy tile replay = library
rb_es_q75 (median 0.000 log2, 1459 targets).
- es_q75 = q75 over ALL qualifying 160 px tiles of 16 grids (offsets 0/40/80/120; kernels_impl.inl 1426-1475), not offset 0 only
  (heatbox.h 20-25 and the kernel comment 919-920 are stale). Not an average: a tile = median of its top-10 % |grad Y| px.
- DOF / box lateral extent R = 2 N kappa (1 + m) / (m B), kappa = 0.909 hypot(D_PIX, airy) (Sharp band); pitch cancels. Eye boxes
  R 1.58 [0.81, 5.17] (owner-sharp 0.65-2.84; 40-62 mm of face at 4-13 m): whole box in focus -> not DOF. Card 0.04 (280 mm f/4,
  1.1-2.7 m, 940 px); N 0.86; pairs 0.72. Box depth extent rho is not in the summed CR3 (no DP halves outside DPRAW).
- Owner-sharp eyes in range (peak floor) /15: q75 4, q90 4, max 4, two-pass 4, q75_64 3, DOF 2-3, cluster_64 5. Shortfall
  -0.13..-0.55 log2 at every quantile: small boxes have overlapping tiles, quantile moot.
- Kill (card soft >= 4 after the peak in range /633): q75 1, q90 4, max 16, DOF 7-10, two-pass 3, cluster 2. DOF/max fire (depth scenes).
- Two-pass 120 + 240: card AUC 0.940 vs 0.903 (>= 12800 0.900 vs 0.833), pairs alone +1.0 [+0.4, +1.4] (coverage 746 vs 711), u_geo
  0.936 vs 0.946, eyes unchanged. Diag Case 2 a tie (|d| < 0.07) under every variant; Cases 4, 6 pass all.
- Synthetic: tilted plane (11 % in-focus strip) q90/max keep within 0.09 of peak 4 steps on (q75 -0.30); best tile +0.10..+0.12 over
  q75 at 480-940 px, +0.04 at 200 px (box-size offset).

## 5ce. Edge-anchored Box Edges and RAW Edge Areas: both killed; table-floor censoring is the real defect (eagle 2026-10-26; `notes/eagle/2026-10-26-edge-anchored-box-edges.md`, proto `2026-10-26-edge-anchored-box-edges.py`, scripts `<magpie-data>/eagle-box-anchor/`)

Labels: eyes (26), card peaks/controls (12 + 4), N, H/C/P pairs, diag **human** (eyes, peaks, diag acceptance only); u_geo
**human-derived**; card Burst Octaves peaks agent (owner-endorsed). Readings alone; pairs 1478 / 24 scenes, scene bootstrap.
- Anchors = RAW Edge Width core px (rawedge.py 238; rawedge.cpp 400-414), already exported per px by sharp_raw_mosaic_heat_edge
  (heatedge.h; trace = scored call). Counts (G1-plane px): eye box 2968 [1103, 5055], 480 px crop 12.8k, card 7.0k (207/900 none).
- Anchored Box Edges (union of disks r = 2 sqrt(s^2 + 9) px, top-10 % median v): card soft in range 55/633 (q75 1), u_geo AUC 0.790
  vs 0.947, pairs -4.9 [-10.4, -1.3] vs q75. Residuals vs q75 +0.81/+0.98, vs ew_s +0.20: it is Box Edges with best-feature anchors.
  Disk = square. Crest (NMS) median broken by weak noise crests.
- RAW Edge Areas EA_med (G1 x G2 width per R 24 px circle, median): card AUC 0.668 vs ew_s 0.831, 217/633 soft in range, pairs -12.9
  [-18.3, -4.4] vs ew_s; 17/24 pinned blank frames re-pin; full-circle sums (EAf) identical: ~450 plane px is too few (rule 2).
- EA_c (per-area mean of G1 x G2 width and steepness width, offset -0.374 from u_geo): 7/633 (gated z_f >= 3: 2/633), controls 0/4,
  card AUC 0.989, pairs +7.0 [+1.2, +11.1] vs ew_s, +1.0 [-3.4, +3.5] vs q75; half Box Edges (resid r with q75 +0.52/+0.92), fails
  diag Case 6; on frames both read ew_s already 0.994 card / 0.986 u_geo (gain = coverage + pin removal, not width).
- ew_s z_f >= 3 alone: 23/633 soft in range, controls 0/4, card AUC 0.952 (vs ungated 113/633, 2/4, 0.831).
- Case 2 (0608/0609, ISO 3200, z_f 46-50): >50 % of areas at the 0.40 px table end on both -> EA_med tie; only EA_c orders (0609
  0.83 px vs 0608 0.98, owner order, from the steepness half). The 0.40 floor on genuine sharp frames is the step table's resolution
  ceiling (S_GRID min 0.40, clip at L1 0.844), not the blank-frame pin: carry it as censored "<= 0.40" or extend the table (open).
- Area descriptors: width spread is content (owner-sharp eyes widest, IQR 2.14 log2); in-focus share u_geo AUC 0.50; per-area
  steepness/width agreement weak (card 0.874, u_geo 0.768). None is a clean level term.
- 5ce follow-up, EA_c inside level v3 (levelv3.level_of, six parts; baseline = merged30, parity with sparrow's validate run on 792
  frames, |dS| < 0.5 all): A (as u_ew, z_f >= 3, u_geo LOSO line x = 0.295 + 0.362 u) pairs +0.3 [-0.5, +1.3], 27 top-5 flips,
  eye rule FAIL 17/26, diag 5 and 7 FAIL, N AUC 0.757 vs 0.688; B (in place of Box Edges) -2.2 [-3.9, -1.0] (kill); C (third posterior
  reading) +0.0, 7 top-5 flips (+2/-5), levelcheck unchanged, resid r with Box Edges +0.47/+0.73 (double count). All dropped. Case 2
  stays an S tie in every variant: u_ew at the 0.40 floor (base/B/C) or both u below u_lim (A); u2 orders it right. merged30 baseline
  on 1478 pairs: 76.69 %, top-5 (316 pairs, S order) 82.44 %; 139 of 188 levelcheck frames at S = 100.

## 5cf. RAW Edge Width floor: table extension and censoring both rejected; the S ceiling ties Case 2 (eagle 2026-10-26; `notes/eagle/2026-10-26-ew-floor.md`, proto `2026-10-26-ew-floor.py`, scripts `<magpie-data>/eagle-ew-floor/`)

Labels: eyes (26), card peaks/controls (12 + 4), N (134), H/C/P pairs (1478), diag **human** (eyes, peaks, diag acceptance only); u_geo
**human-derived**; card Burst Octaves peaks agent (owner-endorsed). Nothing fitted. Replay = C++ ew_s (7e-14 px, 2396 frames); base S = explain.
- Table origin: ew.calibration() (6 geometries per s, median), ported in 5fa79ec; s is the OPTICAL sigma (pixel box 1/12 folded into the
  synthetic step), so s 0 = pixel box only. C++ Tables hard-codes 15 entries.
- Noise-free L1 stops falling below ~0.45 px and is non-monotone: 0.843 / 0.854 / 0.861 / 0.843 / 0.839 at s 0 / 0.1 / 0.2 / 0.3 / 0.4, geometry
  sd 0.020-0.028 > the whole 0-0.4 change (SF 0.6 plane px aliases at the plane Nyquist). Single-step q99 at s 0: 0.92, max 0.955. One step at
  cnr 40 cannot tell s 0 from 0.4. Physical optical floor R5 II ~0.52-0.58 px with an OLPF of ~0.5 (inferred) + diffraction 0.15-0.30 (f/2.8-5.6).
- Real floor frames are out of the step model: L1c (L1 0.5/p) median 0.93-1.01 vs in-focus off-floor 0.565 [0.40, 0.68]; p clipped 0.5. Synthetic:
  fine scene texture at 10 % of step contrast pins s 0.5 (100 %) and s 1.0 (75 %) at 0.40 (L1 0.89, p 0.5): the floor is not proof of s <= 0.4;
  shared G1/G2 noise gives L1 1.8-2.1 (blank pin); a thin line beside a step lowers L1 (reads wider).
- Level v3: floor -> u_ew = -3.08, ~3 oct under u_lim, so every gated floor frame is already S 100; any lower value is invisible. Arms: A (table to
  0.1 px) 0/2396 S change, 23/23 blank pins read smaller (kill); B1 (censored in min) = base; B2 (censored term x u2 posterior) 13 frames, Case 2
  still 100/100, 1 owner-sharp eye to Probably; B3 (L1c > 0.92 + 2 se -> u2) Case 2 inverted, pairs 2 flips (-2); B4 (floor -> u2) Case 2 passes,
  eye rule FAIL (18/26, 3/15 owner-sharp Soft), N AUC 0.688 -> 0.661. Recommendation: neither.
- Case 2 tie is the S ceiling + no-tiebreak rank (rawgate 897/1023). Tie-break by u2 on the 38 owner pairs tied at S 100: 30/38 (u1 30, L1c 28);
  passes Cases 2 and 6. Owner decision (reverses "no other reading breaks a tie").
- Defect: check_diagnostic_cases.py 115 accepts a Case 2 tie (>=) although 1fa5f24 / RULES say 0609 > 0608.
- Contradiction gate (drop floor ue when u2 - u_lim > 2.3 = 3 x combined forward sd 0.77): drops 1/117 gated floor frames, the ISO 51200 pin
  R52_4041 (+4.45, S 73.9); max human-labelled floor frame 1.71. Untested in levelcheck.


## 5cg. Strict system limit for level v3; censored RAW Edge Width floor (eagle 2026-10-26; `notes/eagle/2026-10-26-strict-limit.md`, proto `2026-10-26-strict-limit.py`, scripts `<magpie-data>/eagle-strict-limit/`)

Labels: eyes (26), card peaks/controls (12 + 4), N (134), BIF folder grades (116), H/C/P pairs (1478), diag **human** (eyes, peaks, diag
acceptance only); u_geo **human-derived**; card Burst Octaves peaks agent (owner-endorsed); rated-shoot shares agent measurement (no labels).
- Shares at 06fa9a1 (af_field, 4156 rated of the merged27 4172-frame set): 49/12/19/20 (target 5/15/35/45), 1643 at S 100; card-101 32/11/27/30,
  park1 73/14/9/4, park30sep 80/14/3/3; ISO < 1600 54/15/21/9, 1600-5000 36/7/21/36, 6400-12800 62/11/6/21, >= 16000 25/9/13/52; f/5.6 35 %
  Sharp vs f/7.1+ 71 %. Levelcheck 139/188 at 100.
- **Limit = calibration floor.** Forward lines fitted on u_t = log2 hypot(0.9, 0.6 airy, D_def), so u_lim(Ln 0) = u_c: in-focus frames read u_c
  on average; moving D_PIX / KD in labels and limit together leaves S at focus unchanged. In-focus measured floor (77 best-focus stacks):
  median e +0.02 [0, +0.12], q16 -0.19 [-0.24, -0.07]. Synthetic: one reading 50 % at S 100, min(u2, u_ew) 75 %.
- **D_PIX 0.9 is not measured:** ugeo.json F piles at 0.89-0.90 (20/59) and ~1.0 (7): F unidentified below the f/5.6 airy disc (optimizer start
  F = 1). Physics (LSF-peak disc 3.19 sigma, u_geo scale r 1.9): pixel only 0.485, pixel + OLPF 0.5 0.97; 0.9 <=> OLPF sigma 0.45 (inferred).
- **KD derived 0.42** (= 0.80 / 1.9; range 0.37-0.48 for r 1.66-2.19) vs fitted 0.6 (flat 0.3-0.8): limit -0.05/-0.10/-0.18/-0.22/-0.31/-0.40 oct
  at f/2.8/4/5.6/7.1/10/16. N AUC 0.688 -> 0.776, BIF AUC 0.692 -> 0.807 (checks, not fits).
- **Floor censor:** line meets the 0.45 px resolution floor at u -2.71 (useless). Censor at u_c: min form max(u_ew, u_c) ties every floor pair
  (Case 2 tie under any strict limit); posterior form (floor x Phi(b_ew (u_c - u) / sd_ew)) orders Case 2 by u2, drops floor eyes 0529/0698/0630
  to 45-61. Steep form at 0.45 px (Er) keeps eyes 65-82 but ties Case 2 under LK.
- **EpK** (KD_LIM 0.42 + posterior censor): shares 44/15/20/21, n100 873; levelcheck 88/188; pairs +0.30 [-0.08, +0.89], 23 flips (+16/-7),
  20 top-5 (+15/-5); ties at 100/100 38 -> 12; diag 2-7 pass (2: 90.5 < 97.4); eyes 20/26 (loss 1018: band edge 45.7 -> 44.0, u2 over-read 1.1
  oct); 0491 / 0010 -> Probably sharp. Killed: LQ/LQK (Case 5 73.6/70.9), LP (Case 4 tie, lenient at f/2.8), all min forms (Case 2 tie), EpQ
  (eyes 18/26). No physical limit reaches 5 % Sharp (LQK 40 %).
- Runtime defect: levelv3 caps on fa_tile75 `is None`; NaN passes (posterior skips it): 190/4172 shoot frames, 18 S changes.
- Open: refit forward lines with KD 0.42 in u_t (0.18 oct of EpK at f/5.6 is a label offset); f/2.8-4 static stack to measure D_PIX.

## 5ch. Case 0504 / 0505: Edge Capture by an outline entering the fixed AF box (eagle 2026-10-26; `notes/eagle/2026-10-26-case-0504-0505.md`, scripts `<magpie-data>/debug-0504-0505/eagle/`)

Owner pair **human** (0504 > 0505, 0505 motion-smeared; acceptance only, never fitted); everything else agent measurement. Burst 156, f/2.8 85 mm,
ISO 1250, sn_ref 1.56 (JPEG box), camera box 177 px, same box both frames. Main 51000b9 (merged30, level v3).
- First wrong stage = Box Edges. Head moved ~5 px in the fixed box; the jaw outline vs plaid shirt entered 0505's bottom 20 % (35 % of the
  selected px vs 9 %; v 0.210 vs eye 0.157). es_q75 JPEG 0.168 / 0.204, without bottom band 0.168 / 0.157; RAW 0.134 / 0.158 -> 0.135 / 0.123.
  v3 with the eye-only Box Edges: S 36.8 / 34.5 (owner order) vs runtime 36.8 / 48.4. JPEG split not the cause (RAW orders the same).
- RAW Edge Width same capture: 1.70 / 1.53 full, 1.71 / 1.83 without band, band alone 1.44 px (numpy masked read; parity 0.003 px).
- Burst 156 eye-only order monotone 0503 > 0504 > 0505 > 0506 > 0507; runtime rank puts the two jaw-captured frames (0505, 0506) above 0504.
- Capacity (largest es_q75 drop from leaving out one 20 % border band): 102EOSR5 1-in-14 sample 34/145 >= 0.15 log2, 17/145 >= 0.25; eyebox
  5/29, 3/29. Pair sets H/C/P (registered crops) are immune by construction: they cannot see this defect or its fix.
- Blur Meter 26.8 px on 0504 = one 56 px tile, lid-line end on cheek, La 4.8 / Lc 1.1 at 17 deg (Case 9 family, content). 0505's real smear is
  small and local: eye-region power -0.27..-0.45 log2 at phi 0 (0.10-0.40 cy/px); eye-only horizontal-gradient Box Edges bin -0.065 log2.
- KILLED here: Feature Median (outline eats the global top-10 % quota, lashes never selected: 0.167 vs 0.170); local cell quotas (44-88 px);
  hard inner crop (fixes the burst but drops every tile on 7/29 eye boxes and Case 3 0805: < 400 candidates).
- KILLED: Edge Orientation Fit smear check (sigma^2(phi) = s0^2 + L^2/12 cos^2(phi - theta) on selected px; synthetic theta within 6 deg, L
  +20 %, lines abstain): 0504 8.3 vs 0505 8.5 px; owner-sharp eyes 2-6 px; Case 9 2.0 (no false fire); motion eyes 0273 8.4, rest abstain.
  Eye anisotropy is as large as the smear.
- Open (owner decision / test): registered target placement in a burst (one-shot?) or Border Taper (Tukey-weighted candidates, sharplib);
  needs owner pairs on AF-box rows of moving-subject bursts.

## 5ci. First-pass accuracy-for-speed study (eagle 2026-10-26; `<magpie-data>/native-port/ACCURACY-IDEAS.md`, protos `<magpie-data>/native-port/accuracy-study/`)

- Cost (single-core CPU, bif 116 frames, about 225 ms/frame): crxfast window decode 110-124 (43 % of cycles in the CRX entropy line
  decoder; cost set by the window's bottom row; planes G1+G2 59.5, R+B 66.2, R+B PRUNE_HF 16.2); sharp_measure_tiles 20 (RAW) + 19 (JPEG),
  of which the two tile passes are 7; Empty Target 12.8 native (two complex double FFTs, Bluestein on sizes like 417 = 3·139); RAW Box grey
  13.6; JPEG region decode 13.5; RAW Edge Width 9; RAW Detail 4 (unused by level v3). About half the frames (bif 76/116; six rated shoots
  2415/5075 below ISO 1600) compute a RAW Box that S never reads, and the rest a JPEG `sharp_measure` that S never reads.
- Noise-first routing (decode greens, own sn_ref, then JPEG route: R/B pruned + no RAW Box; RAW route: no JPEG measure; hysteresis x1.25):
  S exact on 317 scored first-pass frames (0 flips, 0 rank changes; 4/81 JPEG-route frames move <= 1e-4 S points); JPEG-route frame -84 ms
  (-33 %), -105 with R/B left out entirely (S identical, n=317; R/B-only clipping untested).
- R/B carry real scene HF in the RAW Box grey: pruning their finest wavelet level lowers RAW Box Edges by a content-dependent amount (log2
  median -0.196 on 265 RAW-box frames; bif -0.01, N -0.21, eye -0.15) -> 19/281 level flips. No constant transfer; rejected for the RAW Box.
- Empty Target: one packed complex FFT (G1 + iG2, Hermitian split) + separable shift twiddles is exact (1.3e-15) and 2.15x faster; a float
  FFT 3.1x (s within 2e-6). Cropping the plane to a 2,3,5-smooth size changes s by up to 0.9 relative and flipped 1/317 frames
  (R52_0959 100 -> 5.8): the band sums are not robust to dropping edge rows. Killed.
- RAW Edge Width in float32: 0 state / core changes, |dlog2 s| <= 1.75e-6 (101 frames). Safe.
- Smear on the RAW grey instead of the camera JPEG: 41/251 decisions differ (box_mb corr 0.54); the smear thresholds are JPEG-specific.
- Box Edges is sensitive to the Scoring Tone scale: a median from a 1/4 subsample moves log2 Box Edges by p95 0.021, max 0.080 (218 frames).
- Exact early exits (derived from levelv3.level_of): RAW Edge Width can only lower u, so skip it when z_f < 3 or u2 <= u_lim (53 % of
  371 owner-set frames); the Blur Meter cannot reach the 30 px smear rule when exp_s x V_MAX < 30 (exp < 1/1000 s; 62 % of 5075 frames).
- 2026-10-27 R/B variants (277 RAW-box frames): in the RAW Box luma B has weight -1.3e-5/DN vs R +4.3e-5, G +5.0e-5 (camera matrix), so
  B adds 0.30x R's noise despite the lowest plane SNR (4.2 vs R 8.0). Dropping B (R full, B sites from greens) saves 30 ms decode,
  Box Edges log2 +0.012 median, 5 level flips, but pairs 1139.5 -> 1128/1478 with 8 top-5 flips (mostly H): parked. Pruning R costs
  more than pruning B (BE -0.114 vs -0.077 median); R+B pruned and greens-only both about -0.19.

## 5cj. Own Render (option A) vs the JPEG Box Switch, noise-binned (eagle 2026-10-27; `notes/eagle/2026-10-27-own-render.md`, protos `2026-10-27-own-render.py`, `2026-10-27-or-*.py`, outputs `<magpie-data>/own-render/`)

Picks **human** (H, C, P, L lowiso-raw t1+t2, R, V1, V2: 3435 decided pairs, 281 bursts); all readings agent measurement at ff16856.
Harness reproduces merged32 1139.5/1478 exactly; my RAW Box / JPEG greys equal rb_ / lib_es_q75_2p bit for bit. Burst bootstrap.
- Box Edges alone (two-pass, diffraction-fixed; missing = 0.5), < 1.70 (1285 / 189): S - J +0.8 [-1.1, +2.8]; J - O (Canon NR /
  demosaic / sharpening / DCT) +0.7 [-1.1, +2.4]; O - S (JPEG tone) -1.5 [-3.4, +0.3]; Hc - S (clip) -0.1; Ea - J +0.1 [-2.1, +2.4]
  (pre-registered non-inferiority PASS). >= 1.70 (2150 / 94): S - J +0.9; Ea - S -1.6 [-3.3, +0.1] (FAIL); E - S +1.0 [-0.3, +2.5];
  no NR (k 0) -6.0; k 2 -5.2 (Ea2 -8.3; at sn >= 6 -17: more NR creates false edge tiles, coverage 29 -> 79 %).
- Shown S (level v3, arm as Box Edges): RAW Box everywhere - runtime < 1.70 +0.1 [-1.4, +1.7]; JPEG everywhere >= 1.70 -0.7; Ea
  (RAW line) >= 1.70 -1.3 [-2.7, -0.1]; Hc >= 1.70 -0.7 [-1.4, -0.1]; k 2 >= 1.70 -3.8 [-6.8, -1.0]. H/C/P order stability vs runtime:
  RAW Box everywhere 1135.5 (11 flips +3/-8; top-5 (447, baseline top 5) 10 flips +3/-7); Ea < 1.70 1138.5 (12, +6/-6; top-5 12).
- Scoring Tone clips > 10 % of the box on 17.4 % of frames < 1.70 (8.7 % above; JPEG 0.5 %), but removing the clip moves nothing now
  (5aq's 11-point clip effect was merged14 with fa_p / es_n50 / one-pass tile75). Cause inferred, not shown.
- R52_2706 (acceptance): runtime (JPEG rejected) / Ea / Ea2 / S2 read 100 sharp; J 25.5, Hc / E / oracle O 65 likely.
- Cost: Ea tone = p99.9 + LUT, about the Scoring Tone's 2.8 ms (net 0). Retiring the switch: +35 ms on JPEG-route frames (48 %), -19 ms
  per CR3 frame if the JPEG sharp_measure runs only for J5 fallbacks: about -2 ms / frame (+17 if kept); forecloses 5ci's R/B drop.
- Verdict: retire the switch (RAW Box with k 1 and Scoring Tone at every noise); no Ea tone, no JPEG above 1.70, no stronger NR. Level
  checks (eye / card / N / diag) not yet run for it: required gate. Owner decision pending.


## 5ck. EOS R7 AF tracking ring decode (eagle 2026-11-18; scripts `<magpie-data>/body-noise-compare/afring/r7decode/`)

Research decode, no Canon reference. 44 R7 CR3s, 3 bodies (A fw 1.3.0 EFCS 21, B fw 1.0.1 mechanical 15 + 1 EFCS, C fw 1.1.0 electronic
7: firmware, body and shutter mode are confounded). Ground truth: ExifTool AFInfo2 and lens tags (Canon: group), DateTimeOriginal.
- 128-byte records (36 files) carry the R3-family area: +0x4e u16 cx, cy, w, h, AF image px, origin top left. Within 70 px (1 % of
  W) of the AFInfo2 box in centre and size in 22/26 (A 14/17, B 4/5, C 4/4); centre alone 24/26, median 34 px; exact 0/26;
  shuffled-file null 0.5 %. R6 III reference (decoded 168-byte ring): 38/44 centre within 70 px, median 32, exact 1/44, so AFInfo2
  is not a copy of the newest record on either body. 576 records: no value >= 8192; 55 all-zero areas (48 MF, 7 old records of one
  AI Servo file): w or h = 0 means no box.
- Raw point +0x70/+0x72 s16 (rel. AF image centre, y down): offset and frame decoded, meaning unverified: median 0 px from the area
  centre but 6/26 over 70 px; 19/26 within 70 px of AFInfo2; a constant point in MF files.
- 64-byte records (8 files, all body B): +0x30/+0x32 s16 match AFInfo2's centre in 2/2 One-shot files (22 and 1 px): upstream R10
  semantics hold, n = 2.
- +0x3e plain u16 = AF focus distance step in mm, = Canon:FocusDistanceLower (NOT the Track4: instance, which is swapped) in 27/28
  finite files (values up to 27270, so no bit mask); exactly 0x3ff6 where the lens tag reads 81.91 m in 8/8 (infinity code); 0 seen
  in old records before AF.
- Clock: +8 counts us from the power-on time stored as u32 at CameraInfo 0x86d (whole seconds, local wall time on the Unix scale,
  the zone of DateTimeOriginal). DTO + SubSec - (PowerOn + stamp) is 13 to 59 ms in 35/44; 9/44 lag 0.18 to 52 s, never lead, and
  the lag differs between files of one power-on (3.7 vs 6.7 s): use stamp differences only. 33 power-on values, 9 shared by 2-3 files.
- +0x10 = 9 marks an extra record at capture in AI Servo (rec 0 in 33/33 AI Servo files; 2 older ones seen in rings); it repeats the
  stamp of the next record (33/33). Absent in MF and 64-byte files. u32 +0x18 (same clock) in a 9-record is 47 to 113 ms after its
  stamp; newer records after an in-ring capture hold a value 72-74 ms later than the 9-record's. Candidate only.
- Counters: +4 steps by round(dt / sample period) on 770/788 adjacent pairs; +2 steps by 1 on 752/788 (0 on 23, 2-3 on 13).
  Origin not power-on (c / (stamp x rate) 0.24 to 1.45).
- Type byte +1 (0/2) follows body/firmware/shutter, not separable here. u16 +0x6e is a ms clock (stamp/1000 - value constant mod
  65536 in 35/36), origin unknown.
- Target: not decoded. The R3 offset +0x42 holds 0 to 0x27; +0x33 (0 to 5) is 5 on a leaf and 4 on a sign. With agent labels (5
  AI Servo frames whose box sits on an eye, sized to it, 4 dogs + 1 child), +0x5c = 0x12 in 5/5 vs 0/28 others and +0x12 = 0x0e in
  5/5 vs 3/28: candidates for a detection flag / class, n = 5. Why some files use 64-byte records (all body B, two sessions; best
  single tag 13/16) is unknown.
