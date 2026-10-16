# No-Edge Rule and sky-dominated AF boxes: burst R52_0001-0024 (eagle, 2026-10-17)

Question (magpie): on the user's burst R52_0012-0024 (101EOSR5 card, R5 Mark II, ISO 640-1250, RF70-200 F2.8 + RF2x,
1/4000 s) the user says "No-edge - bad" and "only one image is rated". Which inputs carry the Fusion p of R52_0022
(sharp) and R52_0023 (likely), whose AF boxes are mostly sky? Is the No-Edge Rule right? How should features be computed
so that content-poor parts of the box do not vote? What evaluation would prove a change?

Label sources: the user's statement on this burst ("No-edge - bad", "only one image is rated") is **human**. Every
statement below about what a crop shows is eagle's or magpie's visual reading (**agent** judgement), not the user's rating.

## 1. Answer

- R52_0022 reads sharp (p 0.857) because of one input: the RAW Detail ratio `lum_r2post` = +0.100, z = +2.14, logit
  term **+2.54**. Without it the logit is 1.79 - 2.54 = -0.75 plus whatever value replaces it.
- `lum_r2post` is computed over the whole AF box with one Hann window (`field/rawfeat.py:177`, `lum_features`). On
  R52_0022 the window centre, where the Hann weight sits, is empty sky, and the wing corner gets about 5 % of the weight.
  Both band sums are then noise: z_REF 1.32 (coarse band), z_B2 3.44 (fine band). The log ratio of two near-zero sums
  reads r2 = +0.78, and the posterior (`rawfeat.py:129-135`) shrinks it only to +0.10, because its variance uses
  1 / z^2 from z values that are about 2x too large (section 3.2).
- The same failure gives R52_0023 its p 0.811 (term +1.92, z_REF 8.89, r2 -0.10) and lifts R52_0013 (term +4.16, held
  down to p 0.408 only by fa_tile75 -3.83). Pure-sky boxes R52_0001, 0003 and 0004 read lum_r2post +0.17, -0.11 and -0.01
  (whole box): sharp-side values on empty sky. Those three are withheld today only because no edge tile qualifies.
- `fa_p` / `fa_tile75` already come from qualified tiles only, and `x_E` from the confirmed edge band only; they are
  not the cause (0022: -0.40, -0.24, -0.09).
- Fix, in order of effect: (1) compute the RAW Detail pair on content tiles only (Content Map, section 4); this alone
  moves 0022 from sharp 0.857 to unsure 0.36 and 0023 from likely 0.811 to unsure 0.10; (2) a coverage rule that
  withholds a box with too little content (level `notarget`, the page asks for a subject mask): 0012, 0022 and 0023
  withheld, 0016 kept.

## 2. Replay on current main (c6dfdcd), all 24 frames

Run: `tools/debug_replay.py --cr3 <symlink> --out <scratch>/eagle-noedge/replay/R52_00NN` (gates ignored, per-frame;
burst terms x_rel, Band Ladder and regdetail are not replayable). Table builder `<scratch>/eagle-noedge/table.py`,
output `current.json`. The stale run (worktree on 00c0523) and the current run agree exactly on every field compared
(p, level, tiles, lum_r2post, lum_z2_log10, x_E, box, z_B2) for R52_0012-0024: nothing in the 60 commits touched this
burst's single-frame numbers.

| frame | ISO | level (runtime) | p | qualified tiles | lum_r2post | term | why |
|---|---|---|---|---|---|---|---|
| 0001, 0002, 0004 | 640 | noedge | (0.617 indicative) | 0/25 | none | | own noise slope a unusable, no RAW Detail; No-Edge Rule |
| 0003 | 640 | noedge | (0.864 indicative) | 0/25 | -0.11 | +1.86 | No-Edge Rule (pure sky, agent view) |
| 0005-0011 | 800-1000 | none | | | | | multi-point AF frames, no single AF box; the replay has no target (the viewer uses the Subject Fusion zone; "lost" on the other viewer) |
| 0012 | 1000 | unsure | 0.047 | 1/1 | median (missing) | +0.30 | box 192 px; own a unusable (1 mean bin < MIN_BINS 3); fa_tile75 -3.04 |
| 0013 | 1000 | unsure | 0.408 | 9/49 | +0.69 | +4.16 | |
| 0014 | 1000 | unsure | 0.162 | 3/49 | +0.23 | +2.85 | |
| 0015 | 1000 | unsure | 0.016 | 20/28 | -1.43 | -2.02 | |
| 0016 | 1000 | unsure | 0.141 | 13/28 | -1.05 | -0.88 | |
| 0017 | 1000 | unsure | 0.086 | 12/28 | -1.43 | -1.96 | |
| 0018 | 1000 | unsure | 0.034 | 13/35 | -1.34 | -1.73 | |
| 0019 | 1250 | unsure | 0.128 | 17/42 | -0.87 | -0.36 | |
| 0020 | 1250 | unsure | 0.043 | 17/42 | -1.13 | -1.15 | |
| 0021 | 1250 | unsure | 0.024 | 8/42 | -1.38 | -1.92 | |
| 0022 | 1250 | **sharp** | 0.857 | 1/42 | +0.10 | **+2.54** | |
| 0023 | 1250 | **likely** | 0.811 | 2/42 | -0.11 | **+1.92** | |
| 0024 | 1250 | unsure | 0.025 | 16/42 | -1.35 | -1.81 | |

- "Only one image is rated": on current code exactly one frame gets a confident level, R52_0022 (sharp), and that
  frame's box holds a blurred wing corner on sky (agent view). 0023 gets likely from a tail tip. Everything else with a
  target is unsure; 0001-0004 are noedge; 0005-0011 have no single-box target in the replay.
- Side finding: the `why` text for a missing noise slope (`field/rawgate.py:606`) says "a box as wide as the frame
  leaves no pixels outside it". On R52_0012 the box is 192 px; the real cause is that its 224 px window gives 1 mean
  bin (< MIN_BINS 3, stage 02). The text is wrong for small boxes.

### 2.1 Term-by-term logit (stage 08), R52_0022 and R52_0023

logit = bias 0.280 + noise term + sum of terms (`field/merged.py` MAIN, `logit()` at `merged.py:358`).

| term | 0022 value | z | term | 0023 term |
|---|---|---|---|---|
| bias | | | +0.280 | +0.280 |
| noise (Ln) | rb_sn 2.55 | | +0.120 | +0.10 |
| fa_p | 0.110 | -0.86 | -0.397 | -0.45 |
| fa_tile75 | 0.194 (1 tile) | -0.21 | -0.238 | +0.09 |
| **lum_r2post** | +0.100 | **+2.14** | **+2.545** | **+1.92** |
| lum_z2_log10 | 0.537 | -1.95 | -0.424 | -0.42 |
| x_E | -1.058 | -1.25 | -0.092 | -0.07 |
| logit / p | | | 1.794 / 0.857 | 1.45 / 0.811 |

## 3. Why a near-empty box reads "sharp" on RAW Detail

### 3.1 Observation model

The reading is r2 = log10(S_B2 / S_REF), S = sum over band cells of Re[(G1+G2)(f) conj((R+B)(f))] of the Hann-windowed
mosaic. On a region with no scene structure in either band, S_B2 and S_REF are zero-mean noise. The ratio of two
zero-mean noises is Cauchy-like; its log is not Gaussian, and the delta-method variance 1/z^2 the posterior uses is
meaningless at z of order 1. When S_REF <= 0 the code reads -3.0 (soft); when S_REF > 0 by chance, r2 can be anything
up to about +1. So an empty box is a coin toss between "soft" and "sharp".

Probes (`<scratch>/eagle-noedge/probe_sky.py`, numpy `rawfeat.lum_features` on sub-windows of the RAW; reproduces the
runtime sums: 0022 whole box z_B2 3.44, z_REF 1.32, r2 0.78):

| R52_0022 sub-window | z_B2 | z_REF | r2 | lum_r2post (no diffraction shift) |
|---|---|---|---|---|
| whole box (runtime) | 3.44 | 1.32 | +0.78 | +0.03 |
| centre 512 px (sky) | 3.66 | -1.58 | NaN (S_REF < 0) | -1.66 |
| bottom-left quarter (sky) | -0.97 | 3.08 | -3.0 floor | -1.66 |
| top-right quarter (wing) | 3.62 | 66.1 | -0.90 | -0.93 |

The box's actual content (the wing) reads -0.93 (soft side). The whole box reads the sky.

- Pure-sky boxes of this burst, whole-box lum_r2post: 0001 +0.17 (a borrowed from 0003, its own a is unusable), 0003
  -0.11 (runtime), 0004 -0.01 (a borrowed). In this burst the "sharp" side of the coin comes up more often than for
  white noise.
- Fine-band cross power on sky is weakly positive: 256 px sky tiles of 0022 / 0003 / 0023 give mean z_B2 +0.64 / +0.22 /
  +0.68 (sd 0.8-2.2); whole-box sky z_B2 +2.5 to +4.1 on 4 of 4 pure-sky boxes. A flat (white) shared G/RB component
  would give r2 = log10(n_B2 / n_REF) = log10(5.33) = 0.73, close to the 0.69-0.78 seen. Neighbour-photosite noise
  correlation on flat sky (crosstalk check, `<scratch>/eagle-noedge/xtalk.py`, 150-390 k px per frame): |rho| <= 0.006 for
  R-G1, R-G2, G1-G2, R-B, at the resolution limit (sd about 0.0026). Cause not identified; the mechanism in 3.1 does
  not need it.

### 3.2 The z values of RAW Detail are about 1.94x too large (derived, checked numerically)

`lum_from_sums` (`rawfeat.py:207-229`) sets var(S_band) = n_cells x var(cell). Adjacent DFT cells of a Hann-windowed
field are correlated (white noise: rho 2/3 at lag 1, 1/6 at lag 2 per axis). A cross product of two independent fields
correlates as rho^2: per axis 1 + 2 (4/9) + 2 (1/36) = 1.944, two axes 3.78, so sd(S_band) is sqrt(3.78) = 1.94x the
assumed one. Check on pure Poisson-Gaussian noise through `rawfeat.lum_features` (`<scratch>/eagle-noedge/synth_null.py`,
`notes/eagle/proto/2026-10-17-content-restricted.py synthetic_null`): sd z_B2 1.92-1.95, z_REF 1.85-1.90 at 256 px;
1.60 / 1.62 at 1024 px. Real sky: a G-vs-shifted-RB null (64 px shift) gives sd 1.9-2.4.

Consequences: (a) the posterior variance v is about 3.8x too small, so it trusts noisy ratios; (b) lum_z2_log10 is
offset by about +0.29 (absorbed by the model's standardisation, except at Z_FLOOR); (c) on pure noise the runtime
posterior exceeds -0.30 in 5 % of trials and -0.75 (the training mean) in 9-10 % (200 / 40 synthetic windows): in the
Fusion Score a z of +1.1 or more, a term of +1.3 or more. Correcting KAPPA changes lum_r2post on every frame, so it
needs a Fusion refit; it is not needed to fix this burst (variant A below).

## 4. Proposal

### 4.1 Content Map (blur-tolerant: where is there a subject at all?)

Per 64 x 64 sensor px tile (32 half px): band-pass both green planes with a difference of Gaussians (sigma 1.5 and
6 half px, about 0.01-0.05 cycles per sensor px), take the green-pair product bp(G1) x bp(G2) (noise-unbiased), and
divide its tile mean by the noise variance of bp(G1) from the frame's model a m + b times the DoG noise gain. A tile is
content when that ratio is >= 1 (signal power in the band at least equal to noise power: visible structure).

Physics: defocus blur of sigma s sensor px keeps a fraction exp(-2 pi^2 s^2 f^2) of power at f; at f = 0.03 cycles per
px a 6 px blur keeps 53 %. A soft subject therefore stays content; flat sky with a smooth gradient has no power in the
band. This is why the map must not be the edge-tile qualification: a really soft subject (0014, blurred bird) qualifies
3 of 49 edge tiles but 21 % content.

### 4.2 Content-restricted RAW Detail

Split the box into 128 x 128 sensor px tiles, each with its own Hann window; keep the tiles that are at least half
content; sum S_B2, S_REF and their noise variances over the kept tiles; ratio and posterior as today. Optional (variant
B): divide z by KAPPA = 1.94, and when z_REF < 5 on content read "nodetail-soft" (r2 = NaN path, about -1.65): content
with no detected 0.05-0.10 band is blurred by more than about 4 px. No content tile: the reading is missing.

Prototype: `notes/eagle/proto/2026-10-17-content-restricted.py` (numpy only; `content_map`, `restricted_lum`, `analyse`;
synthetic test and real-frame runner). Core of it:

```python
def content_map(g1, g2, a, b):                      # half-res green planes, DN above black
    bp1 = blur(g1, 1.5) - blur(g1, 6.0)             # DoG band-pass, about 0.01-0.05 cycles per sensor px
    bp2 = blur(g2, 1.5) - blur(g2, 6.0)
    prod = bp1 * bp2                                # E[prod] = band signal power (G1, G2 noise independent)
    vn = (a * local_mean + b) * dog_noise_gain()    # noise variance of bp(G1) per px
    snr[tile] = prod[tile].mean() / vn[tile].mean()
    return snr, snr >= 1.0

def restricted_lum(tile_sums_of_content_tiles, a):
    S_B2, S_REF = sum of the tiles' sums
    var_B2, var_REF = sum of (G-noise x RB-noise per cell) x n_cells over the tiles   # as rawfeat.lum_from_sums
    z2, zr = S_B2 / sqrt(var_B2), S_REF / sqrt(var_REF)                            # variant B: / KAPPA
    r2 = log10(max(S_B2, 1e-3 S_REF) / S_REF) if S_REF > 0 else NaN
    return rawfeat.posterior(r2, z2, zr, shift)
```

Synthetic check (1024 x 1536 box, subject with 1/f^2 texture in the top-right corner, a 3, b 250, 4 seeds; derived
mechanism checked numerically):

| corner share | blur sigma px | whole-box lum_r2post | restricted lum_r2post | content share |
|---|---|---|---|---|
| 0.12 | 0 | -0.44 | -0.28 | 0.14 |
| 0.12 | 1 | -0.91 | -0.76 | 0.15 |
| 0.12 | 3 | -1.23 | -1.57 | 0.18 |
| 0.12 | 6 | -1.27 | nodetail (B) | 0.18 |
| 0.50 | 0 / 1 / 3 / 6 | -0.29 / -0.78 / -1.72 / -1.23 | -0.36 / -0.86 / -1.68 / -1.34 | 0.56-0.64 |
| sky only | | -1.41..-1.65 (these seeds) | no content | 0.00 |

The restricted reading spreads a small-corner subject over a wider range (-0.28 to -1.57 against -0.44 to -1.27):
the sky no longer dilutes it. Pure sky gives no content (share 0.000 in 4 of 4).

### 4.3 Coverage rule (replaces "no tile qualified" as the only withhold for a box target)

Withhold the level as `notarget` ("the box holds almost no subject; draw a subject mask") when either

- content share of the box < S_MIN = 0.15, or
- content area < A_MIN = 4 Content Map tiles (16,384 sensor px^2 = one 128 x 128 RAW Detail tile: the smallest
  region on which the 0.05 cycles per px band has about 190 cells).

Keep the No-Edge Rule for boxes that pass coverage but have no qualified edge tile (content present, no crisp edge).
With a subject mask, the same rule runs on the mask: share = content tiles in the mask / mask area.

Physical reasoning: the level says "the subject in the target is sharp". If structure covers under 15 % of the box, the
box is not a target, and any reading is a reading of sky or of the noise floor. A fraction alone is not enough for tiny
boxes (0012: 22 % of a 192 px box, about 8 k px^2, below one RAW Detail tile), so an absolute area floor joins it.

### 4.4 What it changes on this burst (`<scratch>/eagle-noedge/whatif.py`, `whatif.json`)

Variant A = content-restricted RAW Detail with the runtime posterior; B = with KAPPA and the z_REF gate; the rule is
applied on B's content share. The diffraction shift of the runtime is carried over. `a` borrowed (labelled) for 0001,
0002, 0004 (1.781, from 0003) and 0012 (2.688, from 0013), whose own slope is unusable.

| frame | now | p now | content share | content tiles (128 px) | p A | p B | level with A | level with rule |
|---|---|---|---|---|---|---|---|---|
| 0001 | noedge | | 0.000 | 0/30 | | | noedge | noedge (also notarget) |
| 0002 | noedge | | 0.030 | 2/30 | | | noedge | noedge (also notarget) |
| 0003 | noedge | | 0.000 | 0/30 | | | noedge | noedge (also notarget) |
| 0004 | noedge | | 0.000 | 0/30 | | | noedge | noedge (also notarget) |
| 0012 | unsure | 0.047 | 0.222 | 0/1 | 0.047 | 0.047 | unsure | **notarget** (area 2 map tiles < 4) |
| 0013 | unsure | 0.408 | 0.202 | 19/96 | 0.123 | 0.000 | unsure | unsure |
| 0014 | unsure | 0.162 | 0.209 | 23/96 | 0.001 | 0.001 | unsure | unsure |
| 0015 | unsure | 0.016 | 0.440 | 26/52 | 0.015 | 0.015 | unsure | unsure |
| 0016 | unsure | 0.141 | 0.444 | 24/48 | 0.088 | 0.088 | unsure | unsure (kept) |
| 0017 | unsure | 0.086 | 0.311 | 24/60 | 0.128 | 0.128 | unsure | unsure |
| 0018 | unsure | 0.034 | 0.285 | 25/72 | 0.029 | 0.029 | unsure | unsure |
| 0019 | unsure | 0.128 | 0.363 | 34/84 | 0.253 | 0.253 | unsure | unsure |
| 0020 | unsure | 0.043 | 0.464 | 45/84 | 0.037 | 0.036 | unsure | unsure |
| 0021 | unsure | 0.024 | 0.175 | 18/84 | 0.086 | 0.076 | unsure | unsure |
| 0022 | **sharp** | 0.857 | **0.110** | 12/77 | **0.356** | 0.243 | unsure | **notarget** |
| 0023 | **likely** | 0.811 | **0.035** | 3/77 | **0.095** | 0.095 | unsure | **notarget** |
| 0024 | unsure | 0.025 | 0.304 | 30/77 | 0.010 | 0.011 | unsure | unsure |

- 0012 and 0022 withheld, 0016 kept, as asked. 0023 (tail tip, 3.5 %) withheld too.
- The restriction alone (variant A) removes both false confident levels. The rule then decides rated vs asked for a
  mask.
- After the change no frame of this burst reads sharp or likely. Whether any frame deserves sharp (0016 shows feather
  detail in magpie's view; RAW readings put it on the soft side: whole -1.05, restricted -1.23) is a question for the
  user, not something this change decides.
- The 0013 / 0014 split between A and B (0013 0.123 vs 0.000) is the z_REF gate: a strongly blurred bird has no
  detected 0.05-0.10 band. Agent view of the crops: both are strongly blurred birds.

## 5. Risks

- Small subject in a large box (a distant bird in a Zone or Expand AF box): `notarget` instead of a level. Intended by
  the user's model (frames without a usable target stay unrated; the page prompts the subject mask), but it raises the
  number of unrated frames. Measure the rate on the 854 set and the 9,310-frame field library before shipping;
  if it exceeds a few percent, lower S_MIN or apply it only above a box size.
- Eye-AF boxes (about 200-300 px): share near 1 on a face, 9-20 map tiles; pass. Boxes under 128 px fail A_MIN by
  construction; they already fail the RAW Detail window today.
- Soft subjects on smooth backgrounds keep coverage only if the DoG band still sees them. A blur beyond about 12 px
  sigma (power at 0.03 cycles per px < 0.1 %) on a low-contrast subject could fall below SNR 1 and be called notarget
  instead of soft. Test on the 854 soft frames.
- High ISO: the content threshold scales with noise; dark low-contrast subjects at ISO >= 12800 may lose content tiles.
  The Edge Gated Cross spike lost at ISO >= 6400 (KNOWLEDGE 5c: PG0 -0.068); this design differs (tile-level choice with
  a blur-tolerant map, each tile its own window, no mask edge inside the FFT), but the same band must be checked.
- 128 px tiles each with a Hann window lose about 60 % of the variance-weighted samples at tile borders compared with
  one big window; z drops, the posterior shrinks more. On content-rich boxes in this burst (0015-0020) the restricted
  lum_r2post is within 0.07 of the whole-box one except 0016 -0.18, 0017 +0.15 and 0019 +0.25; no level changes.
- KAPPA (variant B) changes every frame's lum_r2post; ship only with a Fusion refit and its own paired test.
- The Content Map needs the noise slope a; frames whose own a is unusable (0001, 0002, 0004, 0012 here) need the
  folder fallback, which a single-frame replay does not have.

## 6. Evaluation

Human truth: the user's pairwise picks (`magpie-data/pairs-hiiso-state4/picks.csv`: 1,260 frame-frame rows over 21
stacks of the 2026-10-14 high-ISO set, 642 L / 532 R / 64 ties / 22 undo) and the user's statement on this burst. The
854 set (839 rows, user grades) is the second human set.

1. This burst (human statement): after the change no frame of 0012-0024 is sharp or likely on a box with share < 0.15;
   0012 and 0022 are notarget; 0016 keeps a level. Pass/fail, no statistics.
2. Picks, non-regression (the high-ISO stacks are scene crops that fill the box, so little should move): within-stack
   pair accuracy of Fusion p on decisive frame-frame pairs, current main vs (A) and vs (A + rule), same rows; paired
   difference with a stack-level bootstrap (resample the 21 stacks, 2,000 draws), 95 % CI. Withheld frames drop their
   pairs from both arms; report how many. Kill: CI upper bound < 0, or point estimate < -0.01, or more than 2 % of the
   picked frames become notarget (they all have a visible subject).
3. 854 set: AUC (target sharp vs soft) of current vs (A), paired, burst bootstrap, per ISO band (< 1600 / 1600-5000 /
   >= 6400); the same on the subset with content share < 0.30, where the win should appear. Count notarget frames and
   their grade mix. Kill: pooled paired AUC CI upper < 0, or ISO >= 6400 point < -0.01, or notarget frames graded sharp
   with a visible subject (agent check of crops, labelled) in more than a third of the withheld ones.
4. Low-ISO false sharp (KNOWLEDGE section 3, round 3: v1 calls 10 of 11 user-soft low-ISO zones sharp): recompute (A) on
   those 14 zones. If the false sharp there was sky or flat dilution, (A) should move them; a direct check of the open
   question in section 6 of the knowledge base.

Cases it should win: subject in a corner of a mostly empty box (this burst); a thin sharp structure on flat sky (the
area-dilution failure of v1). Cases it may lose: boxes where the "flat" part carries real fine texture below the
content threshold (fine grass, distant foliage at high ISO), where the whole-box sum had more samples.

## 7. Files

- Replay (current main): `<scratch>/eagle-noedge/replay/R52_0001..0024/` (summary.md, stages/, images/).
- Tables: `<scratch>/eagle-noedge/current.json`, `stale.json`, `whatif.json`, `restricted.json`.
- Probes: `<scratch>/eagle-noedge/probe_sky.py`, `null_probe.py`, `synth_null.py`, `xtalk.py`, `borrowed_a.py`,
  `whatif.py`, `table.py`.
- Prototype: `notes/eagle/proto/2026-10-17-content-restricted.py`.

`<scratch>` = `sparrow-scratch` beside the repository checkout.
