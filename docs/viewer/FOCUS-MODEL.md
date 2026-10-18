# Focus model

The [Algorithm map](ALGORITHMS.md) lists every algorithm on this page under a two-word name (for example Absolute Focus for `focus_abs`, Detail Contrast for the `cpp` contrast model, Fusion Score for the merged model), with what feeds into what and the switches that turn each one off.

Absolute Focus, the viewer's first focus rating, is an absolute, noise-robust estimate of whether the bird in the AF box is sharp (history: the level shown today is the Fusion Score's, see [Current model](#current-model-as-of-merged12)). It is implemented in `field/focus_abs.py` and called from `field/frame.py` (`analyse`) for every frame with a single subject box. The box model below is as of commit `05f1564` (`MODEL_V = 'fa2'`, `CACHE_V = 'f5'`). The bird model `fa4` (`CACHE_V = 'f7'`) once decided the level from the detector's subject features; the analysis pass no longer runs the detector, so it no longer applies to new rows; see [Bird model (fa4)](#bird-model-fa4). Rows of the `cpp` box backend (the C++ sharpness library) have their own features and model, in `field/cppmodel.py`; see [cpp box backend](#cpp-box-backend). A second rating mode, *Subject*, rates all of the subject wherever the AF box is, without the tiles that something else in focus crosses, on the subject you select with T; see [Subject mode and subject sources](#subject-mode-and-subject-sources).

## Current model (as of `merged12`)

See [Merged model `merged12n`](#merged-model-merged12n-exposure-noise-as-the-noise-input) (the noise input) and [Merged model `merged12`](#merged-model-merged12) for the current model; the text of this section from here on describes `merged11z` and is kept as history.

This page records how the focus model grew, so most of it is history. Where things stand now (the shipped constants are in [DEVELOPMENT.md](DEVELOPMENT.md#cache_v-and-model_v), the algorithm names in [ALGORITHMS.md](ALGORITHMS.md)):

- **The level of a CR3 frame is the Fusion Score's**, not `focus_abs`'s: a logistic model, `merged.MODEL_V` `merged11z`, on the RAW Box features `fa_p` and `fa_tile75`, the two RAW Detail features and the RAW Edge Width `x_E`, each with a measured-noise interaction. No JPEG pixel enters it; the JPEG-only `J5` model scores a frame only when it has no RAW Box noise (not a CR3, a failed decode, a box under 32 px). Complete bursts add the Registered Green Detail and Burst Octaves terms to the logit of `mg_p` (Burst Registration, Burst Octaves; `MAGPIE_RGD=0` / `MAGPIE_BL=0` turn them off).
- **Levels:** `mg_p` of 0.82 or more is *sharp*, 0.45 or more *likely*, else *unsure*; the *soft* level is gone. *noedge*, *overnoise* and *nodata* are withheld levels. The *wrong part sharp* check is off unless `MAGPIE_WRONGPART=1`.
- **Target:** a frame is scored on its single AF box or on the user's selection (T or AutoSubject); a frame with several AF points, manual focus or no AF data and no selection is unrated. The Noise Gate, the Noise Anchor, the AF+Subject mode and the Camera and Hybrid subject sources are removed; the sections about them below are history.
- **Ground truth:** since 2026-10-17 the ground truth for fits and evaluation is the owner's pair ratings (sets and read rules in `notes/2026-10-17-nn-training-data-handoff.md`). The 854-frame graded set is retired: nothing is fitted or reported on it any more. The 854 numbers below are history ("fitted on the retired 854 set"); the shipped main weights were fitted on it before the retirement, and the two burst-term weights were fitted on pair picks.

## Contents

- [Current model](#current-model-as-of-merged12)
- [Why an absolute model](#why-an-absolute-model)
- [Where the pixels come from](#where-the-pixels-come-from)
- [Features](#features)
- [p_sharp and levels](#p_sharp-and-levels)
- [Wrong part sharp: the outline-blur rule](#wrong-part-sharp-the-outline-blur-rule)
- [Noise handling](#noise-handling)
- [Fitting and refitting](#fitting-and-refitting)
- [Versions and rollout](#versions-and-rollout)
- [Subject detection (AF-box lag / wrong part sharp)](#subject-detection-af-box-lag--wrong-part-sharp)
- [Bird model (fa4)](#bird-model-fa4)
- [cpp box backend](#cpp-box-backend)
- [Merged model (RAW)](#merged-model-raw)
- [Subject mode and subject sources](#subject-mode-and-subject-sources)
- [AF+Subject mode](#afsubject-mode)
- [Known limitations](#known-limitations)

## Why an absolute model

The first field tool scored each frame relative to its burst: `es_rel` is the edge steepness in the box divided by the 75th percentile of the burst (`field/burst.py`). That fails in two ways:

- A burst in which nothing is sharp still has frames at "100 %".
- The plain box edge steepness `es` loses power above ISO 3200, because grain adds steep edges of its own.

`focus_abs` uses two features that stay informative at high ISO and needs no burst reference. `es_rel` and its verdict are still computed and shown in the AF panel as "Old" rows, for comparison.

## Where the pixels come from

`field/frame.py` (`analyse`) takes the AF box from the maker notes, scaled to the embedded full-size JPEG (`meta.af_boxes`). It then decodes only the needed part of that JPEG as grey (luma) with libjpeg-turbo (`tjdec.decode_gray` with a crop region). The region comes from `field/sharp.py` (`region`):

- the box, cut to its central 1200 px (`MAX_BOX`) in each direction if it is larger;
- plus a margin of half the box's larger side, at most 400 px (`RING = 0.5`, `RING_PX = 400`), plus 2 px;
- clipped to the image.

The margin serves the older ring measure. `focus_abs.measure` then works on the box inside that region, pulled in by 2 px from the region edges. If the box is under 16 px in either direction, `frame.analyse` measures nothing. If it is under 32 px, `measure` returns *no data*.

The embedded JPEG is the camera's processed image, so the picture style's sharpening is part of what is measured. The model was fitted on the same kind of image.

## Features

`measure` computes six values per frame and stores them in the frame row:

| Column | Function | Meaning |
|---|---|---|
| `fa_tile75` | `tile75` | Coherent-edge steepness, 75th percentile over tiles. |
| `fa_tiles` | `tile75` | Number of tiles with enough edges. |
| `fa_sn` | `noise_sigma` | Noise sigma in grey levels. |
| `fa_hf` | `hf_snr` | Fine detail over grain (natural log). |
| `fa_ob` | `outline_blur` | Blur sigma of the major edges, px. |
| `fa_obn` | `outline_blur` | Edge points behind `fa_ob`. |

### tile75: coherent-edge steepness

Algorithm map name: Absolute Focus (with `hf_snr` and the noise term) ([ALGORITHMS.md](ALGORITHMS.md)).

`tile75(y, box)`:

1. Compute the gradient magnitude and the structure tensor (smoothed with a Gaussian of sigma 1.5).
2. Keep pixels whose gradient direction agrees with their neighbourhood: coherence at least 0.7 (`COH`). Sensor noise has no coherent direction, so this removes grain.
3. Keep pixels whose local grey-level range (max minus min over about 21 × 21 px, `sharp.local_range`) is at least 40 (`FLOOR`).
4. Split the box into 160 px tiles (`TILE`). A tile needs at least 400 candidate pixels. Within it, take the strongest 10 % of gradients. The tile needs at least 40 such edge pixels (`MIN_EDGE_PX`).
5. The tile value is the median of gradient divided by local range at those pixels. A sharp step edge gives a high ratio; a blurred one gives a low ratio.
6. `fa_tile75` is the 75th percentile of the tile values. `fa_tiles` is the number of tiles that qualified.

The 75th percentile answers "is some part of the bird crisp" without letting one lucky twig decide. It is also why a crisp grass blade can make a soft bird look sharp (see the wrong-part rule below).

### hf_snr: detail over grain

`hf_snr(yb, sn)` works on the box only:

1. Split the box into 128 px tiles and apply a Hann window to each.
2. Take the mean spectral power in the level 0.16 to 0.30 cycles per pixel (`HF_BAND`), averaged over the tiles.
3. Divide by the power that white noise of sigma `sn` would give through the same window.
4. `fa_hf` is the natural log of that ratio.

It measures fine detail that stands above the grain. The box must be at least 128 px in both directions and the noise must be measurable, otherwise `fa_hf` is NaN and the frame gets *no data*.

### Noise term

Grain lowers `hf_snr` even on sharp frames. Without a correction, sharp frames at high ISO sank into the middle levels. The model therefore adds a noise term. Up to `MODEL_V` `fa4d` it was `log2(ISO / 1600)`; since `fa4e` it is `log2(fa_sn / 2.6589)`, the box's own measured JPEG noise sigma (the same `fa_sn` the Noise Gate and the Fusion Score read), because the ISO is a setting and not the noise another body or JPEG setting has at that ISO. The coefficients are the ISO fit mapped through the 839 study frames (`log2(ISO / 1600)` ≈ 0.2277 + 2.3062 `log2(fa_sn / 2.6589)`), not refitted: `B_N` 0.6538, `B0` −6.1422. On the 839 study frames with human grades the in-sample AUC is 0.8425 with the ISO form and 0.8439 with the `fa_sn` form; 36 frames cross p = 0.5 (median |dp| 0.013, 95th percentile 0.091). The docstring of `focus_abs.py` notes that this term only recalibrates: the ranking within one noise level is unchanged. A row without `fa_sn` has no p_sharp (NaN), which for a cpp row with subject features leaves p_bird to its no-box-p submodel.

## p_sharp and levels

```
p_sharp = 1 / (1 + exp(-(B0 + B_TILE * tile75 + B_HF * hf_snr + B_N * log2(fa_sn / 2.6589))))
```

Coefficients (`field/focus_abs.py`, raw feature scale):

| Constant | Value |
|---|---|
| `B0` | -6.1422 |
| `B_TILE` | 19.9578 |
| `B_HF` | 0.6478 |
| `B_N` | 0.6538 |

`p_sharp` is NaN if `tile75`, `hf_snr` or `fa_sn` is not finite (or `fa_sn` is not positive). Before `fa4e`: `B0` -6.2068, `B_ISO` 0.2835 on `log2(ISO / 1600)`.

Levels (`LEVELS`, `level`, `classify`):

| Level | Rule | Share you rated sharp (out of fold) |
|---|---|---|
| `sharp` | `p ≥ 0.80` | 89 % (85 to 96 % in every ISO band) |
| `likely` | `0.50 ≤ p < 0.80` | 68 % |
| `unsure` | `p < 0.50` | 40 % for 0.20 to 0.50, 4 % below 0.20 (measured before the soft level was dropped) |
| `noedge` | `fa_tiles == 0` and `fa_hf` finite | |
| `wrongpart` | a `sharp` or `likely` frame with `fa_obn ≥ 50` and `fa_ob ≥ 3.0`; only with `MAGPIE_WRONGPART=1` (off by default) | |
| `nodata` | `p` is NaN for any other reason | |

The purity figures come from 250 frames of the two anchor rounds; see [Fitting and refitting](#fitting-and-refitting). `classify` checks `noedge` first, then the level, then the wrong-part rule.

`field/burst.py` (`analyse`) then sets the frame's `level`. It is `lost` for frames without a single subject box, the `focus_abs` level otherwise, and `nodata` where the level is missing (for example, rows from an older cache without the features).

Reported discrimination (docstring of `focus_abs.py`), as out-of-fold AUC for sharp against slightly soft, soft or motion:

| Data | This model | Plain `es` |
|---|---|---|
| Both rounds, all ISO | 0.81 | 0.74 |
| Both rounds, above ISO 3200 | 0.82 | 0.72 |
| Round 2 alone, above ISO 3200 | 0.91 | 0.80 |

## Wrong part sharp: the outline-blur rule

Algorithm map name: Outline Blur ([ALGORITHMS.md](ALGORITHMS.md)).

`tile75` is decided by the crispest edges in the box. A sharp grass blade or leaf in front of or behind a soft bird can therefore push a frame into *sharp* or *likely*. R52_6469 is the reference case: one crisp blade across a very soft robin head.

![R52_6469 at 100 %: a crisp grass blade across a soft head](img/r52_6469-100pct.png)

`outline_blur(y, box, sn)` estimates the blur of the box's major step edges, such as the bird's outline and markings:

1. Smooth the region with Gaussians of sigma 2 (fine, `OB_SF`) and 4 (coarse, `OB_SC`) and take the gradient magnitude of each.
2. Take coarse-gradient maxima along the gradient direction (non-maximum suppression) inside the box, where the coarse structure-tensor coherence is at least 0.5. At least 50 points are needed (`OB_MIN_N`).
3. For each point, take the fine-gradient peak within ±3 px along the edge normal, and remove the expected white-noise contribution in quadrature.
4. For a step edge blurred by sigma `sb`, the peak gradient at scale `s` is `A / sqrt(2π(sb² + s²))`. The fine/coarse peak ratio `r` therefore gives `sb² = (SC² − r²·SF²) / (r² − 1)`, and the edge amplitude `A`.
5. Keep points with amplitude at least `max(50, 8·sn)` grey levels (`OB_AMIN = 50`), so correlated high-ISO noise cannot fake a sharp edge. Drop points with a ratio above 2.1 (`OB_RSTEP`): thin lines and fine texture give ratios that no step edge can give.
6. At least 20 points must remain. `fa_ob` is their median `sb`, weighted by the coarse gradient. `fa_obn` is the number of points kept.

**Off by default since 2026-10-10** (user decision: "remove or hide the 'wrong part sharp' check for now"). Without `MAGPIE_WRONGPART=1` this rule, the subject veto below and the AF+Subject case `offsub` produce no *wrongpart* level: a box keeps the level of its p (the subject veto gives `level(p_bird)`), `focus_abs.MODEL_V` is `fa4h` (`fa4g` with the switch on), and the rest of this section describes the rule as it works with the switch on (`fa4e`). The user's *Wrong part in focus* rating tag is a label and stays.

`classify` turns a *sharp* or *likely* frame into *wrongpart* when `fa_obn ≥ 50` and `fa_ob ≥ 3.0` px (`OB_SOFT`). The rule never lowers `p_sharp`. It changes only the level. In the best-of-burst ranking, a *wrongpart* frame ranks below every other frame (`Store.score`).

Validation (docstring of `focus_abs.py`): of the 189 rated frames with `p ≥ 0.5`, the rule fired on 5, all rated not sharp (4 soft, 1 motion). It also catches R52_6469 (`fa_ob` 3.97 px from 60 points), while the sharp frames R52_6473 to 6479 read about 1.4 px.

## Noise handling

`noise_sigma(y)` estimates the sensor noise from the whole decoded region:

1. Subtract a Gaussian blur of sigma 1 (a high-pass residual).
2. Split the image into 16 px blocks and measure each block's local range and residual standard deviation.
3. Take the median residual standard deviation over the flattest quarter of blocks (lowest local range).
4. Divide by 0.62, because the sigma-1 residual keeps about 62 % of white-noise sigma.

It returns NaN if the region is smaller than 32 px in either direction. The estimate is used in three places:

- `hf_snr` compares detail power to the noise power expected at that sigma;
- `outline_blur` removes the noise bias from the fine gradient and raises the amplitude floor to `8·sn`;
- `tile75` does not use it directly, but its coherence and range thresholds remove most grain.

## Fitting and refitting

### Ground truth

The model was fitted on the user's own blind ratings of park1 frames, in two anchor rounds (`$MAGPIE_RAWS/park1-work/anchor/`):

- Round 1 asked about the head.
- Round 2 asked "is the bird inside the AF box in focus, any part counts".

`analysis-scripts/park1-work/anchor/fit_focus_abs.py` recomputes the features with `focus_abs.measure`, so the fit matches the code that runs in the viewer. It fits the three-feature logistic on 250 rated frames, with sharp against slightly soft, soft or motion ("no bird" and "can't tell" are left out). It writes `focus_abs_rated.csv` with the features and the out-of-fold `p`.

The user's ratings are the only human ground truth; since 2026-10-17 the owner's pair ratings are the ground truth for fits and evaluation, and the 854-frame graded set is retired (see [Current model](#current-model-as-of-merged12)). The research documents also report ratings from blind raters (stages R, S, Q and T in `notes/FIELD-SHARPNESS-GT.md` and related files). Those raters are Claude agents: their ratings are agent ratings, not human ones, and they were not used to fit this model.

The level thresholds and the outline-blur constants were chosen by hand from the out-of-fold results. The fit estimates only the four coefficients.

### Viewer ratings

Keys 1 to 7 in the viewer append rows to `field/_viewer/ratings_user.csv` (see [USER-GUIDE.md](USER-GUIDE.md#rating-frames)). Each row records `model` (the `MODEL_V` at rating time), `shown` (whether the scores were visible) and a snapshot of the features, so the file can be analysed without the raws.

The file holds two rating scales. Rows without a `scale` value are v1 (sharp, slightly soft, soft, motion, no bird, wrong part sharp). Rows with `scale = v2` hold one optional grade of the blur size at 100 % (Sharp ≤ 1.5 px, Slight 1.5–3 px, Soft 3–6 px, Very soft > 6 px) plus any set of situation tags (Motion, Wrong part in focus, No subject), in the columns `grade` and `tags`, an optional in-focus point (`focus_x`, `focus_y`), and the grade limits and focus-miss numbers the blur-scale panel showed. v2 rows written before combined ratings have only the single `rating` label, a grade or one tag. With a tag the grade describes something else than the subject in the AF box: the size of the motion blur (Motion), the part that is in focus (Wrong part in focus), or whatever is in focus (No subject); see [USER-GUIDE.md](USER-GUIDE.md#rating-frames).

`refit.py` reads all of them (`focus_class`). The focus question, "is the intended subject in the AF box sharp?", takes the rating's class: a tag decides it (*nosubject*, then *wrongpart*, then *motion*), else the grade. So the only pass is grade *sharp* with no tag (`blurscale.focus_pass`), in either scale; *Sharp + Wrong part in focus* is a *wrongpart* fail, and *Slight + Motion* a *motion* fail. v1 *nobird* counts as *nosubject*, and *nosubject* is left out of the focus question as before. The crosstabs label v1 grades `soft(v1)` and so on, so v1 soft and v2 soft stay apart.

### refit.py

```sh
python3 analysis-scripts/focus_abs/refit.py [--ratings field/_viewer/ratings_user.csv] [--samples samples.csv]
```

It reads the anchor file and the viewer ratings. The last row per path wins, and an empty rating counts as cleared.

- **Part 1** tests the current coefficients on the viewer ratings, which the model has not seen. It prints:
  - the crosstab of level against your rating (its focus class), and for v2 rows the crosstab of grade against tags;
  - the AUC overall, for blind (`shown = 0`) and shown ratings, and by ISO;
  - the *wrongpart* level against your ratings, and the frames you rated *wrong part*;
  - the worst disagreements;
  - the [sharp-detail samples](#sharp-detail-samples) summary.
- **Part 2** refits the same three-feature logistic on the anchor ratings plus the viewer ratings. A viewer rating replaces an anchor rating of the same file. Negatives are the classes *slight*, *soft*, *verysoft*, *motion* and *wrongpart*; *nosubject* (v1 *no bird*) is left out. The fit is a ridge-penalised logistic regression by Newton steps (penalty `1e-2`). The script prints:
  - out-of-fold AUC from 10-fold cross-validation repeated 20 times;
  - the share rated sharp per out-of-fold level;
  - a line `B0, B_TILE, B_HF, B_ISO = ...`.

- **Part 3** checks the bird model (fa4) and prints the refitted `P_COEF` table; see [Bird model (fa4)](#bird-model-fa4). It needs the subject features of the rated frames: from `--subject` (default `park1_subject_f7.csv` in `$MAGPIE_RAWS/park1-work/focus_abs/` when it exists, else `park1_subject.csv`), else from the subject snapshot the viewer stored with the rating (used only when it has a detector result and the fa4 edge fit `fa_s_bf25`, or too few outline points for the fit to apply), else computed from the raws when the script runs under a Python with the detector. A `P_COEF` submodel with fewer than 8 frames (`MIN_FIT`) or only one class is not fitted; its line prints as a comment, `# key: too few frames to fit, keep the current entry`. With no usable frame at all, part 3 prints why and stops.

  Until 2026-09-26, part 3 crashed with `numpy.linalg.LinAlgError: Singular matrix` under the system Python. The default subject CSV was `park1_subject.csv`, which predates fa4 and has no `fa_s_bf25`, so every frame was dropped. Without the detector, no rated frame had subject features either, and the Newton step of the ridge logistic then ran on zero rows: the intercept has no penalty, so its diagonal of the Hessian was 0. The f7 default, the rating snapshots and the `MIN_FIT` guard fix it; with the f7 CSV the output is unchanged.

`refit.py` does not edit `focus_abs.py`. Its docstring warns that viewer ratings are not a random sample: frames picked because the level looked wrong improve the fit where it fails, but skew the level purity figures.

### Sharp-detail samples

A grade on a frame tagged *Wrong part in focus* or *No subject* still says how sharp something in the frame is. The part of the sharpness library that estimates sharpness from noise and fine detail can learn from that, whatever the crisp area shows. `refit.py` therefore collects every current rating with a grade, whatever its tags, as a table of sharp-detail samples (`detail_samples`). It prints a crosstab of scale and grade against region, and the tag counts, after part 1. `--samples FILE` writes the table as CSV. Scale v1 rows with a grade (sharp, slightly soft, soft) are included with `scale = v1`; they have no tags and no point.

| Column | Content |
|---|---|
| `path`, `dir`, `file` | The frame (full path, folder name, file name). |
| `scale` | `v1` or `v2`. |
| `grade` | `sharp`, `slight`, `soft` or `verysoft` (v1 has no `verysoft`). |
| `tags` | The situation tags, `;`-joined in the order `motion;wrongpart;nosubject`; empty for none. |
| `region` | Where the graded detail is: `point` when the user marked the in-focus point; `afbox` when there is no *wrongpart* or *nosubject* tag (the subject in the AF box; with *motion* the grade is the size of the motion blur there); `unmarked` for *wrongpart* or *nosubject* without a point (the graded part is somewhere in the frame). |
| `focus_x`, `focus_y` | The in-focus point in full-resolution image pixels, the same pixels as `af_boxes`; empty when not marked. |
| `af_boxes` | The AF box, `x0,y0,x1,y1`. |
| `box_kind` | `head`, `body` or `lost`. |
| `iso`, `shown`, `level`, `fa_p` | ISO, whether the scores were visible while rating, the level and `p_sharp` at rating time. |
| `bs_limits`, `bs_sharp_eff`, `bs_airy_px`, `bs_pitch_um`, `bs_fl`, `bs_fnum` | The blur-scale numbers recorded with the rating: grade limits in px, the effective Sharp limit, the Airy disc diameter, the pixel pitch, focal length and f-number (empty for v1 rows). |
| `t` | Time of the rating. |

## Versions and rollout

Two version strings control what is recomputed:

| Constant | File | Bump when | Effect |
|---|---|---|---|
| `MODEL_V` | `field/focus_abs.py` | The coefficients or levels change, including the level thresholds and the wrong-part constants. | Stored with each new viewer rating, so ratings can be split by the model that was shown. Nothing is recomputed. |
| `CACHE_V` | `af_field.py` | A feature changes, or a new column must be computed from pixels. | Every cache key changes, so every frame is analysed again. |

Rows are rescored on load. `Store.score` calls `rescore`, which recomputes `fa_p` and the level from the stored `fa_tile75`, `fa_tiles`, `fa_hf`, `fa_ob`, `fa_obn` and `iso`, plus the subject features `fa_s_bb`, `fa_s_bbn`, `fa_s_cov`, `fa_s_ob25`, `fa_s_bf25` and `fa_s_conf` where a row still has them, with the current constants, each time a folder's analysis is built. A change of coefficients, thresholds or `OB_SOFT`/`OB_MIN_N` therefore needs only a server restart, not a re-analysis. A change inside `tile75`, `hf_snr`, `noise_sigma` or `outline_blur` needs a `CACHE_V` bump.

To roll out a refit:

1. Run `refit.py` and check Part 2.
2. Paste the printed coefficient line into `field/focus_abs.py`.
3. Bump `MODEL_V` (for example `fa2` to `fa3`).
4. Update the purity comment next to `LEVELS` and the docstring figures if they changed.
5. Restart the viewer. Every folder is rescored on its first load.

See [DEVELOPMENT.md](DEVELOPMENT.md#cache_v-and-model_v) for the full rules.

Since `CACHE_V` `f11` the analysis pass stores no subject columns: the detector does not run on the folder, so new rows have no `fa_s_*` features and the subject stages below do not change their levels. The selected subject (T) is measured apart from the rows and kept in `tracked.json`, with `track.VERSION` (`t6`), `subject.MODEL_V` and `cppmodel.MODEL_V` in its key; see [Subject mode and subject sources](#subject-mode-and-subject-sources).

## Subject detection (AF-box lag / wrong part sharp)

Algorithm map names: Subject Detector, Subject Veto ([ALGORITHMS.md](ALGORITHMS.md)).

**Status.** This section describes the detector stage of the analysis pass (`MODEL_V` `fa3` and `fa4`, from `CACHE_V` `f6` until `f11`). The pass no longer runs the detector, so the search region, the stored `fa_s_*` features and the rule below are history. The detector now runs only when you select a subject with T: on the whole frame for the numbered candidates (`GET /api/trackcands`), then on a crop around the tracked box of every frame of the burst (`subject.segment_box`, the box grown on every side by `SEG_GROW` 0.25 of its longer side, the detection that overlaps the box by at least `SEG_IOU` 0.30, preferring the class of the selected subject; `s3`). Its mask feeds the Subject mode, not the AF-box band.

The AF box often lags a moving bird. The screen tests measured 20–55 ms in clean flight and 60–150 ms after twigs or late in a flight. When it lags, the box interior holds perch, grass or background, and the box-only model rates that instead of the bird. `field/subject.py` looks for the bird itself near the box, and `focus_abs.measure_subject` rates it. This is `MODEL_V` `fa3` with `CACHE_V` `f6`.

**Detector.** YOLO11m-seg, an instance-segmentation model, run through onnxruntime on COCO class 14 (bird). Everything about it is optional; see [INSTALL.md §6](../INSTALL.md#6-optional-subject-detector-onnxruntime).

**Search region.**
- The AF box is grown by 1.5 × its size on every side (`SEARCH_GROW`).
- The region is shifted along the box motion (current minus previous box centre) by up to one box size (`SHIFT_MAX`), because a lagging box trails the bird.
- A frozen or held box, or a frame without a usable previous box, gets a wider (2.5 ×, `FROZEN_GROW`), unbiased region.
- The region is decoded in colour at a DCT scale and resized to 640 px on its long side (`DET_LONG`).
- Detections below confidence 0.20 are dropped. Of the birds found, the one picked is confident, closest to the box centre shifted along its motion, and preferably overlapping the box (`pick`).
- The picked bird is detected a second time on a tight crop (grown by 15 % per side). This pass returns its instance mask.

**Features** (stored per frame, all `fa_s_*` unless noted):

| Feature | Meaning |
|---|---|
| `subj_box` | the bird's box in full-resolution pixels (drawn dashed in the viewer) |
| `fa_s_conf` | detector confidence; 0 = detector ran, no bird; empty = detector did not run |
| `fa_s_iou`, `fa_s_off` | overlap of bird box and AF box; centre offset in AF-box sizes |
| `fa_s_cov` | share of the AF box that lies on the bird mask |
| `fa_s_mask` | 1 when a mask was used, 0 when the whole bird box counted |
| `fa_s_tile75`, `fa_s_tiles`, `fa_s_hf` | the box-model features measured inside the eroded bird mask |
| `fa_s_ob`, `fa_s_obn`, `fa_s_ob25`, `fa_s_obz` | outline blur of step edges inside the bird (median, count, q25, best cell) |
| `fa_s_bb`, `fa_s_bbn` | **boundary blur**: blur of the bird's outline against the background, in px, and its point count |
| `fa_s_bf25`, `fa_s_bfn` | **boundary edge fit** (fa4, `CACHE_V` `f7`): 25th percentile of the erf-fit blur across the mask contour, in px, and the points that passed the fit gates |
| `fa_z_tile75`, `fa_z_tiles`, `fa_z_hf` | best zone: the steepest 2 × 2 tile cluster on the bird |

**Rule of fa3** (superseded by the [bird model (fa4)](#bird-model-fa4); `classify` used it only when `fa_s_bbn` ≥ 50 boundary points):
- A *sharp* or *likely* box level becomes **wrongpart** when the bird's boundary blur `fa_s_bb` ≥ 1.7 px (`S_SOFT`): the box is crisp, the bird beside it is soft. The exception is a box that lies at least 90 % on the bird (`fa_s_cov` ≥ 0.9, `S_COV`), because then the crisp box content *is* the bird.
- Any other level except *nodata* is promoted to **likely** when `fa_s_bb` ≤ 1.5 px (`S_SHARP`): the same bird is crisp a short distance from the box, so the frame passes.
- Without the detector, without a bird or without enough boundary points, the level is the box-only level.

`fa_s_bb` was chosen over the interior blur, its q25, the best outline cell, a masked tile/hf logistic and the best zone, on leave-one-burst-out accuracy.

**Validation of fa3** on the user's 218 viewer ratings (`analysis-scripts/focus_abs/refit.py` part 3 at the time; fa4 below):

| | box only (fa2) | with subject (fa3) |
|---|---|---|
| accuracy (sharp vs not) | 0.682 | 0.760 (leave-one-burst-out 0.724) |
| AUC | 0.743 | 0.782 |
| wrong-part frames caught (of 23) | 5 | 15 |
| user-sharp frames flagged not sharp (of 73) | 15 | 16 |

- Of the 4 missed-sharp frames, only R52_6490 is fixed. R52_6682 is now *likely*.
- The promotion also passes 5 frames the user rated motion blur and 5 rated slightly soft.
- **Burst R52_7040–7053 remains hard** (4 of 11 agree). The soft ISO 4000 wagtail in 7042, 7043, 7045 and 7047 is not detected at all. In 7046 the mask lands on grass. In 7049–7053 the mask is good but the boundary reads sharp.
- The crows in R52_6572–6579 are not detected.

**Speed.** The detector adds about 0.46–0.6 s per frame on CPU at `-j 8` with `MAGPIE_ORT_THREADS=2`, about 55–60 min for the 6879 park1 frames. That is too slow; the detector is being profiled and optimised.

**Backfill.** Folders analysed before `f6` have no subject features (for `f7` see [Bird model (fa4)](#bird-model-fa4)). `analysis-scripts/park1-work/focus_abs/subject_park1.py` backfills them with the detector venv (resumable, writes `park1_subject.csv`), and `migrate_cache_f6.py` merges the result into the viewer cache after backing it up. Run both before starting the viewer on code with `CACHE_V` `f6`, or the viewer analyses every frame again.

## Bird model (fa4)

Algorithm map names: Absolute Focus (the `fa4` stage), Subject Veto ([ALGORITHMS.md](ALGORITHMS.md)).

**Status.** `classify` still applies this stage to a row that carries the subject features (`fa_s_bbn`), such as a seed cache from before `f11`. New rows have none, so their level is the box-only level. The figures below are kept as the record of the model.

`MODEL_V` `fa4` with `CACHE_V` `f7` replaces the fa3 threshold rule with one small logistic model on the bird's own pixels. Without the detector nothing changes: the level is the box-only level, bit for bit.

**New feature: boundary edge fit** (`focus_abs.boundary_fit`, stored as `fa_s_bf25`, `fa_s_bfn`).
- Points are taken every 2 px along the contour of the bird mask (at most 3000).
- The normal at each point comes from the smoothed mask, not from the image. Grass and texture beside the bird therefore cannot steer it.
- The grey profile along the normal (±10 px, bilinear) is fitted by least squares against a bank of erf step templates: blur sigma 0.5–6.5 px, centre offset ±4 px in 0.5 px steps.
- A point counts when its step is at least max(25, 5 × noise sigma) grey levels and the erf explains at least 90 % of the profile variance. Profiles against textured or low-contrast background, or with grass across the edge, fail that gate.
- The feature is the amplitude-weighted 25th percentile of sigma over the passing points (at least 20 points): the sharpest quarter of the outline, following the rule "some part of the bird is in focus".
- Cost: 12 ms CPU per frame on average (max 32 ms), measured on 40 park1 subject crops of about 1 Mpx. The detector's cost is unchanged.

**Model** (`focus_abs.p_bird`, used when `fa_s_bbn` ≥ 50):

    p_bird = logistic(b0 + b_box * logit(box p_sharp) + b_ob * fa_s_ob25 + b_edge * fa_s_bf25)

- The box logit is clipped to ±6.
- **Missing inputs.** A frame without a box p (no box tiles, for example a bird against clear sky) or without interior blur (`fa_s_ob25` NaN: a dark or backlit bird with no interior detail) uses a submodel fitted without that input, not a filled-in value. The coefficient sets live in `focus_abs.P_COEF`, keyed by (edge measure, has box p, has interior blur). Each submodel is fitted on the rated frames that have all of its inputs.
  - A median fill, used in the first fa4 draft, pulled sky silhouettes below 0.5. On the 387 sampled field0925 frames, 163 of the 363 with a bird have no interior blur, compared with none of the rated park1 frames.
  - On the rated frames the submodels change one LOBO call: R52_6605 moves from p 0.49 to 0.55.
- `fa_s_ob25` is the 25th percentile of the interior step-edge blur (fa3 already stored it). It separates motion blur and slight defocus.
- `fa_s_bf25` separates a soft bird from a sharp one when the box is crisp. Against the frames rated *wrong part*, its AUC is 0.911; for `fa_s_bb` it is 0.869.
- A frame without an edge fit (`fa_s_bf25` NaN, for example a cache migrated without the backfill) uses the fallback sets with `fa_s_bb` in place of `fa_s_bf25` (`P_COEF` keys starting with `'bb'`).
- The coefficients are a ridge logistic (penalty 1 on standardised features) on the 199 rated frames that have a bird boundary. `refit.py` part 3 prints `P_COEF`, ready to paste.

**Levels.**
- With a bird boundary, `p_bird` alone decides: ≥ 0.8 *sharp*, ≥ 0.5 *likely*.
- Below 0.5, a *sharp*/*likely* box becomes *wrongpart*: the box reads crisp, but the bird does not. Any other box takes `level(p_bird)`, which is *unsure* (*soft* before 2026-10-15).
- The viewer shows `p_bird` as p in that case.
- **No-bird cap.** When the detector ran and found no bird near the box (`fa_s_conf` = 0), a *sharp*/*likely* box is capped at *unsure*. On the first 217 ratings every such pass was a hidden or missed bird: all 73 frames rated sharp had a detection, and 16 frames rated wrong part had none. The 31-frame check (below) weakened this: of 6 capped frames, 3 the user rated "no bird" and 3 sharp (R52_0732 in park1, R52_4757 and 6742 in field0925), so *unsure* is the honest level there, not a fail.
- A bird with fewer than 50 boundary points keeps the box level.
- **Box off the bird (fa4c).** When the AF box has no measurement of its own (*no edge* or *no data*: no crisp edge, so no box p) and the bird mask covers none of it (`fa_s_cov` = 0, `focus_abs.BOX_OFF_COV`), the subject stage is skipped and the box keeps *no edge* / *no data*. Before fa4c, `p_bird`'s no-box-p submodel gave such a box the level of a bird elsewhere in the frame, so a frozen AF box on empty sky next to a sharp bird read *sharp* (field0925 R52_4283 and R52_4284). The Subject mode and the AF+Subject mode (case `nobox`) still rate that bird. A missing `fa_s_cov` (no mask) keeps the old behaviour. The rule applied to the removed Camera and Hybrid sources with their own cover share too. On field0925 (3,714 frames) the rule moves 271 frames to *no edge* in the YOLO AF-box mode (23 were *sharp*, 202 *likely*, 25 *unsure*, 21 *soft*); on the 1,411 rated park1 frames it changes one Hybrid level (a frame the user rated "no bird"). See `notes/AFBOX-FALSESHARP.md`.

**Validation** on the user's 217 viewer ratings (218 minus one "no bird"; `refit.py` part 3). All of them were rated with the levels shown, so some anchoring on the level is possible. Leave-one-burst-out (LOBO) fits every weight and threshold without the held-out burst; there are 22 bursts, taken from the frame cache and keyed by full path.

| model | accuracy | AUC | sharp pass (of 73) | slight pass (of 45) | soft pass (of 19) | motion pass (of 19) | wrongpart pass (of 61) | sharp flagged |
|---|---|---|---|---|---|---|---|---|
| always not sharp | 0.664 | 0.500 | 0 | 0 | 0 | 0 | 0 | 73 |
| box only (fa2) | 0.682 | 0.743 | 58 | 15 | 2 | 3 | 34 | 15 |
| fa3 rule, in-sample | 0.760 | 0.782 | 57 | 11 | 0 | 8 | 17 | 16 |
| fa3 rule, LOBO thresholds | 0.742 | 0.782 | 47 | 10 | 0 | 3 | 17 | 26 |
| fa4, in-sample | 0.857 | 0.870 | 60 | 9 | 0 | 0 | 9 | 13 |
| **fa4, LOBO** | **0.843** | **0.900** | 60 | 11 | 0 | 0 | 10 | 13 |

AUC is over level order, with p breaking ties. The fa3 LOBO figure was 0.724 in the fa3 notes. That run grouped the 42 rating rows without a burst number into one burst; bursts now come from the cache.

The two tests below were run on the median-fill draft (LOBO 0.839). The submodels change one frame, R52_6605, which fa4 now gets right.

- **Paired test against fa3 (in-sample).** fa4 LOBO is right on 26 frames that fa3 gets wrong, and wrong on 9 that fa3 gets right. The burst-bootstrap 95 % interval of the accuracy gain is +0.013 to +0.166.
- **The edge fit's own contribution.** Against the same model with `fa_s_bb`, accuracy is 0.839 vs 0.820 (8 frames better, 4 worse). The interval is −0.014 to +0.054, so this part is not proven.
- **Reference frames.** Of the first 23 wrong-part frames, the box agrees with the user on 5, fa3 on 15 and fa4 LOBO on 19. On burst R52_7040–7053 the counts are 3, 4 and 6 of 11. Of the missed-sharp frames R52_6490, 6559, 6582 and 6605, fa4 LOBO gets 6490 and 6605 right. R52_6605 lands only just over the line (p_bird 0.55).
- **Selection optimism.** The three-feature form was chosen after looking at single-feature AUCs and a LOBO search over 170 feature combinations (the best reached 0.848). Repeating that selection inside each fold (nested) gives only 0.756. The fixed model's 0.843 is therefore optimistic by an unknown amount. Blind ratings (H hides the levels) are the honest test.

**Where fa4 still fails** (34 LOBO disagreements):
- **Rated sharp, not passed (13).** Six are dark flying crows at ISO 8000 (R52_6552, 6553, 6557, 6559, 6560, 6582): black wings give few clean steps. Four are wagtails in grass (7008, 7017, 7038, 7039): grass hides the outline. The others are 6773, 7304 and 7363. An ISO term does not help (LOBO 0.834).
- **Rated slightly soft, passed (11).** Slight defocus of about 1 px sits inside the sharp range of every measure here.
- **Rated wrong part, passed (10).**
  - Two are detector faults: R52_6572 is a bark false positive at confidence 0.24, and 7046 has a mask on grass with too few boundary points.
  - Eight have a good mask whose outline reads sharp (6496, 6550, 6551, 7026, 7049, 7051–7053). Possibly the user's "wrong part" is about the head, while the body outline is crisp; this has not been checked.

**fa4b refit and the 31-frame check (2026-09-25).** The user rated 31 frames picked where fa4 was least certain (p_bird near 0.5, fa3 and fa4 disagreeing, or the no-bird cap), 17 from field0925 and 14 from park1, from a copy folder (`rate_fa4`; `rate_fa4_map.csv` maps the copies back to the originals). The levels were shown while rating (shown = 1), so these are not blind. Result: 18 sharp, 7 slightly soft, 6 no bird.

- On the 25 with a bird, the fa4 coefficients as merged (fitted without these frames) were right on 13 (0.52), box only on 20 (0.80) and fa3 on 17 (0.68). The frames were chosen for fa4's uncertainty, so about 0.5 is expected by construction, but the direction matters: the uncertain frames were mostly sharp (18 of 25), so fa4 is too pessimistic near its threshold. Where fa3 and fa4 disagreed (11 frames), fa3 was right on 6 and fa4 on 5.
- fa4 called 7 of these frames *wrongpart*; 5 of them the user rated sharp (R52_3942, 6907, 7082 in field0925; 0929, 1279 in park1), all with p_bird 0.45–0.50.
- Refit on all 249 viewer ratings (242 with a sharpness rating, 53 bursts, park1 and field0925; subject features computed with the ncnn GPU backend) gives the `P_COEF` now in `focus_abs.py`, `MODEL_V` `fa4b`. The change from fa4 is small (every weight within 0.3).

| model (249 ratings) | accuracy | AUC | sharp pass (of 91) | slight pass (of 52) | soft pass (of 19) | motion pass (of 19) | wrongpart pass (of 61) | sharp flagged |
|---|---|---|---|---|---|---|---|---|
| always not sharp | 0.624 | 0.500 | 0 | 0 | 0 | 0 | 0 | 91 |
| box only (fa2) | 0.694 | 0.757 | 76 | 20 | 2 | 3 | 34 | 15 |
| fa3 rule, LOBO thresholds | 0.752 | 0.784 | 62 | 11 | 0 | 3 | 17 | 29 |
| fa4b, in-sample | 0.831 | 0.872 | 76 | 17 | 0 | 0 | 9 | 15 |
| **fa4b, LOBO** | **0.818** | **0.872** | 75 | 18 | 0 | 0 | 10 | 16 |

LOBO on the 25 hard frames rises to 16 of 25 (0.64) once they are in the fit. The overall LOBO figure fell from 0.843 to 0.818 with the new frames, which is closer to the nested estimate (0.756) than the first figure was. Inputs and output: `focus_acc/ratings_mapped.csv`, `focus_acc/rated_subject.csv`.

**Other shoots.** field0925 (3714 frames, mostly birds against the sky, ISO 250–12800) has no ratings. It shows detector coverage and noise behaviour, but it is **not ground truth**. The file names R52_6464–7595 also exist in park1 as different shots, so every script keys frames by full path. On a sample of 387 frames (at most a few per burst):
- The detector found a bird on 363 (0.94). The rate barely moves with ISO: 0.92 at ≤ 1600, 0.93 at 2000–4000 and 0.95 at 5000–12800.
- Every found bird had ≥ 50 boundary points and an edge fit.
- Ten frames with a passing box but no detection are capped at *unsure*. Three of them are ISO 800 frames with box p 0.96–0.97 (R52_4611, 4753, 4757). These may be detector misses, which the cap turns into false flags.
- Pass rates (not accuracy) on frames with a bird:

  | background | box | fa3 | fa4 |
  |---|---|---|---|
  | sky | 0.66 | 0.71 | 0.66 |
  | textured | 0.76 | 0.83 | 0.79 |

  With the median fill, fa4 passed 0.57 of the sky frames.
- At ISO 5000–12800 the pass rates are box 0.74, fa3 0.58 and fa4 0.52. At that ISO the median noise sigma is 5.3 and the median `fa_s_bf25` is 1.3 px (1.1 px below ISO 5000). Whether that drop is real softness or noise widening the edge fit needs ratings.

**Backfill to `f7`.** `fa_s_bf25` needs the bird mask, and the cache does not keep it.
1. Run `subject_park1.py` with the fa4 code into a new CSV (`--out park1_subject_f7.csv`; it refuses to append to a CSV with other columns).
2. Run `analysis-scripts/park1-work/focus_abs/migrate_cache_f7.py --csv park1_subject_f7.csv`. It moves f5 or f6 rows to f7, takes the subject features from the CSV by full path and recomputes the level. It backs the cache up first.

Without `--csv`, the migration is instant. f6 rows then keep their features with `fa_s_bf25` NaN and use the `fa_s_bb` fallback, and f5 rows stay box-only. On a copy of the park1 cache, every one of the 6670 detector-not-run single-box rows kept its level and p exactly, and `af_viewer.rescore` reproduced every stored single-box level.


## cpp box backend

Algorithm map names: Detail Contrast, Texture Fallback ([ALGORITHMS.md](ALGORITHMS.md)).

The `cpp` box backend (`field/boxbackend.py`, [ARCHITECTURE.md](ARCHITECTURE.md#box-backend)) measures the AF box with the C++ sharpness library `libsharp` (repository `sharplib`, library version 3: texture fallback, 16 tile grids; no grain cap since `lib3g16f`). Its rows keep the library's features under the prefix `lib_` and are rated by `field/cppmodel.py`, not by `focus_abs.p_sharp`.

**No grain cap (`lib3g16f`, `CACHE_V` c6).** Until `lib3g16e` the library limited the high-pass, band-pass and gradient grain energies of the frame (never the G2 gradient) to four times the R5 Mark II's own grain at the frame's ISO, a table of one body. It fed the noise reference, the coherence threshold, the edge noise, `hf_n`, `hp_n`, the texture measure's grain and through them `es_n50`, `tiles_n`, `p_sharp` and the Focus Map. The table described one camera, and a folder-wide ISO axis did not separate the frames it capped (see `notes/grain-cap-drop.md`), so the cap is gone: the grain energies are the frame's own flat-block estimates, and the texture measure's grain is its own estimate with no prior (what the library gave with `iso <= 0`). `fa_sn` never used the cap. On the 854 study frames `fa_p` changed on 67 (53 at ISO 1600, 4 at 2500, 10 at 3200), by more than 0.05 on 16 and by more than 0.1 on 7, up on 36 and down on 31; the paired AUC of `fa_p` for sharp against the rest moved by -0.0020 (burst bootstrap 95 % CI -0.0043 to -0.0002). A box with no flat block reads its fine texture as grain.

**Box only: the library's contrast model.** `cppmodel.classify` is the library's default model (`SHARP_MODEL_CONTRAST`, `model_default` in `src/sharp.cpp`), repeated in float32 in the library's order of operations:

    p = logistic(-0.76648 + 122.11794 * es_c50 - 127.61960 * es_n50 - 0.81939 * ob_q25)

with `-0.96942` in place of the outline term when `ob_q25` was not measured, and no ISO term.

- `es_c50` is the noise-corrected steepness of the edges that are coherent at the fine scale (fine detail), `es_n50` the same for edges coherent at the coarse scale (outlines). Their weights are almost exactly opposite, so p reads how much steeper the fine detail is than the outlines. Both are noise-corrected, which is why no ISO term is needed. `ob_q25` is the 25th percentile of the outline blur σ.
- Levels, as in the library: p ≥ 0.8 *sharp*, ≥ 0.5 *likely*, else *unsure* (the library's own code 1, *soft*, is read as *unsure* since 2026-10-15). *noedge* when no tile qualified for `es_c` (`tiles_c` 0) while the noise-corrected energy `hf_n` is known; but when such a box holds texture above the grain (`tx_ok`), p is the library's texture score `p_tex` and the level follows it (the texture fallback; `SHARP_TEX=0` turns it off in the library and in `cppmodel`). *wrongpart* when a *sharp* or *likely* box has at least 22 outline points with a median outline blur (`ob_med`) of at least 3 px. *nodata* without `es_c50` or `es_n50` (for example a box under 32 px).
- On the 837 frames of the evaluation manifest, the level from `cppmodel.classify` equals the library's own level on every frame, and p is bit-identical on all 836 measured frames with library version 3 (the check allows 2 float32 ulp, because Python's `exp` and the C library's `expf` may round differently); `analysis-scripts/viewer/cpp_equiv.py`.

**With the detector.** `cppmodel.classify_row` applies the subject stage of `focus_abs.classify` on top of the contrast level. Only rows that carry the subject features (from before `CACHE_V` `f11`) reach it; new rows have none, so for them the contrast level (or the merged level) stands:

- When the subject has at least 50 boundary points (`fa_s_bbn`), `focus_abs.p_bird` decides, with the shipped `P_COEF`, fed with the fa2 box p computed from the `fa_*` columns that the cpp row maps from the library's version-1 features (`fa_tile75 = es_q75`, `fa_hf = 1.5 hf_snr + 0.75`, and so on; `cppmodel.legacy_fa`). p_bird ≥ 0.5 gives its level. p_bird < 0.5 turns a passing contrast level into *wrongpart*, and otherwise gives p_bird's level.
- Without a subject near the box (`fa_s_conf` 0), a passing contrast level is capped at *unsure*.
- Otherwise the contrast level stands.

**Why this combination.** Evaluated out of fold on the 249 frames the user rated (91 sharp; 53 bursts), leave one burst out, pass = *sharp* or *likely* against the rating *sharp*, 95 % intervals from 2000 burst-cluster bootstrap draws; the ratings of Claude agent raters were not used. `analysis-scripts/focus_abs/cpp_model.py` computes the table from the manifest (`sharplib` `tools/make_manifest.py`), the library's features and the detector CSV. The all-fail classifier scores 0.635.

| Stage | Model | Accuracy [95 % CI] | AUC | Balanced acc. | Pass rate |
|---|---|---|---|---|---|
| box only | fa2 (python/numpy rows, shipped coefficients) | 0.687 [0.575, 0.772] | 0.766 | 0.716 | 0.550 |
| box only | fa2, refit per fold | 0.695 [0.613, 0.771] | 0.745 | 0.634 | 0.237 |
| box only | fa2 structure on the library's version-1 features (fixed coefficients) | 0.731 [0.635, 0.813] | 0.777 | 0.748 | 0.498 |
| box only | **contrast model, refit per fold** | **0.747 [0.688, 0.801]** | 0.792 | 0.698 | 0.265 |
| box only | contrast model, shipped coefficients (in sample) | 0.763 [0.695, 0.821] | 0.825 | 0.715 | 0.265 |
| detector | fa4b (python/numpy rows, shipped, in sample) | 0.819 [0.755, 0.872] | 0.862 | 0.816 | 0.402 |
| detector | fa4, p_bird refit per fold | 0.811 [0.742, 0.867] | 0.844 | 0.802 | 0.386 |
| detector | fa4, p_bird fed with the contrast p, refit per fold | 0.787 [0.714, 0.846] | 0.859 | 0.774 | 0.378 |
| detector | **fa4 on the library's version-1 features, contrast level as box level, refit per fold** | **0.811 [0.744, 0.863]** | 0.879 | 0.798 | 0.369 |
| detector | the same with the shipped `P_COEF` (in sample) | 0.831 [0.771, 0.877] | 0.900 | 0.823 | 0.382 |

- Box only, the contrast model refit per fold beats the fa2 refit by +0.052 [-0.007, +0.102] (paired, same folds). The shipped coefficients were fitted on the same 249 frames, after about 14 specifications were tried on them (library README), so only the refit-per-fold row is an honest estimate, and its gain over fa2 is not proven.
- The contrast model is conservative: it passes 26.5 % of the rated frames against a sharp share of 36.5 %, and its balanced accuracy (0.698) is below that of the fa2 structure on the library features (0.748). Frames it misses usually land in *unsure*.
- With the detector, feeding p_bird the contrast p costs 0.024 [-0.062, +0.014] against fa4; feeding it the fa2 p of the mapped `fa_*` columns and keeping the contrast level as the box level matches fa4 (+0.000 [-0.024, +0.023]). That is what `classify_row` does. `P_COEF` is reused as shipped, not refitted on the library features.
- Without the 7 *no subject* ratings (as `refit.py` part 3 leaves them out), the out-of-fold accuracies are 0.748 (contrast, box only) and 0.806 (chosen detector combination, and fa4).

**Refitting.** `analysis-scripts/focus_abs/cpp_model.py` also prints the contrast model refit on all rated frames (it reproduces `cppmodel.DEFAULT` to five digits) and p_bird refits on the library features. To change the model, edit `cppmodel.CPP_MODEL` (and bump `cppmodel.MODEL_V`); cached cpp rows are rescored from their stored `lib_*` features on the next start, like a `focus_abs` refit.

### Reading the library view

The viewer's library view (V; [USER-GUIDE.md](USER-GUIDE.md#the-library-view)) shows, for the current frame, the pixels behind the contrast model's features. The server reruns the library's measurement with its debug call (`sharp_measure_debug_u8`) on the same pixels as the stored row, so the view's features equal the stored `lib_*` values (64 of 64 single-box park1 frames, `analysis-scripts/viewer/libview_equiv.py`). How to read it:

- **The headline is the merged model.** The percentage pill (the chance of the Sharp level since `merged12p`) and the *Fusion Score · merged model* section show the merged model ([below](#merged-model-jpeg--raw)); the library's own score follows as *Detail Contrast · library score (secondary)*. The rest of this list reads the library's features.
- **Start with the terms.** *Library score* lists each term. The `es_c50` and `es_n50` terms are large and nearly cancel, so the score depends on the difference: each 0.01 that `es_c50` gains over `es_n50` adds about 1 to `z`. The outline term is small (−0.78 per px of `ob_q25`). The *pass line* is the `es_c50` at which `p` would reach 0.5 with the other terms unchanged, so the distance to it shows how close the frame is to *likely*.
- **Fine against Outline.** Click an `es_c` name and an `es_n` name in *Features* in turn and compare the tile labels. Defocus lowers the steepness of fine detail more than that of major outlines. A sharp frame has fine-detail tiles steeper than its outline tiles; in a soft frame the two are close, or the outlines are steeper.
- **Which tiles count.** A tile counts only with at least 400 gated edge pixels and at least 40 in its top 10 %; dashed tiles with a cross do not count. Flat areas therefore do not lower the score. Each grid's value is the median of its counting tiles, and the 16 grids (every pair of x and y shifts 0, 40, 80, 120 px) are averaged, so a few steep tiles cannot pass a frame: more than half of the counting tiles must be steep. The tooltip of each cell of *Edge steepness* shows how many tiles count in that grid.
- **Where the steepness comes from.** The bright pixels of the *Edges* layer are the top 10 % of each tile, the pixels that the tile value is computed from. When they sit on the subject's fine detail, the score measures the subject. When they sit on an out-of-focus background inside the box, those tiles pull the median down; when they sit on a sharp outline against a plain area, the *Outline* measure goes up too. Both cases explain scores that disagree with the subject's sharpness.
- **Outline points.** The *Points* layer colours each outline point by its blur σ. `ob_q25` and `ob_med` are weighted quantiles over the coloured (passing) points. Many orange to pink points on the major outlines while the fine detail is steep elsewhere is the pattern the wrong-part rule catches (at least 22 passing points with a median of at least 3 px).
- **Noise.** Both steepness features are noise-corrected with the measured noise σ, the median over the flattest quarter of 16 px blocks (*Noise blocks*). The *Noise* section compares it with the grain reference of the noise model. When a box has few flat areas, the blocks can land on fine texture and the measured σ comes out above the reference; check where the blocks are before trusting a low score from a textured, flat-free box.

With scores hidden (h) the view leaves out the decision (terms, `p`, level), but the layers and the other sections still show the measurements.

## Merged model (RAW)

Algorithm map names: Fusion Score, RAW Detail (the RAW features), RAW Edge Width ([ALGORITHMS.md](ALGORITHMS.md)).
### Merged model `merged11`: the RAW Box reads the shrunk grey

`MODEL_V` `merged11` (2026-10-12, with `GATE_V` `g9` and `CACHE_V` `c10`) follows the RAW Box decode change (Box Shrink): the grey the library measures for `fa_p`, `fa_tile75` and `rb_noise_sigma` comes from the full CRX decode with the finest wavelet level shrunk by the frame's noise model, not from the pruned decode. Every RAW Box value moves (noise sigma median 2.69 against 2.21; `fa_p` median 0.28 against 0.10; `fa_tile75` median 0.21 against 0.15), so the main model is refitted by the `merged10` procedure (form, lambda 5, ISO >= 1600 fit rows, 835 usable rows of the 854 human-graded frames). The `LEVELS` cuts (0.67 / 0.34 / 0.10) and `J5` are kept.

- Constants: bias 0.2804, `w_noise` 0.4315, `s0` 2.1004, `lo` -0.2109, `hi` 2.0895; Noise Ceiling `s0 * 2^hi` = 8.939 (16 of the 835 rows lie above it, as above 6.766 before). Weights (main, x Ln): `fa_p` 0.418, 0.157; `fa_tile75` 1.329, -0.672; `lum_r2post` 1.164, 0.084; `lum_z2_log10` 0.140, 0.282; `x_E` 0.065, 0.027. The box inputs carry more weight and `x_E` and `lum_z2_log10` less than in `merged10`.
- Leave one burst out, against the same refit on the pruned RAW Box as the runtime computes it (paired, 1000-burst bootstrap): within-burst binary pair accuracy 0.927 against 0.919 (+0.008 [-0.000, +0.016]); ordinal +0.007 [+0.001, +0.016]; pooled AUC 0.919 against 0.914 (+0.004 [-0.005, +0.014]); top-1 0.906 against 0.938 (one burst). ISO 1600-5000 binary +0.011 [+0.001, +0.021]; ISO >= 6400 binary -0.004 [-0.038, +0.009], pooled -0.006 [-0.023, +0.005].
- Near-miss set (the user's grades, 13 bursts, 200 frames, not in the fit): binary pair accuracy 0.846 against 0.815 (+0.031 [+0.013, +0.050]); pooled AUC 0.857 against 0.844; ISO >= 10000 binary +0.028 [+0.016, +0.042].
- Levels: balanced accuracy over the four grades with the kept cuts 0.544 against 0.568 out of fold (-0.024 [-0.058, +0.011], not significant); a cut refit does not help out of fold (0.516). On park1 and park30sep 12 % of the frames change level (more of them lower than higher), and 134 of 8804 frames (120 of them at ISO >= 5000; 73 graded soft by the old model) become *noedge* or *overnoise*: the shrunk grey's higher noise sigma leaves the library no edge tile in some noisy boxes.
- Details: `notes/2026-10-12-raw-signal-for-algos.md`, section 10.

### Merged model `merged11t`: three levels

`MODEL_V` `merged11t` (2026-10-15, user decision: "soft is enough, the shot is unusable anyway") drops the *soft* level. `merged.LEVELS` is 0.82 / 0.45: *sharp* at 0.82 or more, *likely* at 0.45 or more, else *unsure*. The weights, p and ranking are those of `merged11`; the former 0.10 cut is gone, so every frame that was *soft* is now *unsure*. Levels are computed from the stored `mg_p` on every folder build, so no frame-row cache version changes. The library's integer level code 1 (*soft*) is read as *unsure* in `cppbox.LEVELS`; the library is unchanged. The cut of the box model (`cppmodel`, `focus_abs`) and the Subject Score lose their lowest cut the same way (`focus_abs.MODEL_V` `fa4h`, `fa4g` with the wrong-part rule). Stored weight sets with three cuts still load; the third value is ignored and new saves write two. Cached burst rows with the level *soft* read as *unsure*. The burst verdict *soft* of the old `es_rel` rule, the blur-scale grades *soft* and *very soft*, and the human grade *soft* are unchanged: they are verdicts and grades, not levels. Sections below that describe the older four-level cuts are kept as history.

### Merged model `merged11s`: stricter cuts

`MODEL_V` `merged11s` (2026-10-14, user decision) changes `merged.LEVELS` to 0.82 / 0.45 / 0.10 (before 0.67 / 0.34 / 0.10). The weights stay those of `merged11`, so the p and the ranking are unchanged, and no frame-row cache version changes (levels are computed from the stored `mg_p`). Evidence: `notes/2026-10-14-r1-weights-final.md`, 347 frames of the Pair Rating picks (38 bursts): sharp-level purity (share of its frames with edge-width blur D under 3.0 px) 0.874 [0.786, 0.934] to 0.902 [0.801, 0.959]; reach 0.838 [0.769, 0.921] to 0.654 [0.547, 0.758]; median D at the sharp cut 2.67 px to 2.37 px. The likely cut 0.45 has median D 3.06 px [2.67, 3.55], the user's sharp / slight line; the unsure cut 0.10 has median D 4.12 px. The confidence intervals overlap at 38 bursts. The Model Weights page keeps the former cuts as its Previous preset.

### Merged model `merged11y`: no J5 without RAW Detail, ResFiLM off, no-edge level restored *(proposed)*

`MODEL_V` `merged11y` (2026-10-17) records three decisions after the review of the 2026-10-16 session (`notes/2026-10-17-checkpoint-gemini-1017.md`, B1, B3, M1; `notes/eagle/2026-10-17-gemini-review.md`, items 4 and 5). The weights, the cuts and the p of every frame the three do not touch are unchanged.

- A frame with a RAW Box noise but no RAW Detail reading is scored by the main model with the RAW Detail training medians; `merged.which` no longer falls back to `J5` for it (the user asked that JPEG fallbacks be only for a failed RAW decode or a non-CR3 file). Before, such a frame got `J5`.
- ResFiLM (a neural ranker, since retired and removed, see ALGORITHMS.md Burst Octaves) no longer moves `mg_p`, the levels or the ranks.
- The No-Edge Rule and the Noise Ceiling keep their levels. A frame with no measurable edge tile still gets `mg_p` (the missing `fa_tile75` and `fa_p` at the training medians), but only as an indicative number and as the burst ranking's input; its level is *noedge* or *overnoise*, never *sharp* or *likely*. Reason: with every input at its median the p is 0.64 at Ln 0 to 0.82 at the Noise Ceiling, a mid or passing level, while the user graded such frames soft (round 7: 28 of 35 and 15 of 15). If a level is wanted for them later, refit with a no-edge indicator on human-graded no-edge frames.

### Merged model `merged11x`: multi-point frames on the Subject Fusion zone *(proposed)*

`MODEL_V` `merged11x` (with `GATE_V` `g13`, 2026-10-15, user decision) scores a multi-point AF frame that has an applied subject selection on its Subject Fusion zone as the box. The weights, cuts and every single-box value are unchanged bit for bit. The zone rectangle stands in for the AF box in the RAW Box, RAW Detail and RAW Edge Width readings, and so in the Fusion Score, Green Detail and the Burst Octaves (the Burst Registration crop is centred on it). The model was fitted on AF boxes, not on zones; the shift of `mg_p` between the two boxes on the graded single-box frames is in `notes/2026-10-15-multi-af-score.md`. A multi frame without a zone has no score, and the page says why (`zone_why`).

**Superseded 2026-10-17 (user decision).** The "every single-box value is unchanged bit for bit" rule above gave way to the Target ROI decision: every algorithm works on a box or on a mask, whatever the user provides, not "on AF boxes" or "on subject boxes". A frame with a target (the user's box or mask) is scored on it, and the camera AF box stays beside it as a thin outline. A frame with no target (several AF boxes or scattered AF points, manual focus or no AF data, and no selection) is unrated, and the page asks the user to run subject detection (T); the clustered multi-point AF zone a later session added is removed. `GATE_V` `g15`, `CACHE_V` `c15`.

### Merged model `merged12p`: the percentage is the chance of the Sharp level

`MODEL_V` `merged12p` (2026-10-18, owner decision; levels, logit, $\hat u$ and the ranking are unchanged). The percentage shown with a level used to be $P(D < 3\,\mathrm{px})$, so a frame could read "99 % Very soft": the burst-relative rule put it far below the burst's best while its absolute width was under 3 px. Now the shown p answers the question the level answers (eagle, `notes/eagle/KNOWLEDGE.md` 5ai): $p = \sigma(K \cdot \min(d_1 - du,\ \log_2\sqrt{L_1^2 + a^2} - \hat u))$, the chance that both rules of `level_index` pass *Sharp*. Hence $p > 0.5$ exactly when the uncapped level is Sharp. A capped frame is held at `nextafter(0.5, 0)`. The old p is `p_blur3` (diagnostics, the Details and Model Weights pages); the burst ranking (`mg_rank`) and the reference choice stay on it, because the new p saturates and is cut by the cap. J5 frames keep their own p, and a J5 level is cut on it (0.82 / 0.45), so a J5 p of 0.5 to 0.82 reads *likely*. Version effects: `MODEL_V` moves the stored selections (`tracked_stamp`) and the pair scores (`pairscore.version`); `SCORE_V` `ps7` adds the columns `p_lvl_crop` and `level_crop`; `librows.REACH_V` follows, since the reach numbers bound the logit and did not change.

### Merged model `merged12n`: Exposure Noise as the noise input

`MODEL_V` `merged12n` (2026-10-18, owner approved; with `GATE_V` `g17`, track `VERSION` `t24`, `SCORE_V` `ps5`, `CACHE_V` `c17`; g17 added the own-slope last resort below) feeds the noise input $L_n = \mathrm{clip}(\log_2(sn_{ref}/s_0), lo, hi)$ from `sn_ref` instead of `rb_sn`. `sn_ref` is the frame's Frame Noise line (`a`, and the Dark Strip G1 read variance `b`) at a fixed reference exposure, $K\sqrt{a\,m_{ref} + b_G}/m_{ref}$ with $m_{ref}$ = 0.08262460383978454 x (white - black G1) and $K$ = 30.328909648326253, in `rb_sn`'s 8-bit units (`rawgate.sn_ref_of`, column `rb_sn_ref`). It does not depend on the content of the box, so it is flat inside a burst and rises with ISO; `rb_sn` stays for display. $s_0$, $lo$, $hi$ are those of `merged11` (2.1004, -0.2109, 2.0895: in `sn_ref` units the clip is 1.815 to 8.94); a re-derived set (1.8635, -1.0604, 1.5747) was slightly worse and is not used. Stage B is refitted: $\hat u = 1.4117 + 0.4569 L_n - 0.2773 C - 0.2006\,\mathrm{med}\,z_{fa\_tile75} - 0.3384\,\mathrm{med}\,z_{x\_E}$ (slope $K$ 2.4047); `SN_MAX` (the noise ceiling) is 13.1123, the largest `sn_ref` over the 1223 frames of the owner's pair sets H, C, P, R, V (the ISO 51200 stacks included; the p99.5 is 13.0871, no single outlier sets it). Stage A is unchanged. When the Frame Noise chain has no slope for a frame (a folder with no frame whose own slope passes `own_ok` has no pool and no model slope), `sn_ref` takes the frame's own measured slope if `framenoise.line_ok` passes (a finite and above 0, at least 3 bins, a_se / a at most 0.25); `rb_noise_sigma` did not need `a`, so without this last resort 31 validation frames of three bursts would have fallen from the main model to J5 on the noise input alone.

Measured by `analysis-scripts/pairval/validate.py` on the same pairs (paired difference of the crop pair agreement against `merged12b`, burst bootstrap 95 % CI): all sets and ISO bands -0.6 [-1.6, +0.2]; no set or ISO band has a CI wholly below 0 (P below ISO 1600, 12 pairs, -16.7 [-33.3, +0.0] is the widest). Level shares on the 40 validation bursts (697 frames, burst terms on) sharp / likely / soft / very soft: 15.4 / 37.9 / 30.1 / 16.6 % before, 15.4 / 34.4 / 37.7 / 12.5 % after (fresh state dirs for both runs); no frame is above `SN_MAX` (the largest `sn_ref` of the 697 frames is 5.63, ISO 12800), the 24 capped frames have no measurable edge tile. Below about ISO 1600 `sn_ref` is under the lower clip, so $L_n$ is constant there. Parity: `tools/check_merged12_parity.py` reproduces eagle's prototype to the bit.

### Merged model `merged12`

`MODEL_V` `merged12b` (the burst-median direct terms of spec section 9, v2; `merged12` was the first draft and never shipped) (2026-10-18, owner decision: "New model replaces the old one", no switch back) replaces the five-input logistic of `merged11z`. Spec and fit: `notes/eagle/2026-10-18-merged12-spec.md`; parity tool `tools/check_merged12_parity.py`.

**Stage A**, the burst-centred term: $C = \sum_j w_j(\phi_j - \mathrm{median}_{burst}\,\phi_j)$ over eleven terms: `z_fa_p` (-0.1335), `z_fa_tile75` (+0.8363), `z_x_E` (-0.4461), their $L_n$ interactions (+0.0546, -0.0533, +0.3212), `xrel` = ln(max(`gd_z`, 0) + 0.1) (+2.9018), `bl` = `bl_rel` / 5 (+3.9406), $L_n \cdot$ `bl` (+0.4205), `les` = ln(`es_n50`) (+1.3779) and $L_n \cdot$ `les` (-0.7969). A missing relative reading contributes 0; a single frame has $C = 0$.

**Stage B** (v2): $\hat u = 1.4712 + 0.3353 L_n - 0.2599 C - 0.2674\,\mathrm{med}\,z_{fa\_tile75} - 0.3878\,\mathrm{med}\,z_{x\_E}$, where $\mathrm{med}$ is the median over the burst's frames that have a RAW reading (a frame scored alone takes its own values and has $C = 0$) (log2 sensor px), $\mathrm{logit} = 2.458 (\log_2 3 - \hat u)$, $p = P(D < 3\,\mathrm{px})$. The medians of `z_fa_p` and `les` were left out (collinear with the others on 37 burst-level points; the fit gave them opposite-signed weights). The first draft (v1) used each frame's own direct terms; inside a burst that put a per-frame term beside C and the pair agreement fell to 69.5 % on set H and 70.0 % on set R, where C alone gives 93.2 % and 74.1 %. RAW Detail has no weight; the RAW step still stores it.

**Levels and score (merged13).** Four levels from fixed bands of the absolute score $S = 100 \cdot 2^{-\max(0, e)}$, $e = u_{abs} - u_{lim}$ (Sharp 74, likely 45, soft 28; `BANDS`). $u_{abs}(f) = u_{one}(b) + (\hat u(f) - \hat u(b))$ with b the burst's best frame and $u_{one}$ its $\hat u$ scored alone, with Green Detail and Burst Octaves out; $u_{lim} = \log_2\sqrt{0.9^2 + a^2} + 0.12 L_n$, $a$ = 0.958 µm · N / pitch from EXIF. No edge tile or Exposure Noise (`sn_ref`) above `SN_MAX` 13.11: ranked, capped at *likely*. *Unsure* only for an errored frame. The level sets A and B and `MAGPIE_LEVELS` of merged12 are removed. `J5` stays for a frame with no RAW noise; its level cuts are 0.82 / 0.45 (sharp / likely / soft) and it shows no score.

**Evidence** (owner pair ratings, leave one scene out): pair agreement 85.5 % [80.8, 88.8], +11.4 [+4.5, +16.2] against `merged11z`; absolute Spearman 0.661 [0.546, 0.756] against 0.701; N-grade AUC 0.824 against 0.772; unsure share 24.1 % to 8.3 % on the 697-frame validation set once RAW Detail is out. Pair agreement of the shipped ordering, full fit, 2382 decided pairs (`analysis-scripts/pairval/validate.py`): all 86.3 %, H 93.2, C 92.9, P 97.9, R 74.8, ISO below 1600 88.5, ISO 6400 and above 87.3; stage A (C alone) 86.0, H 93.2, R 74.1. Level shares (sharp / likely / soft / very soft, set B), 697-frame validation set at runtime (AF box, burst registration on, Green Detail and Burst Octaves where the pass ran): 14.5 / 37.7 / 29.1 / 18.7 %; the 321 frames with a registered Green Detail: 22.7 / 35.8 / 24.6 / 16.8 %; the prototype without Green Detail and Burst Octaves gave 21.7 / 49.2 / 25.8 / 3.3 %, and set R's judged crop 25.9 / 42.8 / 19.2 / 12.1 % (the runtime validation shares are not near R's). Caveats: the Subject zone overlay and tracked boxes score a frame alone (C = 0); the weights page is not ported.

### Merged model `merged11z`: Region-Balanced Burst Octaves

`MODEL_V` `merged11z` (with `RGD_V` `rgd7` and `BL_V` `rb1`, 2026-10-17, owner decision: replace the lone Burst Octaves and ResFiLM by the Region-Balanced reading) makes `bl_x` the mean over the 2 x 2 tiles of 72 plane px of the zone of each tile's octave-log sum (`field/bandladder.py`). The term keeps `W_TERM` 5.27, `TERM_SCALE` 5.0, the clip and the gate unchanged: the burst-relative `bl_rel` cancels the offset of the new scale and the term is about 8 % weaker (spread ratio 0.925). Below the gate (weight 0) `mg_p` is unchanged bit for bit. ResFiLM is retired and removed. Evidence, caveats, the 72 px blind spot and the revert gate are in [ALGORITHMS.md](ALGORITHMS.md), Burst Octaves row.

### Merged model `merged11v`: Burst Octaves above a noise gate *(proposed)*

`MODEL_V` `merged11v` (2026-10-15, user decision: wire up the Burst Octaves where needed) adds the Burst Octaves's logit, weight x `bl_term`, to `mg_p` and `mg_rank` of single-box frames in a registered burst, with weight 5.27 x clip((Ln - 0.60) / 0.25, 0, 1), Ln being the frame's Fusion Score noise level (`field/bandladder.py`: `W_TERM`, `GATE_LN0`, `GATE_LNW`, `weight_at`). Below Ln 0.60 the weight is exactly 0 and `mg_p` equals `merged11u` bit for bit. Fit and numbers: `notes/2026-10-15-bl-weight-fit.md` (leave-one-burst-out accuracy 0.810 against 0.756 on set P plus the high-ISO series, human picks; the high-ISO gain is against Green Detail alone). The stored Burst Octaves features are unchanged (`RGD_V`, `BL_V` stay).

### Merged model `merged11u`: the Registered Green Detail term *(proposed)*

`merged11u` adds one term after the weights of `merged11`, which are unchanged (the term was built and measured on the four-level `merged11s` as `merged11r`; `merged11t` and `merged11r` both came from `merged11s`, and `merged11u` joins them: three levels plus the term; the numbers below are those of the `merged11r` measurement, the p being the same before the levels): within a burst whose frames are registered on one reference frame (Burst Registration, [ALGORITHMS.md](ALGORITHMS.md)), each frame's Green Detail is compared with the burst median, and the logit of `mg_p` and `mg_rank` moves by $W \cdot x_{rel}$ with $W = 2.19$ and $x_{rel} = \ln(\max(GD, 0) + 0.1)$ minus its burst median over the registered frames with a reading, clipped to [-2, +1] (`field/regdetail.py`: `W_TERM`, `FLOOR`, `XREL_MIN`, `XREL_MAX`). The weight is a one-term offset logistic fit on the Pair Rating picks (set P, human picks, 2.188 fitted). A frame that is not registered, a burst with fewer than two registered frames and a burst not fully registered keep the Fusion Score alone. No frame-row cache version changes: the term is applied to the stored `mg_p` after scoring, from its own cache (`RGD_V`).

- Protocol: set P, 40 bursts, 1381 human Pair Rating pairs; weight fitted leave one burst out; burst-level bootstrap, 1000 draws, 95 % CI, paired against the Fusion Score alone (`analysis-scripts/nn/ladder.py`, spec `notes/2026-10-15-registered-green-detail-spec.md`).
- Within-burst pair accuracy 0.760 to 0.779, +0.019 [+0.007, +0.033].
- Sharp-level reach 0.658 to 0.724 at purity 0.894 to 0.903.
- 350 of the 376 single-box frames of P register; the registration pass takes 11.1 s on all of P with 12 worker processes.

### Merged model `merged10b`: levels refitted for the RAW-only p

`MODEL_V` `merged10b` (2026-10-11) changes `merged.LEVELS` to 0.67 / 0.34 / 0.10 (≥ 0.67 *sharp*, ≥ 0.34 *likely*, ≥ 0.10 *unsure*, else *soft*); the p and the ranking are those of `merged10`. Reason: the `merged10` p sits differently from the `merged9n` p, and the old cuts left the *sharp* level under-filled (36 % of the 203 census frames changed level against `merged9n`, 41 lower and 22 higher). Method: the shipped procedure (`levels/levmodels.fit_cuts`, 41-quantile grid, balanced accuracy of the 4 x 4 level-by-grade table) on the 835 graded frames (user grades, human labels), cuts rounded from 0.673 / 0.344 / 0.099.

On the leave-one-burst-out `merged10` p, new against old cuts (paired, burst bootstrap 95 % CI): balanced accuracy 0.550 → 0.570 (+0.020 [-0.011, +0.045], not significant); exact level 0.576 → 0.662 (+0.086 [+0.053, +0.114]); three-class agreement 0.684 → 0.763 (+0.079 [+0.041, +0.116]); *sharp* reach 0.68 → 0.85, purity 0.926 → 0.904. At ISO 6400 or more: balanced accuracy 0.588 → 0.630, exact 0.647 → 0.739. A leave-one-burst-out refit of the cuts gives balanced accuracy 0.542, so the gain is in-sample (the old cuts were in-sample too). Census (203 frames, two shoots): level shares *soft* / *unsure* / *likely* / *sharp* 0.15 / 0.13 / 0.21 / 0.45 against 0.15 / 0.06 / 0.25 / 0.42 for `merged9n` (0.18 / 0.09 / 0.33 / 0.34 with the old cuts); frames whose level differs from `merged9n`: 71 of 203 (30 lower, 30 higher; with the old cuts 74, 41 lower, 22 higher). Round 7 (103 frames graded by the user): *sharp* or *likely* on 24 of 34 sharp-graded, 26 of 47 soft-graded frames (24 and 27 with the old cuts). Spot 9 (24 frames) and spot 10 (26 frames, which the user could barely rate: weak evidence only) change by at most one frame. Burst 705: R52_2154 *sharp* (p 0.983), R52_2156 *likely* (p 0.558), so 2154 stays above 2156.

Within-burst ranking (`merged10` 0.918 binary pair accuracy against 0.933 for `merged9n`, paired -0.015 [-0.026, -0.006]; top-1 0.906 against 0.969) was not fixed: a full-decode box (0.922), burst-relative inputs, a noise term frozen per burst, a pairwise burst ranker (0.907) and a burst-constant tone gain (0.919 pruned, 0.923 full) all stay at or below -0.010 paired. The cause is the RAW box features: within a burst `fa_p` ranks pairs at 0.743 (pruned RAW) or 0.792 (full RAW) against 0.884 on the JPEG. See `notes/2026-10-11-merged10-fix.md`.

### Merged model `merged10`: scoring from the RAW only

User decision, 2026-10-11: "Scoring: let's go for the RAW ... Let's go with RAW only ... okay with the JPEGs being used in required places." Since `MODEL_V` `merged10` no JPEG pixel enters the Fusion Score. The JPEG stays for the subject detector, the trackers, the Subject Tiles inputs, the Blur Meter, the focus and defocus maps, Pan Diff and the displayed image. The text below this section describes the earlier JPEG-plus-RAW model (`merged9n`); where it says `fa_sn` or the Noise Gate, read the RAW Box noise and no gate.

What changed:

- Box inputs. `fa_p` and `fa_tile75` are the C++ library's box features measured on a RAW-derived grey of the AF window, the **RAW Box** (columns `rb_*`): crxfast pruned decode (`15 | PRUNE_HF`), full-resolution Malvar-He-Cutler demosaic, camera-matrix luma, black level of the frame's own dark strip, and the **Scoring Tone** (a gain that puts the window's median at 0.18, then the sRGB gamma, uint8; `rawcrop.tone_m`). The tone depends on no JPEG style and no exposure. Diffraction Correction takes the Airy width out of the RAW widths as before (scaling it by 0, 0.5 or 1 moves the AUC by under 0.001, so it is kept at 1). RAW Detail and RAW Edge Width stay on the full decode.
- Noise input. `Ln = clip(log2(rb_noise_sigma / s0), lo, hi)` with the library's noise sigma of the RAW Box grey (8-bit Scoring Tone units: median 2.21 on the fit rows, 98th percentile 6.77, maximum 12.06, against 3.3 median for the JPEG's). Constants: bias 0.2896, `w_noise` 0.4291, `s0` 1.8103, `lo` -0.2412, `hi` 1.9020. The Noise Ceiling is `s0 * 2^hi` = 6.766 (`merged.noise_max`).
- Weights `w`, `w'` (the `Ln` interaction), median of the input (fit rows), standardisation (mu, sd):
  - `fa_p`: 0.1986, 0.4089 (median 0.0999, mu 0.1173, sd 0.0931)
  - `fa_tile75`: 0.9013, -0.5758 (median 0.1511, mu 0.1529, sd 0.0272)
  - `lum_r2post`: 1.5189, -0.0282 (median -0.6454, mu -0.7495, sd 0.3965)
  - `lum_z2_log10`: 0.4151, 0.2225 (median 2.2086, mu 2.0480, sd 0.7762)
  - `x_E`: 0.3936, -0.1677 (median -0.3930, mu -0.3621, sd 0.5552)
- No gate. Every CR3 frame with a single AF box and a usable dark strip gets the main model. J5 (the two JPEG box features) scores only a frame with no RAW reading: a file that is not a CR3, a decode failure, a box under 32 px. `mg_why` says why. A RAW Box with RAW features missing falls to J5 on its RAW-box inputs (rare, not validated).
- No-Edge Rule and Noise Ceiling are decided on the RAW Box tiles and the RAW noise.
- Fit. The form, lambda 5, the standardisation and the ISO >= 1600 fit rows are those of `merged9`, refitted on the 835 usable rows of the 854 human-graded frames (`analysis-scripts/rawnoise/rawscore/p1_fit.py`, throwaway; protocol T4.Fus, leave-one-burst-out, 1000-burst bootstrap, seed 20261006). Level cuts first kept (0.78 / 0.31 / 0.14), refitted in `merged10b` (next section).
- Within-burst ranking. The burst rank, the best-frame mark and the Best key use the RAW model's p (`mg_rank`) for every frame with a RAW reading, including frames whose level is withheld. Frames with no RAW reading stay unranked.

Evidence (854 graded frames, user grades, leave-one-burst-out AUC sharp against the rest, burst bootstrap 95 % CI; `merged10` against `merged9n` as shipped):

- All: 0.914 [0.884, 0.938] against 0.908 [0.875, 0.937]; paired +0.006 [-0.013, +0.023]. Level agreement 0.81.
- JPEG-noise tertile 3: 0.877 against 0.858 (+0.019). RAW-noise tertile 3: 0.883 against 0.860 (+0.023).
- ISO 1600 to 5000: 0.899 against 0.909 (-0.010 [-0.026, +0.007]). ISO 6400 and above: 0.915 [0.865, 0.957] against 0.884 (+0.031 [-0.025, +0.068]); level agreement 0.67.
- Within-burst pair accuracy (33 bursts): binary pairs 0.918 [0.894, 0.939] against 0.933 [0.907, 0.959], paired -0.015 [-0.026, -0.006]; ordinal pairs 0.893 against 0.901; top-1 0.906 against 0.969 (32 bursts). `merged10` ranks within a burst slightly worse on this set.
- Spot 10 (26 frames graded by the user, 7 runs: 14 sharp, 12 mid): level agreement with `merged9n` 0.31 (0.42 on the 19 frames with a level in both); `merged10` calls 10 of the 26 soft where the grades hold none, so at that noise it is more pessimistic than the user. Within-run ranking (5 runs with variation): top-1 4 of 5 for `merged10`, 5 of 5 for `x_E` alone, 3 of 5 for `merged9n`; mean Spearman +0.24, +0.44 and +0.24. A level census of 203 frames of two shoots (old to new, same label): 0.64 overall, 0.74 at ISO 1600 to 5000, 0.59 at ISO 6400 and above; `merged10` withholds far fewer frames (no *overnoise* on the 65-frame card set where `merged9n` had 19).
- Costs: box on one thread, JPEG 15.0 ms, RAW pruned 18.8 ms, RAW full 37.5 ms (spike, `notes/2026-10-11-raw-first.md`).

Caveats: the grades come from one R5 Mark II body and one rater; the user has not reviewed the new levels on spot 10, where the model is more pessimistic than the grades; the level cuts were not refitted.


`field/merged.py` (`MODEL_V` `merged9n` before `merged10`) gives the probability that the AF box is sharp from five features (the fifth, `x_E`, is described under *RAW Edge Width input* below; the account up to there is that of four): the two JPEG features of the frame (`fa_p`, the library p of the AF box; `fa_tile75`, the library's steepness of the sharpest tiles) and two fine-detail features of the Bayer mosaic (`lum_r2post`, `lum_z2_log10`, `field/rawfeat.py`, computed by `field/rawfeat_cpp.py` through the C++ library when it has the export, else numpy). It is a logistic regression with a measured-noise interaction, `Ln = clip(log2(fa_sn / s0), lo, hi)`, where `fa_sn` is the C++ library's JPEG noise σ of the same region (the AF box's own `fa_sn`; another region's own for a region the caller measures):

    logit = w0 + sum_i w_i z_i + sum_i w'_i z_i Ln + w_N Ln,   z_i = clip((x_i - mu_i) / sd_i, -6, 6)

A missing feature takes the training median, with one exception (*No-Edge Rule*, `merged4`): a box with no measurable edge tile (`fa_tile75` missing, `tiles_c` 0) gets no p and the *noedge* level, and ranks below every frame with a p. Before, its missing `fa_tile75` took the median, and a box that held only texture (the library's texture fallback gives it a p) scored near 0.45, *unsure*: on the cats stack card five frames of one burst (R52_0554, 0555, 0572 to 0574) sat among the middle of the ranking. The other missing features (the RAW pair) still take the median or the J5 fallback. Fit (`merged9`): L2 logistic (lambda 5 on the standardised weights, bias unpenalised) on the 785 human-labelled main-model rows of the 835 decoded frames of the 854-frame study table (the frames the main model scores: both RAW Detail features and the Frame Noise slope available), with the RAW features from each frame's own noise slope, `fa_sn` as the current runtime library measures it, and `x_E` as below. `s0` = 2.659 (median `fa_sn` of the 247 ISO 1600 rows), `lo` = −0.492 and `hi` = 1.274 (p2 and p98 of `Ln` on the fitted rows: `fa_sn` 1.89 to 6.43; a frame outside is held at the edge instead of extrapolating the line). Earlier fits used other row sets (`merged3` to `merged6`: 804 rows, with the R5 Mark II noise table in place of Frame Noise), and their numbers below are marked as such. The coefficients are in `field/merged.py` `MAIN`, the fit in `analysis-scripts/jpegslim/refit_slim.py` (the procedure of `analysis-scripts/merged/fit_merged3.py`; its `--full` run reproduces the `merged4` five-input coefficients exactly).

**Two JPEG inputs (`merged5` against `merged4`).** Until `merged4` three more JPEG inputs entered: `es` (the burst focus score), `fa_hf` (band-pass detail over grain) and `fa_ob` (outline blur). Leave-one-burst-out ridge refits of every subset of the five on the 854 graded frames (`notes/2026-10-06-rawnoise-v3.md`, step 3; user grades) found no loss without them: Fusion Score form, target sharp against the rest, five inputs 0.903 [0.871, 0.931], `fa_p` + `fa_tile75` 0.909, paired +0.006 [0.001, 0.011], ISO 6400 and above +0.025 [0.003, 0.055]; target sharp or slight against soft, +0.003 [−0.000, +0.007]. Dropping them also stops the Fusion Score from needing the burst pass: `es` is only an input of the old burst verdict now. The `merged5` coefficients were refitted on the 804 rows of that time (J5 on the 854) with the same lambda 5, standardisation and noise term; in-sample AUC of `MAIN` 0.912 against 0.914. `fa_hf` and `fa_ob` stay stored in the row, for the Outline blur and Detail over grain lines of the AF panel and the wrong-part rule of `focus_abs`.

**Ln against the ISO term (`merged3` against `merged2`).** The ISO term `L = log2(ISO / 1600)` was replaced by `Ln` because ISO is a setting, not the noise the JPEG features read through: at one ISO a noisier body or a stronger in-camera noise reduction moves `fa_sn`, not ISO. On the 804 rows of the `merged3` fit, leave-one-burst-out AUC (burst bootstrap, 2000 draws, seed 0): `Ln` (M2) 0.888 [0.855, 0.917], the ISO term (M0) 0.901 [0.870, 0.928], paired difference −0.0125 [−0.0302, +0.0034]: a small loss that the interval does not separate from zero. In-sample AUC of that fit on the 804 rows 0.914. Portability to another body or JPEG engine is untested: the labels come from one R5 Mark II body, and the gain the noise term is meant to give (the level follows the noise of another body at the same ISO) cannot be seen on it. The spike that chose the form is `notes/2026-09-30-noise-term-spike.md`.

**Noise Ceiling (`merged9n`).** The fit covers `fa_sn` 1.89 to 6.43 (`s0 * 2^lo` to `s0 * 2^hi`, `merged.noise_max`); only 20 of the 854 graded frames lie at 6 or more and 5 at 7 or more. Above 6.43 `Ln` is held at `hi`, so the score is the edge of the fitted range, and a missing edge tile no longer proves a soft frame: on the 2026-10-10 card burst R52_1931 to R52_1941 (`fa_sn` 7.6 to 9.0) was mostly *noedge*. A frame above the ceiling that the No-Edge Rule would mark *noedge* now gets the level *overnoise* ("beyond calibrated noise") and no p; its `mg_why` says the measured noise is above the fitted range. A frame above the ceiling that gets a p keeps its level and the page marks it *extrapolated*. Rows that come from the library's own *noedge* (no library p) and the texture-fallback case follow the same rule (`cppmodel.box_level`), the Subject mode too (`track.measure`). Ranking and the AF+Subject rules treat *overnoise* like *noedge*; the box-off-subject rule (fa4c) treats it like *noedge* and *nodata*. LEVELS, the coefficients and J5 are unchanged. On the 861 frames of the 2026-10-10 card, 42 of the 107 *noedge* frames lie above the ceiling (ISO 12800: 7, 16000: 7, 20000: 14, 25600: 14) and become *overnoise*; 109 scored frames carry the extrapolated note (66 *sharp*, 21 *likely*, 20 *soft*, 2 *unsure*).

**RAW Edge Width input (`merged9` against `merged8`).** `x_E` (`field/rawedge.py`, minus the shrunk log2 of the edge width in sensor px, read between the two green planes of the same RAW window; *RAW Edge Width* *(proposed)* in [ALGORITHMS.md](ALGORITHMS.md)) is the fifth input of `main`, with its own `Ln` interaction. The weights are refitted on the same rows with the same form, lambda 5, standardisation and noise term (`analysis-scripts/rawnoise/calib/c6_merged9_fit.py` reproduces the `merged8` weights exactly from the same call, then prints the five-input fit; 785 fit rows). Bias 0.244, `w_noise` 0.197, and per input `w`, `w'` (the `Ln` interaction):

- `fa_p`: 0.119, -0.828
- `fa_tile75`: 1.106, -0.379
- `lum_r2post`: 1.118, 0.577
- `lum_z2_log10`: 0.241, 0.519
- `x_E`: 0.376, 0.117 (median -0.393, mu -0.362, sd 0.555)

Why: on the 296 round-2 tiles the user graded, the grass-over-sky tiles marked sharp score *sharp* in 33 of 77 with `x_E` against 18 of 77 for `merged8` (the RAW detail features read the sky's grain and the edge steepness of those tiles as soft; the edge width reads the blade edges). On the 854 graded frames the leave-one-burst-out AUC moves by +0.004 pooled (notes/2026-10-10-fusion-calibration-spike.md, notes/2026-10-10-raw-edge-width-spike.md): a small gain pooled, the case above the point. LEVELS, J5 and the No-Edge Rule are unchanged.

Caveats. (1) A frame without a reading (state *none* or *lowsnr*, the frame's own Frame Noise slope unusable, no RAW) takes the fit's median `x_E`, so it is not `merged8` unchanged: the standardised median is not zero (-0.056) and the other weights were refitted. On the 144 main-model frames of the 200-frame cam0929-card1 pass with `x_E` forced missing, p9 - p8 has median -0.010 and a largest absolute change of 0.104. (2) The reading uses the frame's own `a` at pass time, not the folder chain's, as the spike did; the chain's `a` only enters through the two RAW Detail features. (3) The prior and the weights come from one R5 Mark II body and the user's grades; another body is untested. (4) Cost: the reading roughly doubles the time of the RAW step of a frame (about 20 ms against the decode's 25 ms and RAW Detail's 1 ms); the pass of a 98-frame folder grows by about 20 %. (5) The Subject Fusion zone takes its own `x_E` from the zone's RAW window like its other RAW features.

**Fallback J5.** The same two JPEG features, no noise term (leave-one-burst-out AUC 0.802 on the 854 against 0.797 with five inputs). J5 scores a frame when `fa_sn` is unknown, when (until `merged9n`) the noise gate was off, and when neither RAW feature is available (not a CR3, no RAW decoder, an AF box too small for the RAW window, a sensor whose dark strip is narrower than 46 columns). `mg_why` gives the reason for every J5 frame.

**In the analysis pass.** Since `MODEL_V` `merged2` the merged P(sharp) is the score of the AF-box mode for `cpp` rows. The worker (`boxbackend.analyse`, `field/rawgate.py` `add_to_row`) reads each single-box CR3 frame (until `merged9n` only where the noise gate was on, now retired) and decodes the AF box's sensor window plus the optical-black strip with crxfast (one thread per worker, `MAGPIE_CANON_RAW_THREADS`) and computes the two RAW Detail features and the RAW Edge Width reading (`x_E`, with the frame's own noise slope). The row stores `lum_r2post`, `lum_z2_log10`, the `raw_ew_*` reading, `raw_gate` (`on`, `off` or `fail`), `raw_why`, `raw_dec`, `raw_ms` and `raw_gv` (the gate version, `rawgate.GATE_V`). After the burst pass, `rawgate.score_frames` computes `mg_p`, `mg_model` (`main` or `J5`) and `mg_why`, and `cppmodel.classify_row` uses `mg_p` as `fa_p` and cuts it with the merged levels below. On a row that carries subject features (from before `CACHE_V` `f11`), the subject stage keeps its veto: a passing level becomes *wrongpart* when `p_bird` is below 0.5, and a frame without subject confidence is capped as before. New rows have no subject features, so the veto does not apply to them. *noedge* and *nodata* still come from the library's own level. Rows of the other box backends keep `focus_abs` (`fa4`) and have no merged p; `mg_why` says so. `af_field.py` applies the same step (`rescore_merged`), so its `frames.csv` and the viewer agree.

**In the library view.** The library view shows the same merged P(sharp) ([USER-GUIDE.md](USER-GUIDE.md#the-library-view)), and measures the RAW (no decode switch; a plain JPEG file is measured on its JPEG). It uses the RAW features stored by the analysis pass; for a row without them it computes them on demand. For `cpp` rows its p equals the stored `mg_p`. `fa_p` in the model is the box-only library p (`cppmodel.lib_level`), so no subject score enters it. The on-demand path (`rawgate.features`: `rawcrop.info`, `rawfeat_cpp.box_window`, `rawcrop.sensor`) was checked against the offline path (rawpy decode, numpy `rawfeat.raw_features`, `merged.score`) on 20 frames: the model choice agrees on all 20, the largest difference in p is 2.9e-5, in `lum_z2_log10` 1.7e-4 (the 1 DN black-level difference between crxfast and rawpy).

### Diffraction Correction

A small aperture blurs a perfectly focused frame (diffraction), and a level means "the frame physically can not be any sharper than this". `field/diffraction.py` therefore takes the aperture's own blur out of the readings before they are scored. It uses the file's own tags only: the EXIF f-number N (Canon's value already includes an extender, so the extender tag is not applied again), the pixel pitch from the sensor size tags over the image size, and the magnification m from the focus distance (thin lens), giving N_eff = N (1 + m). The loss is the exact diffraction MTF of a circular pupil over 450-650 nm.

- **RAW Detail.** `lum_r2post` is the posterior of r2 - delta_r2, where delta_r2 is the shift of the fine-to-coarse band ratio that diffraction alone causes at N_eff and the pitch. `lum_z2_log10` is not corrected.
- **JPEG.** The widths behind `fa_tile75`, `es_c50`, `es_n50` and `ob_q25` lose the Airy width: s_c = sqrt(s^2 - s_airy^2), never below the in-focus width of 0.578 px (half of it for `ob_q25`, which is in half-resolution px). `fa_p` is then recomputed from the corrected widths (`cppmodel.lib_level`), and `fa_tile75` enters J5 and the Fusion Score corrected. The stored `lib_*` columns stay as the library measured them.
- **Subject mode.** The Subject Score's inputs `fa_sm_es_c50_*`, `fa_sm_es_n50_*` and `fa_sm_ob_q25_*` (every variant) take the same width corrections as the AF box's `lib_*` features, with the frame's own aperture (`diffraction.subj_row`, applied inside `cppmodel.classify_subject`; a row without the aperture or the pixel pitch passes unchanged). The missing-outline constant `b_miss` is a logistic weight, not a width, so it is not corrected. The Subject Fusion zone is scored through the AF-box path and carries the correction already. The stored `fa_sm_*` columns stay as the library measured them.

The weights of the models are unchanged (`merged6` differs from `merged5` only in its inputs). The row's `diff` column says what was used: `abs` (N, pitch and m known), `abs-m0` (no usable focus distance, m = 0), `abs-mhigh` (m above 0.25, where the focus distance tag is coarse), `none` (no f-number or sensor size: the frame gets the old values exactly) or `off` (`MAGPIE_DIFFRACTION=0`); `diff_neff`, `diff_sa` (the Airy sigma in px) and `diff_dr2` give the terms. On the labelled R5 Mark II shoot (839 frames, user grades) the pooled Fusion AUC stays 0.921, the reach of the level 0.9 among graded-sharp frames at N >= 10 rises from 0.25 to 0.77 at 6 % purity, and the median Fusion score of the frames moves from 0.735 to 0.897 at f/10 and from 0.786 to 0.878 at f/7.1. The legacy `fa4` model and the Noise Gate are not corrected.

### Merged model: noise gate (retired) and user weights

Until `merged9n` a **Noise Gate** (with the **Noise Anchor** calibration per camera setting) sent frames whose JPEG noise `fa_sn` lay below 2.3 (the labelled R5 Mark II shoot) to the JPEG-only model J5, because the RAW readings added little there and cost a decode. It is gone since `merged10` (2026-10-11): scoring reads the RAW only, every CR3 frame gets the main model (`GATE_V` `g8`, `rawgate.gate` always true), and the calibration code and `MAGPIE_GATE_CALIB` are removed. The history of the gate's fit is in the git log before this change and in `notes/`.

**User weights.** The user's own balance stays, regrouped for the RAW-only model. The merged model's inputs fall in two groups: **Edges** (`fa_p` and `fa_tile75` of the RAW Box, and the RAW Edge Width `x_E`) and **Detail** (`lum_r2post`, `lum_z2_log10`). The Fusion weights card has four bands of the RAW noise sigma `rb_noise_sigma` (equal width in `Ln` over `[lo, hi]`) with one slider `b` in [-1, +1] each; the effective weight `w + w' Ln` of the Edges inputs is multiplied by 2^-b and of the Detail inputs by 2^+b, with `b` interpolated linearly in `Ln` between the band centres and held beyond the outer ones. Intercept and noise term are not touched, and the shipped coefficients stay as fitted. With *Apply to levels* on, the folder is scored again from the stored features with the latest set (no re-analysis); the Subject-mode zone score keeps the shipped weights. A saved set carries the stamp `fusion_user.GROUPS_V` (`edges-detail-1`): sets of an older viewer (JPEG / RAW groups, noise bands of the JPEG sigma) are kept in `fusion_user.json` but never applied. J5 frames (plain JPEG, ORF, a CR3 whose RAW read failed) are not touched by the weights.

### Merged model: levels

**Level cuts `merged8` (history; the shipped cuts are 0.82 / 0.45 with no *soft* level, see `merged11s` and `merged11t` above).** The levels follow the user's four grades (sharp = sharp, likely = slight, unsure = soft, soft = very soft), and `merged.LEVELS` = 0.78 / 0.31 / 0.14 (≥ 0.78 *sharp*, ≥ 0.31 *likely*, ≥ 0.14 *unsure*, else *soft*). The cuts come from the level-cuts spike (`notes/2026-10-07-level-cuts.md`, `analysis-scripts/rawnoise/levels/`): fitted leave one burst out for the balanced accuracy over the four grades, 0.778 / 0.310 / 0.142 on the fresh ratings copy and 0.792 / 0.323 / 0.151 on the 854-table grades. On 835 graded frames (human grades, leave one burst out) the balanced accuracy over the four grades goes from 0.405 to 0.540 (paired +0.136 [+0.080, +0.197]); the *sharp* level's purity from 0.97 to 0.91 and its reach from 0.36 to 0.67. The p and the ranking do not change. The old cuts 0.90 / 0.70 / 0.40, described below, polarised the levels: few frames sat in *likely* and *unsure* where the user's slight and soft grades are. The figures below are those of the old cuts.

The merged P(sharp) is calibrated on the labelled frames (the share of sharp frames in each p bin follows p), so its levels are cut on p directly (until `merged7`, `merged.LEVELS` = 0.90 / 0.70 / 0.40: ≥ 0.90 *sharp*, ≥ 0.70 *likely*, ≥ 0.40 *unsure*, else *soft*). The thresholds keep the meaning of the old levels (*sharp*: at least nine in ten frames sharp, *likely*: most frames sharp, *soft*: mostly soft) while the better model moves more sharp frames into the passing levels.

Sharp share and count per level on the 854 labelled frames (leave-one-burst-out gated merged p against the old library level of the same runtime rows):

| Level | Old (library p) | New (merged p) |
|---|---|---|
| sharp | 0.92 (103) | 0.96 (228) |
| likely | 0.87 (138) | 0.83 (214) |
| unsure | 0.62 (334) | 0.58 (160) |
| soft | 0.33 (270) | 0.12 (252) |

Pass = *sharp* or *likely*. Old: 241 frames pass, 0.892 of them sharp, 0.414 of the sharp frames pass. New: 442 pass, 0.898 sharp, recall 0.765. Differences with 95 % burst-bootstrap intervals: pass sharp share +0.006 [−0.041, +0.051], recall +0.351 [+0.188, +0.518], share of all frames that pass without being sharp +0.022 [+0.004, +0.045] (26 against 45 of the 335 non-sharp frames). Soft and very soft frames in the passing levels: 5 old, 5 new, of 157.

Confusion tables (rows: old level, columns: new level, frame counts; last column the sharp share of the row):

ISO 1600 to 5000 (603 frames, 0.554 sharp): pass sharp share 0.862 old, 0.869 new; recall 0.431 old, 0.754 new.

| old \ new | sharp | likely | unsure | soft | n | sharp share |
|---|---|---|---|---|---|---|
| sharp | 30 | 22 | 6 | 0 | 58 | 0.88 |
| likely | 35 | 37 | 32 | 5 | 109 | 0.85 |
| unsure | 57 | 88 | 49 | 53 | 247 | 0.60 |
| soft | 7 | 11 | 22 | 145 | 185 | 0.22 |
| wrongpart | 3 | 0 | 1 | 0 | 4 | 0.75 |
| sharp share | 0.96 | 0.79 | 0.55 | 0.10 | | |

ISO 6400 and above (201 frames, 0.672 sharp): pass sharp share 0.880 old, 0.931 new; recall 0.163 old, 0.704 new.

| old \ new | sharp | likely | unsure | soft | n | sharp share |
|---|---|---|---|---|---|---|
| sharp | 5 | 4 | 1 | 0 | 10 | 0.90 |
| likely | 3 | 3 | 5 | 4 | 15 | 0.87 |
| unsure | 25 | 25 | 19 | 17 | 86 | 0.69 |
| soft | 13 | 22 | 22 | 28 | 85 | 0.58 |
| wrongpart | 0 | 1 | 0 | 0 | 1 | 1.00 |
| sharp share | 0.93 | 0.93 | 0.64 | 0.16 | | |

Below ISO 1600 (50 frames, all sharp) all 50 are *sharp* in the new levels (49 passed before). The alternatives 0.80 / 0.50 / 0.20 (pass sharp share 0.852, recall 0.921) and 0.85 / 0.60 / 0.30 (0.875, 0.863) pass more frames at a lower sharp share; 0.90 / 0.70 / 0.40 was chosen because it is the one that does not lower the sharp share of the passing levels. These numbers are in sample for the threshold choice (the p values themselves are leave-one-burst-out).

## Subject mode and subject sources

Design: `notes/superpowers/specs/2026-09-26-subject-mode-design.md`. The AF-box level rates the subject inside the camera's box. When the box lags behind a subject that is inside the depth of field, the box holds background and the frame fails although the user rates it sharp: 21 of the 91 sharp-rated frames fail the shipped model, and in 8 of them the box sits off the subject (box offset ≥ 0.65 box sizes, box/subject IoU ≤ 0.13). The Subject mode rates the subject instead, wherever the box is: every qualifying tile of the subject's mask, except the tiles that a foreign object in focus (a leaf, twig, grass blade or fence wire) crosses. The subject is the one you select with T in a burst ([USER-GUIDE.md](USER-GUIDE.md#rating-mode-and-subject-source)); the analysis pass does not look for a subject. M switches between the AF-box and Subject modes without re-analysing. Until 2026-09-28 the analysis pass ran three subject sources on every frame (Camera, YOLO and Hybrid, six levels); those passes, the source switch S and the detector journal are gone, and the parts of this section that describe them are kept as the record of the evaluation.

### Sources

Algorithm map names: Subject Detector (YOLO), Template Tracker, Detector Tracker ([ALGORITHMS.md](ALGORITHMS.md)).

There is one source, the selected subject (`yolo` in the code). The subject is found only when you press T:

1. `GET /api/trackcands` runs the detector on a 1/4-scale decode of the whole frame and returns the candidates. Without a network (no onnxruntime or ncnn, no model file, or *Neural networks* off in the settings) there are no candidates, and you drag a box of at least 32 px a side.
2. `POST /api/track` (`track_burst`) follows the box through the burst with the burst tracker (K picks it), then measures every frame:
   - `track.measure`: the cpp box backend's analysis of the tracked box instead of the AF box (the library's box-only p and the merged P(sharp)). Display only; nothing is stored.
   - `track_subject`: `subject.segment_box` runs the detector on a crop of the tracked box grown on every side by `SEG_GROW` (0.25) of its longer side and takes the detection that overlaps the box by at least `SEG_IOU` (0.30). `frame.subject_sources` measures that mask (the AF-box mode's subject features and the Subject-mode features below, one grey decode), and `cppmodel.classify_subject(cols, 'yolo')` gives the level. `src` is `mask` when the mask gave a level, else `box` (no network, no detection in the box, or no level from the mask): the frame then keeps the tracked box's measurement.
3. `tracked_overlay` turns the result into the burst's overlay, kept in `tracked.json` in the state folder as {folder: {burst: overlay}}. A frame without a tracked box is *nosubject* and gets no rank; the others are ranked by p, with *wrongpart* (only with `MAGPIE_WRONGPART=1`) below every other frame. While an overlay exists, the page shows its levels, p, rank, best frame and counts in Subject mode (AF box mode rates on the AF box). Shift+T (`POST /api/track/undo`) drops it; the stored rows never change.

The key of a stored track holds `track.VERSION` (`t6`), `subject.version()` (`s4`, `s4+fast` in the fast detector mode) and `cppmodel.MODEL_V`, so a change of any of them measures the frames again. `GET /api/subject` and the library view use the selected subject's box and mask (the packed mask of `subject_cpu.pack_mask`), so they show exactly what was measured.

The removed sources, for the record: Camera was the library's CPU subject finder (`sharp_subject_rgb`) seeded from the camera's AF box (columns `cs_*`); Hybrid seeded that finder with the YOLO mask's core and cut thin parts the Camera mask did not share (`HYBRID_V` `h2`, columns `hs_*`); YOLO was the detector's mask on the whole frame (`fa_s_*`, `fa_sm_*`). The Evaluation, Occluder rejection and Speed sections below still report all three.

### Subject-mode features

Algorithm map names: Subject Tiles, Subject Score, Subject Fusion ([ALGORITHMS.md](ALGORITHMS.md)).

Since `SM_V` `m5` the Subject-mode headline is the Fusion Score on the sharpest zone (`sm_zone`), not the Subject Score. The zone is measured like the AF box (J5 features, RAW Detail, J5 fallback; the Noise Gate that once switched the RAW Detail on is retired, see the section on the retired gate) and scored with the same `merged9` coefficients (`x_E` from the zone's own RAW window), which were fitted on AF-box frames and are not refitted on the zone. Its level uses the merged levels (`merged.LEVELS`, 0.82 / 0.45 since `merged11t`) and it ranks the burst. The Subject Score is still computed and shown as secondary; where the zone has no Fusion inputs it is the headline, and the panel says so.

Since `SM_V` `m6` (*Anchor Zone*) the zone of a tracked frame is the sharpest 3 × 3-tile block that overlaps the frame's single AF box, else the library's sharpest block of all. The library picks one global zone and exports no candidates, so `subject_cpu.anchor_zone` repeats its search on the returned tile list (per grid the block with the best median `es_c`, a block needs half its tiles with a finite `es_c`, the best grid wins; without an anchor it returns the library's zone exactly) and keeps the blocks that overlap the anchor. Why: on the cats card the global block of R52_0542 sat on an ear and paw with no overlap with the AF box on the eye (p 0.981, rated slight by the user). The Subject Score's `*_best` features stay those of the library's zone.

`sharp_measure_mask_ex_u8` (library, `sharplib`) runs the version-3 kernels of `sharp_measure_u8` (structure-tensor coherence, grain correction, 160 px tiles on 16 grids, the same edge rules) inside the mask, then rejects the occluded tiles:

- A tile qualifies when at least half of it (`mask_cover` 0.5) lies inside the mask dilated by 8 px (`mask_band`), so the outline counts. Pixels outside that level are ignored inside the tile.
- **Occluder rejection** (`SHARP_MASK_REJECT`). A foreground object in focus almost always continues outside the subject. Sharp, coherent structure in a ring just outside the mask seeds; sharp, coherent samples of the subject's level within 24 px of a seed are flagged as occluder edges. The flags then grow along their own edge line into the subject: each flag carries the edge orientation it started from and reaches samples up to 16 half-res samples along that line, at most 1 sample off it, whose orientation is within 20°, for at most 300 samples. A twig that crosses the whole subject is followed across low-contrast stretches, while the subject's texture and outline, which turn, stop the growth. A tile is rejected when at least a quarter of its strongest candidates (the top 10 % by gradient) are flagged; outline points on flags are dropped. Constants and the choice of this rule: [Occluder rejection](#occluder-rejection).
- Occluder rejection is experimental and off by default (`subject_cpu.REJECT`, the setting *Occluder Rejection · tiles*, config `occluder_reject`). While it is off, the kept tiles are all qualifying tiles, and `SM_V` gets an `n` (`m4n`).
- **Exclusion** (removed with the Camera source). With rejection on, pixels of the detector mask outside the Camera mask but within 32 px of it (typically a swallowed leaf) were treated as outside when the seed ring was placed, so an occluder there was seeded (`subject_cpu.source_exclusion`). Without the Camera mask there is no exclusion.
- `sm_es_c50_all`, `sm_es_n50_all`, `sm_ob_q25_all`: es_c50 and es_n50 as the box features (the mean over the grids of each grid's median over the kept tiles) and the weighted q25 outline blur of the kept points. These drive the level.
- `sm_es_c50_raw`, `sm_es_n50_raw`, `sm_ob_q25_raw`: the same before rejection. `sm_tiles_meas` counts the qualifying tiles over the 16 grids, `sm_tiles_rej` the rejected ones, `sm_rej` holds the rejected cells (image pixels, `x0,y0,x1,y1;...`, a cell counts when at least half of the qualifying tiles covering it are rejected) for the overlay.
- When every tile is rejected the features are NaN and the level is *noedge*.
- `sm_es_c50_best`, `sm_es_n50_best`, `sm_ob_q25_best` and `sm_zone`: the sharpest 3 × 3-tile zone of the kept tiles (`mask_zone` 3, about 480 px), the earlier model's features, kept as a library option (`SUBJECT_VARIANT = 'best'`). `sm_tiles_q` and `sm_tiles_total` count the tiles.

### Models

**AF-box mode.** The rule of `cppmodel.classify_row` (contrast level, then the `p_bird` subject stage where a row still has subject columns; new rows have none). YOLO keeps the shipped `P_COEF`. The per-source refits for Camera and Hybrid (`P_COEF_SRC`) went with those sources; `P_COEF_SRC` is empty. The YOLO AF-box level is unchanged, bit for bit, on all 840 frames of the features file (`analysis-scripts/viewer/cppmodel_src_test.py`). The shipped `P_COEF` were fitted with the bird-only detector (`s1`); with all camera subject types (`s2`) they score 0.012 lower on the rated frames, within the noise ([Evaluation](#evaluation)), so they stay.

**Subject mode.** `cppmodel.classify_subject`:

    p = logistic(b0 + b_c * es_c50_best + b_n * es_n50_best + b_ob * ob_q25_best)

with `b_miss` in place of the outline term when `ob_q25_best` was not measured. `cppmodel.SUBJECT_VARIANT` (`'best'`, the sharpest 3 × 3-tile zone) selects the feature set; `'all'` gives every qualifying tile after rejection, `'raw'` all tiles without rejection. The variant and the coefficients go together: setting `SUBJECT_VARIANT = 'all'` needs the `all` coefficients below.

A tracked box is scored on the detector's mask (`subject.segment_box`). When the crop holds several instances, Nearest Subject picks the one whose nearest mask pixel lies closest to the anchor's centre (a tie, within 1 px, goes to the larger overlap of its box with the anchor); the anchor is the frame's single AF box when its centre lies inside the tracked box, the bounding box of the in-focus AF boxes when there are several, else the tracked box. A box with no detection or no mask keeps the box measurement (Detail Contrast); no ellipse stands in for the mask (Box Ellipse and Mask Check were removed in track version `t14`). The `best` coefficients below were fitted when the high-ISO stack frames without a mask were scored on the ellipse inscribed in the box, which is why they are listed under that source; the fit is not redone.

The `best` coefficients (the default since 2026-09-30) are a ridge logistic (lam 0.01, the same fit as below) on the 226 rated frames that have a sharpest-zone measurement plus the 149 measured frames of 7 high-ISO stacks of one scene (32 sharp; labels from an agent's RAW band-pass curve, not human ratings), a stack frame weighing 0.05 of a rated frame so the shift from the rated-frames-only fit stays small:

| Source | b0 | b_c | b_n | b_ob | b_miss |
|---|---|---|---|---|---|
| YOLO (fitted with Box Ellipse stack frames), `best` | 0.13937 | 63.52479 | −63.25354 | −1.85621 | −4.14743 |

The stack labels are few (7 stacks, one scene), so the fit stays close to the rated frames. The `best` features separate a sharp frame from a soft one at ISO 12800 only weakly, so the score ranks such frames but seldom reaches the *sharp* level on them; `notes/2026-09-30-subject-ellipse.md` has the numbers.

The earlier `all` coefficients were fitted on the 249 rated frames (full data, `subject_mode.py eval --sm`, 2026-09-26) on the `m3` features with the default rejection, Hybrid `h2` and subject model `s2` (`SUBJECT_COEF_PROVISIONAL = False`):

| Source | b0 | b_c | b_n | b_ob | b_miss |
|---|---|---|---|---|---|
| YOLO (the selected subject), `all` | 4.44655 | 112.80678 | −125.61094 | −3.63865 | −4.57016 |

`SUBJECT_COEF` holds only the `best` row now; the `all` row is kept here for `SUBJECT_VARIANT = 'all'`. The fits of the removed sources were Camera −2.81931 / 91.26613 / −78.99746 / −1.53790 / −7.06995 and Hybrid −1.02434 / 81.66554 / −69.96105 / −2.67187 / −12.43557 (b0, b_c, b_n, b_ob, b_miss). The coefficients were fitted on detector masks of the whole frame, with occluder rejection on; the masks of a tracked box (a crop around the box) and rejection off were not part of that fit.

**To refit**: recompute the Subject-mode features with the current library from the packed masks of a features CSV (`analysis-scripts/focus_abs/subject_mode.py smgrid --zone 3 --cover 0.5 --out sm_m3.csv`, CPU only; zone 3 and cover 0.5 are the library defaults, and the `all` variant does not depend on the zone), then run `subject_mode.py eval --sm sm_m3.csv`. It fits the `all` variant (after rejection) per fold, reports it next to `raw`, `best` and `bbox`, and prints the `SUBJECT_COEF` and `P_COEF` snippet for `field/cppmodel.py`. Rows are rescored on load, so a refit needs only a restart. A features CSV computed with the current code already holds these columns: in the benchmark run the smgrid table equalled them on all 840 frames (tile counts 0 against empty for sources without a subject).

Earlier coefficients: provisional ones fitted on unrated frames only, against the pseudo-label *the source's AF-box level passes* (see [Occluder rejection](#occluder-rejection)): Camera −14.32995 / 45.22606 / 31.47497 / −1.64494 / −1.76628, YOLO −1.99394 / 112.00266 / −64.50199 / −8.43491 / −9.65299, Hybrid −7.38973 / 38.61780 / 2.50459 / −1.16701 / −1.37481. The sharpest-zone model (variant `best`, `m2`, fitted on all 249 rated frames): Camera −2.37613 / 81.52989 / −73.96744 / −1.45822 / −7.24403, YOLO 0.16333 / 73.75315 / −73.39026 / −2.15871 / −11.51697, Hybrid 0.01195 / 77.63511 / −74.97726 / −2.39751 / −12.26141 (b0, b_c, b_n, b_ob, b_miss).

Levels, in this order:

1. *nodata* when the frame has no Subject-mode data (no subject selected in its burst).
2. *nosubject* when there is no subject (confidence 0) or no subject box; in a tracked burst, a frame where the tracker lost the subject or it left the frame. It filters like *unsure*.
3. *noedge* when no tile qualified, or every qualifying tile was rejected.
4. Otherwise p: ≥ 0.8 *sharp*, ≥ 0.5 *likely*, else *unsure*.

### Evaluation

This evaluation predates the selection with T: the masks came from the analysis pass on the whole frame, and Camera and Hybrid are removed sources. It is kept as the basis of the YOLO Subject coefficients.

The evaluation used the 249 frames the user rated (91 sharp, 61 rated wrong part in focus; 53 bursts), leaving one burst out (every coefficient, including `P_COEF` for the AF-box rows, refitted per fold), with 95 % intervals from 2000 burst-cluster bootstrap draws. It was run once for the final configuration (2026-09-26: `m3` features, all tiles after occluder rejection; Hybrid `h2`; subject model `s2`, all camera subject types; `analysis-scripts/focus_abs/subject_mode.py eval`); the ratings of Claude agent raters were not used. The all-fail classifier scores 0.635. Pass = *sharp* or *likely* against the rating *sharp*. *Kept* is the share of sharp-rated frames that pass; *wrongpart caught* is the share of wrong-part-rated frames that fail. The differences are paired against the shipped YOLO AF-box row (bird-only detector masks, `det_ncnn32`), which is in sample. **These frames have been scored about 10 times during development**, so small wins are optimistic.

| Mode / source | Accuracy [95 % CI] | AUC | Kept | Wrongpart caught | vs shipped |
|---|---|---|---|---|---|
| AF box, YOLO `s1`, shipped `P_COEF` (in sample) | 0.831 [0.771, 0.877] | 0.904 | 0.791 | 0.852 | – |
| AF box, YOLO `s2`, shipped `P_COEF` (coefficients fitted on these frames with `s1` masks) | 0.819 [0.757, 0.872] | 0.898 | 0.802 | 0.787 | −0.012 [−0.039, +0.009] |
| AF box, YOLO `s1`, refit per fold | 0.811 [0.743, 0.863] | 0.884 | 0.747 | 0.836 | −0.020 [−0.040, −0.005] |
| AF box, YOLO `s2`, refit per fold | 0.795 [0.725, 0.852] | 0.877 | 0.703 | 0.803 | −0.036 [−0.082, +0.004] |
| AF box, Camera, refit per fold | 0.783 [0.715, 0.846] | 0.858 | 0.714 | 0.787 | −0.048 [−0.101, +0.000] |
| AF box, Hybrid `h2`, refit per fold | 0.799 [0.731, 0.856] | 0.867 | 0.725 | 0.803 | −0.032 [−0.079, +0.012] |
| **Subject, Camera** (all tiles, rejection) | 0.787 [0.726, 0.834] | 0.858 | 0.692 | 0.885 | −0.044 [−0.099, +0.010] |
| **Subject, YOLO** | 0.755 [0.683, 0.826] | 0.817 | 0.593 | 0.885 | −0.076 [−0.146, −0.004] |
| **Subject, Hybrid** | 0.807 [0.743, 0.865] | 0.852 | 0.681 | 0.918 | −0.024 [−0.078, +0.035] |
| Subject, Camera, all tiles without rejection | 0.767 [0.691, 0.823] | 0.843 | 0.670 | 0.820 | −0.064 [−0.132, +0.000] |
| Subject, YOLO, all tiles without rejection | 0.743 [0.680, 0.807] | 0.820 | 0.626 | 0.836 | −0.088 [−0.145, −0.022] |
| Subject, Hybrid, all tiles without rejection | 0.779 [0.719, 0.837] | 0.838 | 0.648 | 0.869 | −0.052 [−0.109, +0.013] |
| Subject, Camera, sharpest 3 × 3 zone (after rejection) | 0.791 [0.733, 0.839] | 0.858 | 0.714 | 0.836 | −0.040 [−0.096, +0.014] |
| Subject, YOLO, sharpest 3 × 3 zone | 0.719 [0.648, 0.794] | 0.791 | 0.571 | 0.820 | −0.112 [−0.193, −0.024] |
| Subject, Hybrid, sharpest 3 × 3 zone | 0.775 [0.712, 0.836] | 0.831 | 0.659 | 0.885 | −0.056 [−0.123, +0.020] |
| Subject, Camera, bbox baseline | 0.711 [0.650, 0.768] | 0.774 | 0.549 | 0.754 | −0.120 [−0.182, −0.058] |
| Subject, YOLO, bbox baseline | 0.707 [0.637, 0.774] | 0.763 | 0.484 | 0.852 | −0.124 [−0.201, −0.047] |
| Subject, Hybrid, bbox baseline | 0.655 [0.584, 0.717] | 0.738 | 0.462 | 0.672 | −0.177 [−0.253, −0.094] |

- **The Subject mode does not beat the AF-box mode on these ratings.** Every Subject row is below the shipped row; YOLO's is significantly below. The Subject mode is a second view, for frames whose box lagged, not a replacement. Hybrid's Subject level (0.807) is the closest, and it catches the most wrong-part frames of any row (0.918).
- **Occluder rejection** raises every source against all tiles without it: Camera +0.020, YOLO +0.012, Hybrid +0.028 accuracy, and 0.049–0.065 more wrong-part frames caught (YOLO keeps fewer sharp frames: 0.593 against 0.626). The rule was chosen on unrated frames and synthetic occluders; this is its first score on the ratings.
- **All tiles against the sharpest zone** (both after rejection): about equal for Camera (0.787 against 0.791), all tiles ahead for YOLO (0.755 against 0.719) and Hybrid (0.807 against 0.775).
- **Mask-aware against bbox.** The mask-aware call beats the baseline (the subject's bounding box fed to `sharp_measure_u8`) for every source, by 0.05–0.15 accuracy and 0.05–0.11 AUC.
- **All camera subject types (`s2`) against the bird-only detector (`s1`)**, YOLO AF-box level, paired on the same frames: refit per fold −0.016 [−0.057, +0.025] (16 frames change pass/fail), shipped coefficients −0.012 [−0.040, +0.010] (5 frames change). Neither difference is significant, and the shipped coefficients were fitted on these frames with the `s1` masks, so part of the `s1` lead is in-sample fit. On the rated frames `s2` finds a subject in 238 frames against 227 and changes the YOLO mask (IoU < 0.99) in 19, 11 of them to another object (IoU < 0.5). The shipped `P_COEF` stay.
- **Against the earlier run** (`m2`, Hybrid `h1`, `s1`; same frames, same folds): AF box Camera 0.783 (same), Hybrid 0.811 to 0.799, YOLO refit 0.811 to 0.795; Subject all tiles without rejection Camera 0.767 (same), YOLO 0.775 to 0.743, Hybrid 0.803 to 0.779. Camera's masks did not change, so its rows repeat exactly; the YOLO and Hybrid losses come from the `s2` masks, the `h2` masks, or both (this run cannot separate them; `h2` changes 21 of 227 rated Hybrid masks by more than 1 % IoU on the `s1` masks, `s2` plus `h2` change 47 of 249).

**The 8 lagged-box frames** (out-of-fold levels and p; "recovered" = sharp-rated, the AF box fails, the Subject mode passes). All 8 are rated sharp.

| Frame | Shipped | Camera box / subject | YOLO box / subject | Hybrid box / subject |
|---|---|---|---|---|
| R52_7011 | likely | likely 0.532 / sharp 0.870 | likely 0.592 / unsure 0.458 | unsure 0.318 / sharp 0.885, **recovered** |
| R52_7017 | wrongpart | wrongpart 0.303 / sharp 0.988, **recovered** | wrongpart 0.373 / unsure 0.220 | likely 0.647 / likely 0.655 |
| R52_7033 | likely | unsure 0.477 / likely 0.539, **recovered** | unsure 0.448 / soft 0.181 | likely 0.509 / likely 0.761 |
| R52_7038 | unsure | unsure 0.372 / unsure 0.256 | unsure 0.270 / soft 0.140 | unsure 0.399 / unsure 0.287 |
| R52_7304 | unsure | unsure 0.311 / likely 0.534, **recovered** | unsure 0.290 / likely 0.702, **recovered** | unsure 0.335 / likely 0.734, **recovered** |
| R52_7310 | wrongpart | wrongpart 0.258 / likely 0.785, **recovered** | wrongpart 0.280 / likely 0.784, **recovered** | wrongpart 0.273 / likely 0.772, **recovered** |
| R52_7217 (field0925) | likely | likely 0.506 / unsure 0.452 | unsure 0.497 / unsure 0.495 | likely 0.555 / unsure 0.413 |
| R52_6582 | soft | soft 0.162 / nosubject | soft 0.139 / unsure 0.221 | unsure 0.201 / soft 0.170 |

At least one source recovers 5 of the 8 (7011, 7017, 7033, 7304, 7310): Camera 4, Hybrid 3, YOLO 2. The Subject level passes 5 of 8 for Camera and Hybrid and 2 for YOLO. 7038 fails everywhere; in 7217 the AF box already passes for Camera and Hybrid; in 6582 Camera finds no subject and the others fail.

**R52_6465 and its neighbours** (park1, not rated; full-data coefficients of this run):

| Frame | Camera box / subject | YOLO box (shipped `P_COEF`) / subject | Hybrid box / subject |
|---|---|---|---|
| R52_6464 | soft 0.123 / soft 0.015 | soft 0.011 / soft 0.005 | soft 0.064 / soft 0.012 |
| R52_6465 | wrongpart 0.003 / soft 0.046 | likely 0.725 / soft 0.124 | wrongpart 0.001 / soft 0.050 |
| R52_6466 | soft 0.002 / soft 0.001 | soft 0.000 / soft 0.000 | soft 0.000 / soft 0.000 |
| R52_6467 | soft 0.040 / soft 0.005 | soft 0.000 / soft 0.000 | soft 0.000 / soft 0.002 |

No Subject level and neither the Camera nor the Hybrid AF-box level rates R52_6465 sharp or likely. YOLO's AF-box level stays *likely* (p 0.725; 0.614 with the YOLO coefficients refitted on the `s2` masks), as before: the YOLO mask includes the leaf, and YOLO has no finder to remove it.

**Zone size and coverage** were chosen on the unrated frames only (the ratings file was not read): pseudo-label = the source's AF-box level on frames where the AF box sits on that source's subject (box centre in the mask, coverage ≥ 0.5, offset ≤ 0.5 box sizes; 110 Camera, 48 YOLO, 47 Hybrid frames of the 587 unrated ones), the Subject logistic fitted leave one burst out on those labels (`subject_mode.py select`). Mean AUC over the three sources:

| Zone | cover 0.3 | cover 0.5 | cover 0.7 |
|---|---|---|---|
| 1 × 1 tile | 0.702 | 0.699 | 0.699 |
| 2 × 2 tiles | 0.765 | 0.759 | 0.769 |
| **3 × 3 tiles** | 0.816 | **0.837** | 0.824 |
| all tiles (zone 2 run) | 0.886 | 0.876 | 0.883 |

The all-tiles variant agrees more with this pseudo-label, but the label is itself a whole-box measure, so it favours whole-subject features; that is why it did not decide the choice. 3 × 3 with cover 0.5 became the library default.

**R52_6465, earlier model** (an in-focus grass blade in front of a soft subject; full-data coefficients of the sharpest-zone model; the current model's values are in the table above). The design requires that Camera and Hybrid do not rate it sharp.

| Source | AF box | Subject |
|---|---|---|
| Camera | wrongpart, p 0.003 | unsure, p 0.356 |
| YOLO | likely, p 0.725 | likely, p 0.648 |
| Hybrid (`h1`) | **sharp, p 0.861** | likely, p 0.730 |
| Hybrid (`h2`) | wrongpart, p 0.000 | likely, p 0.573 |

With `h1`, Hybrid's AF-box level violated the requirement. The Hybrid mask kept a strip of the in-focus leaf along the subject: YOLO's mask covers it and the finder, seeded from YOLO's core, does not reject it, so the refitted `p_bird` saw crisp detail on the subject. In the viewer (fast detector mode, ncnn fp16) the `h1` Subject p was 0.677 for YOLO and 0.592 for Hybrid.

**Hybrid `h2`** (`sharp_subject_rgb_hybrid`, fix of R52_6465): `subject_sources` hands the Camera mask to the Hybrid finder. The library uses it only when it agrees with the YOLO seed (at least half of the Camera mask in the seed, covering at least 30 % of the seed core's weight); then it removes the parts of the Hybrid mask outside the Camera mask that are thin (largest inner distance at most 0.15 of the mask's). Thick parts stay, because the Camera finder under-segments multi-coloured subjects; a literal intersection of the seed with the Camera mask was measured and rejected (7 of 53 unrated frames with a clean YOLO mask and an under-segmented Camera mask lost more than 10 % of the mask, and on R52_6465 the mask spread onto the leaves). On R52_6465 the leaf strip leaves the mask (Hybrid mask 209691 to 195654 px). The Hybrid Subject-mode features now nearly equal Camera's (es_c50_best 0.200 against 0.201, same zone); the remaining "likely" comes from Hybrid's own Subject coefficients. On the 840 frames of the test set the Camera mask is used on 502; on the 520 unrated frames with a Hybrid mask the IoU with the `h1` mask has median 1.000, 51 frames under 0.99 and none under 0.9. On the rated frames (masks only, labels not read) 21 of 227 change by more than 1 % IoU, none by more than 10 %. The rated evaluation above is of `h2` (with subject model `s2`).

### Occluder rejection

Algorithm map name: Occluder Rejection ([ALGORITHMS.md](ALGORITHMS.md)).

**Status.** Experimental and off by default (settings page, *Experimental*, *Occluder Rejection · tiles*). The study below was run with all three removed sources; its YOLO results and the exclusion against the Camera mask no longer apply as such, because the Camera mask is gone.

The user's decision: the Subject mode rates all qualifying tiles of the subject, and tiles where a foreign in-focus object crosses the subject are rejected. The rule was chosen on **unrated frames only** (the ratings file was not read for any choice), with three kinds of evidence:

- **Pseudo-label AUC**: the Subject logistic fitted leave one burst out against *the source's AF-box level passes* on the unrated frames whose AF box sits on that source's subject (110 Camera, 48 YOLO, 47 Hybrid frames; the label is noisy and itself a whole-box measure).
- **Synthetic occluders** (`.scratch` prototype, 160 unrated frames): a sharp twig (a slightly bent bar 4, 7 or 11 px wide, 50–90 grey levels off the subject's median, crossing the whole mask through a random point of it) pasted across the subject of a blurred copy of the frame (*btwig*, 284 Camera / 320 YOLO and Hybrid cases) and of the frame itself (*twig*). *Twig ratio* = median of es_c50_all with the twig over es_c50_all without it on the blurred copy (1.00 = the twig is ignored); *> 1.25* = share of those cases lifted by more than 25 %; *twig keep* = share of pseudo-pass frames that still pass with a twig pasted (170–194 frames).
- **Rejections on pseudo-pass frames**: mean share of qualifying tiles rejected on frames the pseudo-label calls sharp (false rejections are not harmful as such, as long as the kept tiles still rate the subject), and overlays of the rejected tiles on real frames.

Columns: Camera / YOLO / Hybrid. p 6465 is the Subject p of R52_6465 with that configuration's full pseudo-label fit.

| Idea | Pseudo AUC | Tiles rejected (pass) | Twig ratio | > 1.25 | Twig keep | p 6465 |
|---|---|---|---|---|---|---|
| none (all tiles, no rejection) | .939 / .871 / .819 | 0 | 1.080 / 1.092 / 1.098 | .327 / .322 / .344 | 1 / 1 / 1 | .333 / .999 / .802 |
| 1. distance rule (flags within 24 px of a ring seed) | .939 / .923 / .815 | .068 / .074 / .085 | 1.065 / 1.074 / 1.076 | .306 / .297 / .306 | .989 / 1 / 1 | .012 / .489 / .062 |
| 1 without the exclusion | .939 / .884 / .819 | | | | | .012 / .999 / .569 |
| 2. excluded pixels seed as well | .939 / .927 / .756 | .068 / .268 / .215 | | | – / .976 / .984 | .012 / .443 / .069 |
| 3. isotropic growth (S ≥ 0.30, gaps 3, 300 samples) | .935 / .918 / .768 | .191 / .098 / .132 | 1.030 / 1.034 / 1.032 | .204 / .153 / .188 | .988 / .979 / .975 | .027 / .053 / .118 |
| **4. directional growth (S ≥ 0.30, gaps 16, 20°, 300 samples)** | .931 / .923 / .800 | .191 / .124 / .132 | 1.023 / 1.028 / 1.026 | .158 / .144 / .162 | .977 / .969 / .964 | .021 / .050 / .080 |
| 4 with S ≥ 0.26, gaps 12 | .928 / .938 / .774 | .242 / .171 / .200 | 1.022 / 1.028 / 1.024 | .148 / .138 / .147 | .953 / .943 / .929 | .012 / .073 / .064 |

- The distance rule alone catches occluders only near the mask edge: the median rejected share of a synthetic twig case was 0, and R52_6465 still reads *unsure* (p 0.489) for YOLO. Wider or looser distance variants (seed 0.38, radius 48 px) did not fix that (YOLO p 0.385–0.983).
- Isotropic growth follows twigs into the subject but also leaks into the subject's own texture; Hybrid's pseudo AUC fell to 0.750–0.768.
- Directional growth keeps the synthetic benefit (twig ratio 1.023–1.028, within 0.004 of the lowest tested) with Hybrid's pseudo AUC back at 0.800, and R52_6465 reads *soft* for every source. It is the default. The cost is more rejections on sharp frames (19 % of Camera's tiles, 12–13 % for YOLO and Hybrid) and 2–4 % of sharp frames losing their pass when a synthetic twig is pasted on them; the pseudo AUC of Camera and YOLO is within 0.01 of the distance rule.
- The exclusion is needed for YOLO: without it R52_6465's YOLO p stays at 0.999.
- Letting excluded pixels seed directly (idea 2) rejected a quarter of YOLO's tiles on sharp frames and cost Hybrid 0.06 AUC; dropped.
- When every tile is rejected, keeping them all (`SHARP_MASK_KEEP_ALL`) or returning *noedge* gave identical results on these frames; the library returns NaN (*noedge*).
- Robust statistics instead of a rejection map (a lower quantile of the tile values, or trimming tiles more than 2–3 MADs above the median) were screened in the first prototype only and not carried forward: they cannot tell an occluder from a sharp part of the subject, and they give no map of what was dropped.
- The rule uses only the library's own maps and the masks, so it keeps working when the Hybrid mask improves: a better mask moves the ring closer to the true outline and cuts the exclusion strip.

**R52_6465** (an in-focus grass blade in front of a soft subject; the design requires that no source rates it sharp), provisional coefficients (the final values are under [Evaluation](#evaluation)): Camera p 0.021, YOLO p 0.050, Hybrid p 0.080, all *soft* (the prototype run on the features-file masks). In the viewer (fast detector mode, INT8 on the CPU) the levels were the same: Camera 0.021, YOLO 0.064, Hybrid 0.080, with 39 of 108, 117 of 215 and 56 of 109 tiles rejected.

**The 8 lagged-box frames** (all rated sharp by the user; reported only, not used for any choice; levels from the provisional coefficients, fitted on unrated frames; the rated, out-of-fold levels are under [Evaluation](#evaluation)):

| Frame | Camera | YOLO | Hybrid |
|---|---|---|---|
| R52_7011 | sharp 0.986 | likely 0.698 | sharp 0.940 |
| R52_7017 | sharp 0.998 | unsure 0.372 | sharp 0.960 |
| R52_7033 | sharp 0.950 | likely 0.720 | sharp 0.845 |
| R52_7038 | unsure 0.493 | unsure 0.213 | likely 0.537 |
| R52_7304 | likely 0.599 | sharp 0.952 | sharp 0.881 |
| R52_7310 | sharp 0.890 | sharp 0.930 | sharp 0.828 |
| R52_7217 (field0925) | likely 0.732 | likely 0.523 | likely 0.599 |
| R52_6582 | nosubject | soft 0.027 | unsure 0.266 |

Camera passes 6 of the 7 frames where it finds a subject, YOLO 5 of 8, Hybrid 7 of 8. Against all tiles without rejection (its own pseudo-label fit), rejection raised Camera's R52_7038 from 0.393 to 0.493 and R52_7304 from 0.488 to 0.599, and Hybrid's R52_7038 from 0.454 to 0.537; it lowered YOLO's R52_7017 from 0.617 to 0.372 and Hybrid's R52_7033 from 0.912 to 0.845.

### Speed

These measurements are of the removed analysis-pass sources (every frame of a folder). The selection with T measures only the frames of one burst, on demand; its cost has not been measured here.

Measured on the user's machine (Zen 5, Ryzen AI 7 PRO 350, 16 threads), `libsharp` version 3 on its AVX-512 path. Final configuration (2026-09-26: `m3` with rejection, Hybrid `h2`, detector `s2` in fast mode, ncnn fp16 on the GPU), small samples:

- One process, 50 frames of the subject test set, median / p90 per frame: Camera 170.8 / 392.5 ms alone (172.4 / 380.2 ms in the run of all three); YOLO 529.9 / 1442.3 ms; Hybrid 200.5 / 864.8 ms on top of YOLO (it reuses the Camera finder's result); the call for all three sources 895.9 / 2750.5 ms of wall time. The Subject-mode features with rejection (exclusion mask and library call, grey decode excluded) take Camera 13.3 / 30.6 ms, YOLO 28.2 / 100.1 ms, Hybrid 20.9 / 63.7 ms per subject.
- Viewer at `-j 14` on a scratch folder of 96 park1 frames (fresh state, detector pool 8 workers sharing one GPU session): box analysis 93.6 frames/s, Camera 14.3 frames/s (70 ms of wall time per frame), YOLO + Hybrid 4.5 frames/s (223 ms per frame); all passes done 29.2 s after the folder opened (3.3 frames/s overall).

Earlier measurements (before `m3`, `h2` and `s2`):

- One process, 12 frames, median / p90 per frame: Camera 117.6 / 172.7 ms; YOLO 399.4 / 494.6 ms (fp16 GPU detector plus `measure_subject` in Python); Hybrid 136.6 / 166.0 ms on top of YOLO.
- Viewer at `-j 14` (Camera pool 28 workers, detector pool 8 workers sharing one GPU session), 48 frames: Camera 12.4 frames/s (about 81 ms of wall time per frame), YOLO + Hybrid 3.2 frames/s (about 312 ms per frame). Per frame under that contention: Camera 1057 ms, YOLO 1380 ms, Hybrid 650 ms (medians).
- Viewer at `-j 2` (Camera pool 4 workers, no detector), 12 frames: Camera 204.8 ms median, 316.5 ms p90 per frame.
- Occluder rejection (one process, 105 frames of the features file, all three sources, grey decode excluded, Zen 5 laptop): the Subject-mode features take 20.0 ms median (95.9 ms p90) per frame without rejection and 43.4 ms median (203.0 ms p90) with it, including the exclusion mask in Python (2.1 ms median per source). Per source: Camera 5.8 to 10.6 ms, YOLO 9.4 to 22.4 ms, Hybrid 6.8 to 17.3 ms. In the library the extended call takes 14.4 ms median per subject against 7.4 ms for the plain call (0.56 Mpx median region).
- The seeded finder alone took 28.0 ms median (60.9 ms p95, 168.8 ms max) in a separate library benchmark during the code review. The rest of Camera's time goes to the region decode, the mask handling in Python and the AF-box-mode subject features; it has not been broken down further.

## AF+Subject mode

Algorithm map name: Mode Combiner ([ALGORITHMS.md](ALGORITHMS.md)).

**History: the rules below describe a removed mode and apply to nothing the viewer shows today.** The viewer page no longer offers this mode (removed on 2026-09-27: it did not work well in use). `cppmodel.combine` still computes the levels, so older rows stay readable; the page and the library view use only the AF-box and Subject levels. The `part.<level>` case went with the parts stage (removed on 2026-09-28), and the Camera and Hybrid levels with those sources.

The AF+Subject mode (`cppmodel.combine`, levels `mix.<source>`) gives one level per source from measurements the other two modes already have. There is no new image measurement for it:

- the AF box alone: `cppmodel.box_level(r)`, the contrast model on the `lib_*` features, without the subject stage of `classify_row`;
- the whole subject: `classify_subject(r, source)`, the Subject level;
- the AF-box mode's level with the subject stage: `classify_row(r, source)`, used only as the fallback of the on-subject case;
- where the AF box sits on the subject: `box_on_subject(r, source)` is true when `<prefix>cov` (share of the AF box on the mask) is at least `ON_COV` = 0.25, or, when there is no mask, when `<prefix>off` (centre offset over the AF-box size) is at most `ON_OFF` = 0.5.

A level passes when it is *sharp* or *likely* and fails when it is *unsure* or *wrongpart*; *nodata*, *nosubject* and *noedge* cannot tell. The rule table (case names as stored in `c_mix.<source>` and in `levels['mix.<source>'][4]`):

| Case | When | Level |
|---|---|---|
| `agree` | Box and subject both pass or both fail | Pass: *sharp* if both are *sharp*, else *likely*. Fail: *unsure*. p is the mean of the two, moved into the level's range. |
| `lag` | Box fails, subject passes, box off the subject | The subject's level and p. |
| `onsub` | Box and subject disagree, box on the subject (or its position unknown) | The AF-box mode's level and p (`classify_row`); without it, *unsure* (box fails) or *likely* (box passes). |
| `offsub` | Box passes, subject fails, box off the subject | *wrongpart*, with the subject's p. |
| `nosub` | Subject cannot tell (no subject, no edge, not computed) | The box level. |
| `nobox` | Box cannot tell, subject can | The subject level. |
| `none` | Neither can tell | The box level (*nodata* or *noedge*). |

In the viewer the box input is `box_level` on cpp rows. Older rows without library features use the AF-box mode's level of the source.

**Evaluation (2026-09-27, in sample).** 219 frames rated by the user in park1 and field0925 (73 sharp, 62 wrong part), with the features of `subject_mode/features.csv` and the `m3` Subject features. The pass verdict counts as right when it matches a *sharp* rating:

| Source | AF-box mode | Box alone | Subject (AF-box level where the subject cannot tell) | AF+Subject |
|---|---|---|---|---|
| Camera | 0.795 | 0.813 | 0.795 | 0.831 |
| YOLO | 0.849 | 0.813 | 0.813 | 0.863 |
| Hybrid | 0.854 | 0.813 | 0.831 | 0.868 |

The `agree` case covers 156 to 161 frames and is right on 0.89 to 0.90 of them. The on-subject disagreements (42 to 44 frames) are the hard part. Falling back to the box alone there was right on only 0.47 to 0.55 of them, about what calling every frame a fail gives (0.43 to 0.52). The AF-box mode's level was right on 0.61 (Camera), 0.76 (YOLO) and 0.74 (Hybrid), so `onsub` uses it. The subject stage's coefficients (`P_COEF_SRC`) and the Subject coefficients were fitted on the same frames, so these numbers are optimistic. `ON_COV` and `ON_OFF` are not fitted (`MIX_PROVISIONAL = True`).

## Known limitations

- **Motion blur is not separated from defocus** by name. A motion-blurred bird usually lands in *unsure*. The bird model's interior blur, which needs the detector's subject columns (rows from before `CACHE_V` `f11`), kept motion-blurred birds out of the passing levels (0 of 19 rated motion frames pass, leave-one-burst-out), but the level said *unsure* or *wrongpart*, not motion.
- **The box is the camera's box.** The AF-box mode rates whatever is inside the AF box. If the box lags the bird or sits beside it, the model rates the background inside the box. That is the *wrong part* case below. When that background has no crisp edge (clear sky) and the bird mask does not reach the box, the level is *no edge* (fa4c), not the bird's level. The Subject mode rates the subject you select with T wherever it is, at lower accuracy on the rated frames; see [Subject mode and subject sources](#subject-mode-and-subject-sources).
- **The outline rule needs visible outline edges.** It fires only when at least 50 major-edge points survive and their median blur is at least 3 px. When crisp grass supplies most of the major edges in the box, the median is the grass's blur, not the bird's.
- **No data for small boxes.** A box under 128 px in either direction gives no `hf_snr` and therefore *no data*.
- **Featureless plumage** can give *no edge* on a sharp bird.
- **Fitted on one session.** The ground truth is park1 frames from one camera and one lens. Other lenses, picture styles and light may shift the calibration; the viewer ratings and `refit.py` are the way to check.
- **The measurement stops at the AF box.** The library decodes the box plus a 32 px margin, but the margin is only filter support: the blurs and the noise blocks use the whole region, while the tiles, the edge steepness, `hf_snr`, the outline points and the texture are measured inside the box. A subject that reaches past the box is rated on the part inside it. Whether a wider ring helps is an open question, paused for now. The planned test: rerun the library on the rated frames with the measured area grown by 0, 32, 64 and 128 px, refit, and compare leave-one-burst-out AUC with a paired burst bootstrap. A wider ring also takes in more background, which could lower the score where the box sits tight on the subject.

### Example: R52_6469 (caught)

R52_6469 (park1 `100EOSR5`, ISO 12800) is a robin whose head is very soft, with one crisp grass blade across the AF box.

| Value | |
|---|---|
| `fa_tile75` | 0.329 |
| `fa_hf` | 1.068 |
| `p_sharp` | 0.870 (would be *sharp*) |
| `fa_ob` | 3.97 px from 60 points |
| Level | *wrongpart* |
| Rank in burst | 13 of 13 |

The outline rule catches it because the soft head outline supplies most of the major edges, so their median blur is high.

### Example: R52_7040 to R52_7049 (not caught)

R52_7040 to R52_7049 (park1 `100EOSR5`, ISO 4000) show a white wagtail walking in tall grass. The head box sits on grass blades in front of and around a soft head. You rated eight of these frames *wrong part sharp* (7040, 7041, 7042, 7043, 7045, 7046, 7047 and 7049). The model does not catch any of them:

| Frame | Burst | Level | `p_sharp` | `fa_ob` (px) | `fa_obn` | Rank |
|---|---|---|---|---|---|---|
| 7040 | 32 | unsure | 0.375 | 1.35 | 232 | 15 of 17 |
| 7041 | 32 | sharp | 0.889 | 0.65 | 187 | 1 of 17 ★ |
| 7042 | 32 | unsure | 0.457 | 1.33 | 236 | 10 of 17 |
| 7043 | 32 | soft | 0.172 | 2.56 | 217 | 17 of 17 |
| 7044 | 32 | unsure | 0.427 | 1.06 | 177 | 13 of 17 |
| 7045 | 32 | likely | 0.513 | 1.53 | 142 | 8 of 17 |
| 7046 | 32 | likely | 0.558 | n/a | 4 | 5 of 17 |
| 7047 | 32 | sharp | 0.822 | n/a | 1 | 2 of 17 |
| 7048 | 33 | likely | 0.762 | 0.95 | 657 | 7 of 20 |
| 7049 | 33 | sharp | 0.932 | 0.85 | 466 | 1 of 20 ★ |

![R52_7041 at 100 %: crisp grass in the head box, soft wagtail head](img/r52_7041-100pct.png)

Why the rule misses them:

- In most frames the grass blades are the major step edges in the box, and they are sharp. The median outline blur is therefore 0.65 to 1.5 px, far below 3 px.
- In R52_7046 and R52_7047, too few edge points survive (4 and 1), so the rule cannot run at all.

The consequence is serious for culling: R52_7041 and R52_7049 are the ★ best frames of their bursts, although you rated both *wrong part sharp*. Before subject detection, the viewer had no way to tell that the sharp detail in the box was not the bird. These frames are the motivating cases for the subject-detection work described in the section above.
