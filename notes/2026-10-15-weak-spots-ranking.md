# Weak spots of the sharpness readings: ranking, and the Green Detail term test (eagle, 2026-10-15)

Labels: **human** only (the 854-set grades G, the near-miss `user_grade` N, the Pair Rating picks P as the pair scale of
`r1-weights/frames_u.csv`, picks-5). No agent labels anywhere. Naming: **Green Detail** (formerly S1; code name
`green_detail`, column `gd_z`) is E_S / var_hpS of S = G1 + G2s: the noise-normalised in-band high-pass energy of the two
green planes, G2 shifted onto the G1 positions. It is not the Alias Meter (G1 - G2s).

User decision recorded here (2026-10-15): the very-soft rank is dropped ("Soft is enough, the shot is unusable anyway").
Levels are sharp / likely / unsure (unsure = everything below the 0.45 cut). The 0.10 cut and L3 are gone; soft and
very-soft grades are low priority. Calibration matters only for the sharp cut (0.82, limit L1) and the likely cut (0.45,
limit L2).

## 1. Answer

- The Green Detail term on the AF box or on the subject zone adds nothing to merged11. Every box and zone variant fails
  the kill rule on P (paired pair-accuracy gain CI includes 0 or is negative). KILLED.
- The P advantage of Green Detail (0.854 vs merged11 0.761) is not a region effect (eye or head) but a **registration**
  effect: on the pair crop every frame of a burst shows the same scene content, so a burst-relative Green Detail measures
  blur, not content change. It holds on bursts whose pair crop is the AF box (part af: 0.718 vs 0.620 on the box).
- An automatic version (Registered Green Detail: a 480 px crop on the AF box of the burst's highest-p frame, registered in
  every frame with `pairs.match_part`, burst-relative term on merged11) gains on P +0.018 [+0.005, +0.032] pair accuracy
  (all rows, fallback 0 for unregistered frames) and +0.021 [+0.002, +0.039] at the sharp end. It passes the formal kill
  rule (no G band loss, no clear N loss), but G and N cannot see a gain: only 32 % (G) and 45 % (N) of their frames
  register, and on those merged11 is already at 0.937 / 0.956 pair accuracy. **Not validated off P. Do not ship yet.**
- Ranking: (1) registration-based burst-relative reading, (2) the high-ISO burst verdict cut, (3) sharp-end resolution
  (same fix as 1), (4) calibration of the 0.82 / 0.45 cuts, (5) motion vs defocus, (6) low-ISO false sharp, (7) anchor
  alias bias (measured: negligible).

## 2. Part A: ranking by expected gain per effort

1. **Registration / region (spots 1 and 2 merged).** Evidence: section 4 below; Green Detail on the registered pair crop
   0.851 vs AF box 0.749 (same metric, P); the automatic registered crop 0.805 alone and +0.018 on merged11. Testable
   question: does Registered Green Detail add on labels where most frames register and merged11 is not at its ceiling?
   Cost: medium (registration is already in `field/pairs.py`; af_field has no burst registration). Expected gain: +0.02
   pair accuracy on P (measured), more if registration coverage rises (on P 93 % of frames register, on G 32 %). Blocked
   on: labels that can see it (Pair Rating bursts not in P, or a new rated round on bursts with static subjects); a
   registration that chains frame to frame for long bursts (G bursts reach 86 frames).
2. **High ISO >= 6400 burst verdict (spot 4).** Evidence: verdict (es_rel >= 0.75) pair accuracy 0.531 on N vs level
   0.714 (KNOWLEDGE 5g); b34 all sharp. merged11 on P at ISO >= 6400 0.678 (437 pairs, 16 bursts); registered Green Detail
   adds +0.026 [+0.001, +0.050] there. Testable: replace the fixed es_rel cut by a burst-relative or noise-band cut, score
   on N and P. Cost: small (rule change plus a test). Gain: large on b34-like bursts. Blocked on: nothing.
3. **Sharp end (spot 1).** merged11 pacc_s 0.652 (650 pairs, both D < 3 px). Box and zone Green Detail add nothing
   (+0.001 or less); the registered crop adds +0.021 [+0.002, +0.039]. Same fix and same blocker as item 1; plus the user's
   discrimination step W75 0.14 log2 is near the pair-scale se (0.31 log2), so sharp-end labels are noisy.
4. **Calibration (spot 3, reduced by the 2026-10-15 decision).** Only the 0.82 (L1 3.02 px) and 0.45 (L2 6.90 px) cuts
   matter now. Slope 0.40: merged11 is overconfident on px, but this moves calibration, not ranking (R1). Purity 0.90 at
   0.82 with reach 0.65. Testable: recalibrated cut by px target, purity/reach with burst CI. Cost: small. Gain: small
   (cuts already at the purity edge). Blocked on: L2 rests on 5 soft frames (soft grades now low priority, so L2 stays
   loose; the 0.45 cut equals the px-mapped L1 cut, 0.45 [0.22, 0.64], so it is anchored without L2).
5. **Motion vs defocus (spot 6).** Pair scale reads motion frames at 5-7 px, like slight defocus; Smear Ellipse untested on
   real labels. Cost: medium. Gain: unknown (6 motion-marked frames in P). Blocked on: motion labels, Set 8 capture.
6. **Low-ISO false sharp (spot 5).** Round 3, 14 tiles. P ISO < 1600 is merged11's best band (0.849, 212 pairs); G has no
   negatives there (50 rows, all sharp). Cost: medium. Gain: unmeasurable now. Blocked on: soft low-ISO grades.
7. **Anchor alias bias (spot 7), measured.** `notes/eagle/proto/2026-10-15-anchor-alias-bias.py` (synthetic, noise-free,
   1/f grey scene, base disc D0 1.4 px, OLPF 1 px, pixel box, bilinear demosaic, 3 seeds). Equivalent true disc of a
   per-plane anchor, matched on rendered luma power:
   - band 0.10-0.25 cycles per sensor px (in-band check): Dt = D_a exactly (1.0-6.0 px).
   - band 0.25-0.50 (beyond the plane Nyquist limit): 1.0 -> 0.88, 1.5 -> 1.30, 2.1 -> 1.85, 3.0 -> 2.60, 4.2 -> 3.55,
     6.0 -> 3.90 px.
   - band 0.10-0.50 (all fine detail): Dt = D_a within 0.05 px; label hypot(D_a, D0) vs look: 0.00 to -0.02 log2.
   - Worst case (an observer who reads only the beyond-Nyquist band): anchor 3.0 px looks 2.97 instead of 3.31 px
     effective, -0.16 log2, about one W75 step. Base blur, OLPF and pixel aperture leave too little power out there to
     matter. Not worth a fix now; fix `anchor_plane` on the quincunx only when it is touched for another reason.

## 3. Part B: Green Detail term on merged11 (box and zone)

Protocol (`notes/eagle/proto/2026-10-15-s1-term-run.py`, `-eval.py`; outputs `magpie-data/_scratch/s1-term/`):
- Term x = ln(max(GD, 0) + 0.1); `abs` as is, `rel` minus the burst median. Pre-declared.
- Models, LOBO logistic inside each set, ridge 1: M0 = logit(p_merged11); OFF = M0 as fixed offset + c + w x (primary);
  JOINT = c + a M0 + w x (secondary). Targets: G and N sharp vs rest, P D < 3 px.
- Regions: AF box (square, side clamp(max(w, h), 256, 768)); subject zone (mask source of `af_viewer.track_subject`,
  approximated as in `eagle-b46/subj_batch.py`, 256-1024 px a side); zone|box (zone where a mask exists, else box);
  pair crop (P only, circular).
- Rows: G 835 of 854 (4 frames on an unmounted card, 15 without merged11 p), 47 bursts, 510 sharp; zones on 510.
  N 208, 14 bursts, 145 sharp; zones on 72. P 371 (377 in fits, 6 without p), 40 bursts, 243 with D < 3 px; zones 174.
- Metrics: G and N AUC (pooled, per ISO band) and within-burst sharp-vs-rest pair accuracy; P pair accuracy (|du| > 0.28
  log2; 1337 pairs), pacc_s (both D < 3 px; 650 pairs), AUC of D < 3 px. Burst bootstrap 1000, paired, LOBO scores fixed.
- Check: the Green Detail values reproduce the Alias Meter run exactly on the box (377 / 377) and the crop (371 / 377;
  item 2 differs because picks-5 has a new crop).
- Caveat: merged11 weights were fitted on the 854 set, so M0 on G is in-sample (optimistic by about 0.01 AUC).

Results, paired difference against M0 [95 % burst CI] (full logs: `eval-main.txt`):

- P box abs: pacc OFF -0.001 [-0.003, +0.000], JOINT +0.000 [-0.003, +0.004]; pacc_s OFF -0.002; AUC OFF -0.011
  [-0.018, -0.006]. Green Detail alone 0.750.
- P box rel: pacc OFF -0.001 [-0.003, +0.001], JOINT +0.008 [-0.007, +0.022]; ISO >= 6400 JOINT +0.026 [+0.004, +0.053].
- P zone|box abs: OFF -0.001 [-0.005, +0.002]; rel: OFF +0.007 [-0.005, +0.019], JOINT +0.003 [-0.018, +0.022].
- P zone-only (174 rows, 26 bursts, 529 pairs; M0 0.824): abs OFF -0.002; rel OFF +0.006 [+0.000, +0.013], JOINT -0.023
  [-0.053, +0.000]; AUC OFF -0.012 [-0.021, -0.005].
- P crop (circular): abs OFF +0.001 [-0.001, +0.004]; **rel OFF +0.039 [+0.022, +0.063]**, JOINT +0.057 [+0.029,
  +0.097]; pacc_s rel OFF +0.030 [+0.015, +0.049]; per band rel OFF < 1600 +0.033 [+0.005, +0.064], 1600-5000 +0.025
  [+0.008, +0.045], >= 6400 +0.063 [+0.021, +0.122]. Green Detail alone 0.851.
- G (all variants): pacc d within -0.009..+0.001; AUC per band d -0.003..+0.003, except zone-only rel ISO >= 6400 OFF
  -0.012 [-0.037, +0.007]. Full-data OFF weight on box abs +0.019 per unit x: the fit itself does not want the term.
- N box rel: pacc OFF +0.017 [-0.038, +0.069], AUC +0.031 [-0.008, +0.065]; ISO 1600-5000 (4 bursts) +0.079 [+0.000,
  +0.130]. N box abs: -0.001 [-0.007, +0.004]. N zone-only rel (72 rows, 11 bursts): -0.032 [-0.167, +0.000].
- Sensitivity on P (`eval-P-no2.txt`, `-no27`, `-no15-40`): every box and zone conclusion unchanged; crop rel OFF +0.037
  (no item 2), +0.033 (no 27), +0.040 (no 15, 40), all CIs above 0.

Kill rule (adopt only if P pacc gain CI > 0, no G ISO-band AUC loss > 0.01, no N loss with CI below 0):
- box abs OFF / JOINT: KILL (P). box rel OFF / JOINT: KILL (P).
- zone|box abs / rel, OFF / JOINT: KILL (P).
- zone-only abs OFF / JOINT: KILL (P). zone-only rel OFF: KILL (P CI touches 0; G ISO >= 6400 -0.012). JOINT: KILL.
- crop rel: passes P, untestable on G and N (no pair crop there; circular). Not adoptable as such.

Why the crop wins (P, burst-relative Green Detail, within-burst pair accuracy; scratch split script):
- all 40 bursts: M0 0.760, box 0.749, crop 0.854.
- crop centre within 300 px of the AF box (27 bursts): 0.787 / 0.777 / 0.852; farther (13): 0.679 / 0.672 / 0.858.
- by part: af (7 bursts) 0.591 / 0.620 / 0.718; eye (4) 0.782 / 0.782 / 0.837; head (22) 0.828 / 0.772 / 0.908; zone
  (7) 0.728 / 0.786 / 0.849.
- The crop wins even where it is the AF box. The difference is the registration: the pair crop follows the same content,
  the AF box follows the AF point and its content (background share, branch, feather) changes frame to frame. Region
  size helps too (480 px vs 256 px for a typical box).

## 4. Follow-up run: Registered Green Detail (automatic, no human input in the crop)

`notes/eagle/proto/2026-10-15-green-detail-reg-run.py` and `-reg-eval.py`; outputs `reg_{G,N,P}.csv`, `reg-eval-*.txt`.
Reference frame = highest merged11 p of the burst; crop 480 px on its AF box centre; template the centre 360 px (G1);
each frame searched in 600 px windows (reference centre, and its own AF box centre when it moved), `pairs.match_part`,
accepted at score >= 0.7, ncc >= 0.5 (the pair page's rules). Term: burst-relative ln Green Detail over the registered
frames (bursts with >= 2). Fallback: unregistered frames get x = 0.

Coverage: P 346 / 371 (0.93, 39 bursts); G 264 / 835 (0.32, 37 bursts); N 93 / 208 (0.45, 11 bursts).

- P, registered rows (1198 pairs): M0 0.780; OFF 0.800, **+0.020 [+0.006, +0.034]**; JOINT +0.030 [+0.009, +0.048];
  alone 0.805. pacc_s (590 pairs): OFF +0.023 [+0.002, +0.043]. Bands: < 1600 +0.019 [-0.014, +0.052]; 1600-5000 +0.014
  [-0.001, +0.031]; >= 6400 +0.030 [+0.000, +0.065]. AUC ISO 1600-5000 +0.018 [+0.004, +0.030].
- P, same rows, burst-relative Green Detail on the unregistered AF box: OFF +0.009 [-0.000, +0.019], alone 0.751. The
  registration doubles the gain and lifts the reading alone from 0.751 to 0.805.
- P, fallback (all 371 rows, 1337 pairs): M0 0.760, OFF **+0.018 [+0.005, +0.032]**, JOINT +0.028 [+0.008, +0.047];
  pacc_s +0.021 [+0.002, +0.039]; ISO >= 6400 +0.026 [+0.001, +0.050].
- P sensitivity, fallback OFF: no item 2 +0.018 [+0.004, +0.032]; no item 27 +0.015 [+0.003, +0.027]; no items 15, 40
  +0.022 [+0.007, +0.036].
- G fallback (835 rows, 5480 pairs): pacc +0.001 [+0.000, +0.003]; AUC pooled +0.000 [-0.003, +0.003], 1600-5000 -0.000,
  >= 6400 +0.001. Registered rows only (474 pairs): M0 0.937, OFF -0.002 [-0.004, +0.000]; AUC +0.002 [-0.006, +0.010].
- N fallback (748 pairs): pacc +0.003 [-0.005, +0.013]; AUC pooled +0.018 [-0.015, +0.040], >= 6400 +0.023 [-0.002,
  +0.048], < 1600 -0.190 [-0.250, +0.000] (10 rows, 3 non-sharp). Registered rows only (228 pairs): M0 0.956, OFF -0.004
  [-0.031, +0.000].
- Kill rule, fallback OFF: P pass, G pass (no band below -0.01), N pass (no CI below 0). Formally adoptable.
- Verdict: **hold**. The gain stands on P alone. G and N cannot see it: the frames that register are the static ones where
  merged11 is already near its ceiling. P is not circular in the crop any more (the crop is chosen by the machine), but P
  labels were made on registered crops, so they favour any registered reading. Kill criterion for the next test: on a
  label set where >= 60 % of frames register, OFF fallback gain CI must exclude 0 and no ISO band may lose more than 0.01.

## 5. Runtime cost (for sizing a sparrow job; not yet recommended)

- What exists: `field/aliasmap.py` already moves G2 onto G1 (`g2_on_g1`, 16-tap Lanczos) and has the noise model per px
  (Frame Noise a, Dark Strip b). `field/pairs.py` has `match_part` and the whole burst registration (viewer Pair Rating
  page only). af_field has no burst registration; its RAW box readings use the shrunk decode.
- What is missing: Green Detail itself (S = G1 + G2s, hp = S - Gauss(S, 1 plane px), E_S - noise, over var_hpS; about 20
  lines next to `aliasmap.alias_maps`); a full (not shrunk) decode of the region, because the noise model must hold;
  the burst registration in af_field (reference choice, template, search, accept rule); the burst-relative term and a
  merged11 offset weight (fitted w about 2.2 per unit ln GD on P).
- Measured cost (numpy, 1 core, ISO 12800 frame): window decode 34 ms (256-768 px); Green Detail with the jackknife
  readings 7 / 23 / 68 ms at 256 / 512 / 768 px (Green Detail alone is cheaper); Frame Noise 0.37 s if not cached. The
  registration run took about 0.4-0.5 s per frame per core in numpy (two 600 px decodes, NCC by FFT, the 480 px reading),
  so a 7000-frame shoot is about 1 h single core, about 6 min on 12 workers. A C++ port of the reading is about 5 ms.
- Sizing: Green Detail on the box alone is a 1-day job but buys nothing (killed). The useful form needs registration in
  af_field: 2-3 days plus a viewer pass. Size it only after the validation test of section 4 passes.

## 6. Derived, checked, measured, guessed

- Measured (**human** labels): every AUC and pair accuracy above.
- Checked: Green Detail reproduces the Alias Meter run (box 377 / 377, crop 371 / 377); the anchor bias method returns
  Dt = D_a exactly in-band.
- Derived: the anchor alias error lives only beyond the plane Nyquist limit (in-band content gets the right OTF).
- Inferred, not tested: the registration effect is content constancy (the content in the AF box changes between frames);
  the bilinear demosaic in the anchor test understates what MHC shows beyond Nyquist (worst case given as a bound).
- Guess: a chained registration (frame to frame) would raise G coverage above 60 %.

## 7. Handoff commands

```sh
source <magpie-data>/agent-env.sh
export MAGPIE_SCRATCH=<magpie-data>/_scratch/s1-term/tmp OMP_NUM_THREADS=1
$MAGPIE_PY <magpie-data>/_scratch/s1-term/subj_batch_safe.py <scratch>/r1-weights/af/frames.csv <scratch>/s1-term/pathsP.txt <scratch>/s1-term/subjP.jsonl 6
$MAGPIE_PY notes/eagle/proto/2026-10-15-s1-term-run.py --sets G N P --jobs 8
$MAGPIE_PY notes/eagle/proto/2026-10-15-s1-term-eval.py --boot 1000 --out <scratch>/s1-term/eval-main.txt
$MAGPIE_PY notes/eagle/proto/2026-10-15-green-detail-reg-run.py --sets N P G --jobs 10
$MAGPIE_PY notes/eagle/proto/2026-10-15-green-detail-reg-eval.py --boot 1000 --out <scratch>/s1-term/reg-eval-main.txt
python notes/eagle/proto/2026-10-15-anchor-alias-bias.py
```
