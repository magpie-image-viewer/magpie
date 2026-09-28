# Focus model

The [Algorithm map](ALGORITHMS.md) lists every algorithm on this page under a two-word name (for example Absolute Focus for `focus_abs`, Detail Contrast for the `cpp` contrast model, Fusion Score for the merged model), with what feeds into what and the switches that turn each one off.

The viewer's focus rating is an absolute, noise-robust estimate of whether the bird in the AF box is sharp. It is implemented in `field/focus_abs.py` and called from `field/frame.py` (`analyse`) for every frame with a single subject box. The box model below is as of commit `05f1564` (`MODEL_V = 'fa2'`, `CACHE_V = 'f5'`). With the optional bird detector, the band is decided by the bird model `fa4` (`CACHE_V = 'f7'`); see [Bird model (fa4)](#bird-model-fa4). Rows of the `cpp` box backend (the C++ sharpness library) have their own features and model, in `field/cppmodel.py`; see [cpp box backend](#cpp-box-backend). A second rating mode, *Subject*, rates all of the subject wherever the AF box is, without the tiles that something else in focus crosses, from one of three subject sources (Camera, YOLO, Hybrid); see [Subject mode and subject sources](#subject-mode-and-subject-sources).

## Contents

- [Why an absolute model](#why-an-absolute-model)
- [Where the pixels come from](#where-the-pixels-come-from)
- [Features](#features)
- [p_sharp and bands](#p_sharp-and-bands)
- [Wrong part sharp: the outline-blur rule](#wrong-part-sharp-the-outline-blur-rule)
- [Noise handling](#noise-handling)
- [Fitting and refitting](#fitting-and-refitting)
- [Versions and rollout](#versions-and-rollout)
- [Subject detection (AF-box lag / wrong part sharp)](#subject-detection-af-box-lag--wrong-part-sharp)
- [Bird model (fa4)](#bird-model-fa4)
- [cpp box backend](#cpp-box-backend)
- [Merged model (JPEG + RAW)](#merged-model-jpeg--raw)
- [Subject mode and subject sources](#subject-mode-and-subject-sources)
- [AF+Subject mode](#afsubject-mode)
- [Subject parts (eye, head, upper body, body)](#subject-parts-eye-head-upper-body-body)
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

Algorithm map name: Absolute Focus (with `hf_snr` and the ISO term) ([ALGORITHMS.md](ALGORITHMS.md)).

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
2. Take the mean spectral power in the band 0.16 to 0.30 cycles per pixel (`HF_BAND`), averaged over the tiles.
3. Divide by the power that white noise of sigma `sn` would give through the same window.
4. `fa_hf` is the natural log of that ratio.

It measures fine detail that stands above the grain. The box must be at least 128 px in both directions and the noise must be measurable, otherwise `fa_hf` is NaN and the frame gets *no data*.

### ISO term

Grain lowers `hf_snr` even on sharp frames. Without a correction, sharp frames at high ISO sank into the middle bands. The model therefore adds `log2(ISO / 1600)`. The docstring of `focus_abs.py` notes that this term only recalibrates: the ranking within one ISO is unchanged.

## p_sharp and bands

```
p_sharp = 1 / (1 + exp(-(B0 + B_TILE * tile75 + B_HF * hf_snr + B_ISO * log2(ISO / 1600))))
```

Coefficients (`field/focus_abs.py`, raw feature scale):

| Constant | Value |
|---|---|
| `B0` | -6.2068 |
| `B_TILE` | 19.9578 |
| `B_HF` | 0.6478 |
| `B_ISO` | 0.2835 |

`p_sharp` is NaN if `tile75` or `hf_snr` is not finite or the ISO is missing.

Bands (`BANDS`, `band`, `classify`):

| Band | Rule | Share you rated sharp (out of fold) |
|---|---|---|
| `sharp` | `p ≥ 0.80` | 89 % (85 to 96 % in every ISO band) |
| `likely` | `0.50 ≤ p < 0.80` | 68 % |
| `unsure` | `0.20 ≤ p < 0.50` | 40 % |
| `soft` | `p < 0.20` | 4 % |
| `noedge` | `fa_tiles == 0` and `fa_hf` finite | |
| `wrongpart` | a `sharp` or `likely` frame with `fa_obn ≥ 50` and `fa_ob ≥ 3.0` | |
| `nodata` | `p` is NaN for any other reason | |

The purity figures come from 250 frames of the two anchor rounds; see [Fitting and refitting](#fitting-and-refitting). `classify` checks `noedge` first, then the band, then the wrong-part rule.

`field/burst.py` (`analyse`) then sets the frame's `band`. It is `lost` for frames without a single subject box, the `focus_abs` band otherwise, and `nodata` where the band is missing (for example, rows from an older cache without the features).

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

`classify` turns a *sharp* or *likely* frame into *wrongpart* when `fa_obn ≥ 50` and `fa_ob ≥ 3.0` px (`OB_SOFT`). The rule never lowers `p_sharp`. It changes only the band. In the best-of-burst ranking, a *wrongpart* frame ranks below every other frame (`Store.score`).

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

The model was fitted on the user's own blind ratings of park1 frames, in two anchor rounds (`$R52_RAWS/park1-work/anchor/`):

- Round 1 asked about the head.
- Round 2 asked "is the bird inside the AF box in focus, any part counts".

`analysis-scripts/park1-work/anchor/fit_focus_abs.py` recomputes the features with `focus_abs.measure`, so the fit matches the code that runs in the viewer. It fits the three-feature logistic on 250 rated frames, with sharp against slightly soft, soft or motion ("no bird" and "can't tell" are left out). It writes `focus_abs_rated.csv` with the features and the out-of-fold `p`.

The user's ratings are the only human ground truth. The research documents also report ratings from blind raters (stages R, S, Q and T in `notes/FIELD-SHARPNESS-GT.md` and related files). Those raters are Claude agents: their ratings are agent ratings, not human ones, and they were not used to fit this model.

The band thresholds and the outline-blur constants were chosen by hand from the out-of-fold results. The fit estimates only the four coefficients.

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
  - the crosstab of band against your rating (its focus class), and for v2 rows the crosstab of grade against tags;
  - the AUC overall, for blind (`shown = 0`) and shown ratings, and by ISO;
  - the *wrongpart* band against your ratings, and the frames you rated *wrong part*;
  - the worst disagreements;
  - the [sharp-detail samples](#sharp-detail-samples) summary.
- **Part 2** refits the same three-feature logistic on the anchor ratings plus the viewer ratings. A viewer rating replaces an anchor rating of the same file. Negatives are the classes *slight*, *soft*, *verysoft*, *motion* and *wrongpart*; *nosubject* (v1 *no bird*) is left out. The fit is a ridge-penalised logistic regression by Newton steps (penalty `1e-2`). The script prints:
  - out-of-fold AUC from 10-fold cross-validation repeated 20 times;
  - the share rated sharp per out-of-fold band;
  - a line `B0, B_TILE, B_HF, B_ISO = ...`.

- **Part 3** checks the bird model (fa4) and prints the refitted `P_COEF` table; see [Bird model (fa4)](#bird-model-fa4). It needs the subject features of the rated frames: from `--subject` (default `park1_subject_f7.csv` in `$R52_RAWS/park1-work/focus_abs/` when it exists, else `park1_subject.csv`), else from the subject snapshot the viewer stored with the rating (used only when it has a detector result and the fa4 edge fit `fa_s_bf25`, or too few outline points for the fit to apply), else computed from the raws when the script runs under a Python with the detector. A `P_COEF` submodel with fewer than 8 frames (`MIN_FIT`) or only one class is not fitted; its line prints as a comment, `# key: too few frames to fit, keep the current entry`. With no usable frame at all, part 3 prints why and stops.

  Until 2026-09-26, part 3 crashed with `numpy.linalg.LinAlgError: Singular matrix` under the system Python. The default subject CSV was `park1_subject.csv`, which predates fa4 and has no `fa_s_bf25`, so every frame was dropped. Without the detector, no rated frame had subject features either, and the Newton step of the ridge logistic then ran on zero rows: the intercept has no penalty, so its diagonal of the Hessian was 0. The f7 default, the rating snapshots and the `MIN_FIT` guard fix it; with the f7 CSV the output is unchanged.

`refit.py` does not edit `focus_abs.py`. Its docstring warns that viewer ratings are not a random sample: frames picked because the band looked wrong improve the fit where it fails, but skew the band purity figures.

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
| `iso`, `shown`, `band`, `fa_p` | ISO, whether the scores were visible while rating, the band and `p_sharp` at rating time. |
| `bs_limits`, `bs_sharp_eff`, `bs_airy_px`, `bs_pitch_um`, `bs_fl`, `bs_fnum` | The blur-scale numbers recorded with the rating: grade limits in px, the effective Sharp limit, the Airy disc diameter, the pixel pitch, focal length and f-number (empty for v1 rows). |
| `t` | Time of the rating. |

## Versions and rollout

Two version strings control what is recomputed:

| Constant | File | Bump when | Effect |
|---|---|---|---|
| `MODEL_V` | `field/focus_abs.py` | The coefficients or bands change, including the band thresholds and the wrong-part constants. | Stored with each new viewer rating, so ratings can be split by the model that was shown. Nothing is recomputed. |
| `CACHE_V` | `af_field.py` | A feature changes, or a new column must be computed from pixels. | Every cache key changes, so every frame is analysed again. |

Rows are rescored on load. `Store.score` calls `rescore`, which recomputes `fa_p` and the band from the stored `fa_tile75`, `fa_tiles`, `fa_hf`, `fa_ob`, `fa_obn` and `iso`, plus the subject features `fa_s_bb`, `fa_s_bbn`, `fa_s_cov`, `fa_s_ob25`, `fa_s_bf25` and `fa_s_conf`, with the current constants, each time a folder's analysis is built. A change of coefficients, thresholds or `OB_SOFT`/`OB_MIN_N` therefore needs only a server restart, not a re-analysis. A change inside `tile75`, `hf_snr`, `noise_sigma` or `outline_blur` needs a `CACHE_V` bump.

To roll out a refit:

1. Run `refit.py` and check Part 2.
2. Paste the printed coefficient line into `field/focus_abs.py`.
3. Bump `MODEL_V` (for example `fa2` to `fa3`).
4. Update the purity comment next to `BANDS` and the docstring figures if they changed.
5. Restart the viewer. Every folder is rescored on its first load.

See [DEVELOPMENT.md](DEVELOPMENT.md#cache_v-and-model_v) for the full rules.

## Subject detection (AF-box lag / wrong part sharp)

Algorithm map names: Subject Detector, Subject Veto ([ALGORITHMS.md](ALGORITHMS.md)).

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
- A *sharp* or *likely* box band becomes **wrongpart** when the bird's boundary blur `fa_s_bb` ≥ 1.7 px (`S_SOFT`): the box is crisp, the bird beside it is soft. The exception is a box that lies at least 90 % on the bird (`fa_s_cov` ≥ 0.9, `S_COV`), because then the crisp box content *is* the bird.
- Any other band except *nodata* is promoted to **likely** when `fa_s_bb` ≤ 1.5 px (`S_SHARP`): the same bird is crisp a short distance from the box, so the frame passes.
- Without the detector, without a bird or without enough boundary points, the band is the box-only band.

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

**Speed.** The detector adds about 0.46–0.6 s per frame on CPU at `-j 8` with `R52_ORT_THREADS=2`, about 55–60 min for the 6879 park1 frames. That is too slow; the detector is being profiled and optimised.

**Backfill.** Folders analysed before `f6` have no subject features (for `f7` see [Bird model (fa4)](#bird-model-fa4)). `analysis-scripts/park1-work/focus_abs/subject_park1.py` backfills them with the detector venv (resumable, writes `park1_subject.csv`), and `migrate_cache_f6.py` merges the result into the viewer cache after backing it up. Run both before starting the viewer on code with `CACHE_V` `f6`, or the viewer analyses every frame again.

## Bird model (fa4)

Algorithm map names: Absolute Focus (the `fa4` stage), Subject Veto ([ALGORITHMS.md](ALGORITHMS.md)).

`MODEL_V` `fa4` with `CACHE_V` `f7` replaces the fa3 threshold rule with one small logistic model on the bird's own pixels. Without the detector nothing changes: the band is the box-only band, bit for bit.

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

**Bands.**
- With a bird boundary, `p_bird` alone decides: ≥ 0.8 *sharp*, ≥ 0.5 *likely*.
- Below 0.5, a *sharp*/*likely* box becomes *wrongpart*: the box reads crisp, but the bird does not. Any other box takes `band(p_bird)`, which is *unsure* or *soft*.
- The viewer shows `p_bird` as p in that case.
- **No-bird cap.** When the detector ran and found no bird near the box (`fa_s_conf` = 0), a *sharp*/*likely* box is capped at *unsure*. On the first 217 ratings every such pass was a hidden or missed bird: all 73 frames rated sharp had a detection, and 16 frames rated wrong part had none. The 31-frame check (below) weakened this: of 6 capped frames, 3 the user rated "no bird" and 3 sharp (R52_0732 in park1, R52_4757 and 6742 in field0925), so *unsure* is the honest band there, not a fail.
- A bird with fewer than 50 boundary points keeps the box band.
- **Box off the bird (fa4c).** When the AF box has no measurement of its own (*no edge* or *no data*: no crisp edge, so no box p) and the bird mask covers none of it (`fa_s_cov` = 0, `focus_abs.BOX_OFF_COV`), the subject stage is skipped and the box keeps *no edge* / *no data*. Before fa4c, `p_bird`'s no-box-p submodel gave such a box the band of a bird elsewhere in the frame, so a frozen AF box on empty sky next to a sharp bird read *sharp* (field0925 R52_4283 and R52_4284). The Subject mode and the AF+Subject mode (case `nobox`) still rate that bird. A missing `fa_s_cov` (no mask) keeps the old behaviour. The same rule applies to the Camera and Hybrid sources with their own cover share. On field0925 (3,714 frames) the rule moves 271 frames to *no edge* in the YOLO AF-box mode (23 were *sharp*, 202 *likely*, 25 *unsure*, 21 *soft*); on the 1,411 rated park1 frames it changes one Hybrid band (a frame the user rated "no bird"). See `notes/AFBOX-FALSESHARP.md`.

**Validation** on the user's 217 viewer ratings (218 minus one "no bird"; `refit.py` part 3). All of them were rated with the bands shown, so some anchoring on the band is possible. Leave-one-burst-out (LOBO) fits every weight and threshold without the held-out burst; there are 22 bursts, taken from the frame cache and keyed by full path.

| model | accuracy | AUC | sharp pass (of 73) | slight pass (of 45) | soft pass (of 19) | motion pass (of 19) | wrongpart pass (of 61) | sharp flagged |
|---|---|---|---|---|---|---|---|---|
| always not sharp | 0.664 | 0.500 | 0 | 0 | 0 | 0 | 0 | 73 |
| box only (fa2) | 0.682 | 0.743 | 58 | 15 | 2 | 3 | 34 | 15 |
| fa3 rule, in-sample | 0.760 | 0.782 | 57 | 11 | 0 | 8 | 17 | 16 |
| fa3 rule, LOBO thresholds | 0.742 | 0.782 | 47 | 10 | 0 | 3 | 17 | 26 |
| fa4, in-sample | 0.857 | 0.870 | 60 | 9 | 0 | 0 | 9 | 13 |
| **fa4, LOBO** | **0.843** | **0.900** | 60 | 11 | 0 | 0 | 10 | 13 |

AUC is over band order, with p breaking ties. The fa3 LOBO figure was 0.724 in the fa3 notes. That run grouped the 42 rating rows without a burst number into one burst; bursts now come from the cache.

The two tests below were run on the median-fill draft (LOBO 0.839). The submodels change one frame, R52_6605, which fa4 now gets right.

- **Paired test against fa3 (in-sample).** fa4 LOBO is right on 26 frames that fa3 gets wrong, and wrong on 9 that fa3 gets right. The burst-bootstrap 95 % interval of the accuracy gain is +0.013 to +0.166.
- **The edge fit's own contribution.** Against the same model with `fa_s_bb`, accuracy is 0.839 vs 0.820 (8 frames better, 4 worse). The interval is −0.014 to +0.054, so this part is not proven.
- **Reference frames.** Of the first 23 wrong-part frames, the box agrees with the user on 5, fa3 on 15 and fa4 LOBO on 19. On burst R52_7040–7053 the counts are 3, 4 and 6 of 11. Of the missed-sharp frames R52_6490, 6559, 6582 and 6605, fa4 LOBO gets 6490 and 6605 right. R52_6605 lands only just over the line (p_bird 0.55).
- **Selection optimism.** The three-feature form was chosen after looking at single-feature AUCs and a LOBO search over 170 feature combinations (the best reached 0.848). Repeating that selection inside each fold (nested) gives only 0.756. The fixed model's 0.843 is therefore optimistic by an unknown amount. Blind ratings (H hides the bands) are the honest test.

**Where fa4 still fails** (34 LOBO disagreements):
- **Rated sharp, not passed (13).** Six are dark flying crows at ISO 8000 (R52_6552, 6553, 6557, 6559, 6560, 6582): black wings give few clean steps. Four are wagtails in grass (7008, 7017, 7038, 7039): grass hides the outline. The others are 6773, 7304 and 7363. An ISO term does not help (LOBO 0.834).
- **Rated slightly soft, passed (11).** Slight defocus of about 1 px sits inside the sharp range of every measure here.
- **Rated wrong part, passed (10).**
  - Two are detector faults: R52_6572 is a bark false positive at confidence 0.24, and 7046 has a mask on grass with too few boundary points.
  - Eight have a good mask whose outline reads sharp (6496, 6550, 6551, 7026, 7049, 7051–7053). Possibly the user's "wrong part" is about the head, while the body outline is crisp; this has not been checked.

**fa4b refit and the 31-frame check (2026-09-25).** The user rated 31 frames picked where fa4 was least certain (p_bird near 0.5, fa3 and fa4 disagreeing, or the no-bird cap), 17 from field0925 and 14 from park1, from a copy folder (`r52/rate_fa4` on the second SSD; `rate_fa4_map.csv` maps the copies back to the originals). The bands were shown while rating (shown = 1), so these are not blind. Result: 18 sharp, 7 slightly soft, 6 no bird.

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

LOBO on the 25 hard frames rises to 16 of 25 (0.64) once they are in the fit. The overall LOBO figure fell from 0.843 to 0.818 with the new frames, which is closer to the nested estimate (0.756) than the first figure was. Inputs and output: `focus_acc/ratings_mapped.csv`, `focus_acc/rated_subject.csv` on the first SSD.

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
2. Run `analysis-scripts/park1-work/focus_abs/migrate_cache_f7.py --csv park1_subject_f7.csv`. It moves f5 or f6 rows to f7, takes the subject features from the CSV by full path and recomputes the band. It backs the cache up to the SSD first.

Without `--csv`, the migration is instant. f6 rows then keep their features with `fa_s_bf25` NaN and use the `fa_s_bb` fallback, and f5 rows stay box-only. On a copy of the park1 cache, every one of the 6670 detector-not-run single-box rows kept its band and p exactly, and `af_viewer.rescore` reproduced every stored single-box band.


## cpp box backend

Algorithm map names: Detail Contrast, Texture Fallback ([ALGORITHMS.md](ALGORITHMS.md)).

The `cpp` box backend (`field/boxbackend.py`, [ARCHITECTURE.md](ARCHITECTURE.md#box-backend)) measures the AF box with the C++ sharpness library `libsharp` (repository `r52-sharplib`, library version 3: grain cap, texture fallback, 16 tile grids). Its rows keep the library's features under the prefix `lib_` and are rated by `field/cppmodel.py`, not by `focus_abs.p_sharp`.

**Box only: the library's contrast model.** `cppmodel.classify` is the library's default model (`SHARP_MODEL_CONTRAST`, `model_default` in `src/sharp.cpp`), repeated in float32 in the library's order of operations:

    p = logistic(-0.76648 + 122.11794 * es_c50 - 127.61960 * es_n50 - 0.81939 * ob_q25)

with `-0.96942` in place of the outline term when `ob_q25` was not measured, and no ISO term.

- `es_c50` is the noise-corrected steepness of the edges that are coherent at the fine scale (fine detail), `es_n50` the same for edges coherent at the coarse scale (outlines). Their weights are almost exactly opposite, so p reads how much steeper the fine detail is than the outlines. Both are noise-corrected, which is why no ISO term is needed. `ob_q25` is the 25th percentile of the outline blur σ.
- Bands, as in the library: p ≥ 0.8 *sharp*, ≥ 0.5 *likely*, ≥ 0.2 *unsure*, else *soft*. *noedge* when no tile qualified for `es_c` (`tiles_c` 0) while the noise-corrected energy `hf_n` is known; but when such a box holds texture above the grain (`tx_ok`), p is the library's texture score `p_tex` and the band follows it (the texture fallback; `SHARP_TEX=0` turns it off in the library and in `cppmodel`). *wrongpart* when a *sharp* or *likely* box has at least 22 outline points with a median outline blur (`ob_med`) of at least 3 px. *nodata* without `es_c50` or `es_n50` (for example a box under 32 px).
- On the 837 frames of the evaluation manifest, the band from `cppmodel.classify` equals the library's own band on every frame, and p is bit-identical on all 836 measured frames with library version 3 (the check allows 2 float32 ulp, because Python's `exp` and the C library's `expf` may round differently); `analysis-scripts/viewer/cpp_equiv.py`.

**With the detector.** `cppmodel.classify_row` applies the subject stage of `focus_abs.classify` on top of the contrast band:

- When the subject has at least 50 boundary points (`fa_s_bbn`), `focus_abs.p_bird` decides, with the shipped `P_COEF`, fed with the fa2 box p computed from the `fa_*` columns that the cpp row maps from the library's version-1 features (`fa_tile75 = es_q75`, `fa_hf = 1.5 hf_snr + 0.75`, and so on; `cppmodel.legacy_fa`). p_bird ≥ 0.5 gives its band. p_bird < 0.5 turns a passing contrast band into *wrongpart*, and otherwise gives p_bird's band.
- Without a subject near the box (`fa_s_conf` 0), a passing contrast band is capped at *unsure*.
- Otherwise the contrast band stands.

**Why this combination.** Evaluated out of fold on the 249 frames the user rated (91 sharp; 53 bursts), leave one burst out, pass = *sharp* or *likely* against the rating *sharp*, 95 % intervals from 2000 burst-cluster bootstrap draws; the ratings of Claude agent raters were not used. `analysis-scripts/focus_abs/cpp_model.py` computes the table from the manifest (`r52-sharplib` `tools/make_manifest.py`), the library's features and the detector CSV. The all-fail classifier scores 0.635.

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
| detector | **fa4 on the library's version-1 features, contrast band as box band, refit per fold** | **0.811 [0.744, 0.863]** | 0.879 | 0.798 | 0.369 |
| detector | the same with the shipped `P_COEF` (in sample) | 0.831 [0.771, 0.877] | 0.900 | 0.823 | 0.382 |

- Box only, the contrast model refit per fold beats the fa2 refit by +0.052 [-0.007, +0.102] (paired, same folds). The shipped coefficients were fitted on the same 249 frames, after about 14 specifications were tried on them (library README), so only the refit-per-fold row is an honest estimate, and its gain over fa2 is not proven.
- The contrast model is conservative: it passes 26.5 % of the rated frames against a sharp share of 36.5 %, and its balanced accuracy (0.698) is below that of the fa2 structure on the library features (0.748). Frames it misses usually land in *unsure*.
- With the detector, feeding p_bird the contrast p costs 0.024 [-0.062, +0.014] against fa4; feeding it the fa2 p of the mapped `fa_*` columns and keeping the contrast band as the box band matches fa4 (+0.000 [-0.024, +0.023]). That is what `classify_row` does. `P_COEF` is reused as shipped, not refitted on the library features.
- Without the 7 *no subject* ratings (as `refit.py` part 3 leaves them out), the out-of-fold accuracies are 0.748 (contrast, box only) and 0.806 (chosen detector combination, and fa4).

**Refitting.** `analysis-scripts/focus_abs/cpp_model.py` also prints the contrast model refit on all rated frames (it reproduces `cppmodel.DEFAULT` to five digits) and p_bird refits on the library features. To change the model, edit `cppmodel.CPP_MODEL` (and bump `cppmodel.MODEL_V`); cached cpp rows are rescored from their stored `lib_*` features on the next start, like a `focus_abs` refit.

### Reading the library view

The viewer's library view (V; [USER-GUIDE.md](USER-GUIDE.md#the-library-view)) shows, for the current frame, the pixels behind the contrast model's features. The server reruns the library's measurement with its debug call (`sharp_measure_debug_u8`) on the same pixels as the stored row, so the view's features equal the stored `lib_*` values (64 of 64 single-box park1 frames, `analysis-scripts/viewer/libview_equiv.py`). How to read it:

- **The headline is the merged model.** The *P(sharp)* pill and the *Fusion Score · merged model* section show the merged model ([below](#merged-model-jpeg--raw)); the library's own score follows as *Detail Contrast · library score (secondary)*. The rest of this list reads the library's features.
- **Start with the terms.** *Library score* lists each term. The `es_c50` and `es_n50` terms are large and nearly cancel, so the score depends on the difference: each 0.01 that `es_c50` gains over `es_n50` adds about 1 to `z`. The outline term is small (−0.78 per px of `ob_q25`). The *pass line* is the `es_c50` at which `p` would reach 0.5 with the other terms unchanged, so the distance to it shows how close the frame is to *likely*.
- **Fine against Outline.** Switch between *Fine* and *Outline* and compare the tile labels. Defocus lowers the steepness of fine detail more than that of major outlines. A sharp frame has fine-detail tiles steeper than its outline tiles; in a soft frame the two are close, or the outlines are steeper.
- **Which tiles count.** A tile counts only with at least 400 gated edge pixels and at least 40 in its top 10 %; dashed tiles with a cross do not count. Flat areas therefore do not lower the score. Each grid's value is the median of its counting tiles, and the 16 grids (every pair of x and y shifts 0, 40, 80, 120 px) are averaged, so a few steep tiles cannot pass a frame: more than half of the counting tiles must be steep. The tooltip of each cell of *Edge steepness* shows how many tiles count in that grid.
- **Where the steepness comes from.** The bright pixels of the *Edges* layer are the top 10 % of each tile, the pixels that the tile value is computed from. When they sit on the subject's fine detail, the score measures the subject. When they sit on an out-of-focus background inside the box, those tiles pull the median down; when they sit on a sharp outline against a plain area, the *Outline* measure goes up too. Both cases explain scores that disagree with the subject's sharpness.
- **Outline points.** The *Points* layer colours each outline point by its blur σ. `ob_q25` and `ob_med` are weighted quantiles over the coloured (passing) points. Many orange to pink points on the major outlines while the fine detail is steep elsewhere is the pattern the wrong-part rule catches (at least 22 passing points with a median of at least 3 px).
- **Noise.** Both steepness features are noise-corrected with the measured noise σ, the median over the flattest quarter of 16 px blocks (*Noise blocks*). The *Noise* section compares it with the grain reference of the noise model. When a box has few flat areas, the blocks can land on fine texture and the measured σ comes out above the reference; check where the blocks are before trusting a low score from a textured, flat-free box.

With scores hidden (H) the view leaves out the decision (terms, `p`, band), but the layers and the other sections still show the measurements.

## Merged model (JPEG + RAW)

Algorithm map names: Fusion Score, RAW Detail (the RAW features) ([ALGORITHMS.md](ALGORITHMS.md)).

`field/merged.py` (`MODEL_V` `merged2`) gives the probability that the AF box is sharp from seven features: the five JPEG features of the frame (`fa_p`, the library p of the AF box; `es`, the burst focus score of `field/burst.py`; `fa_tile75`, `fa_hf`, `fa_ob`) and two fine-detail features of the Bayer mosaic (`lum_r2post`, `lum_z2_log10`, `field/rawfeat.py`, computed by `field/rawfeat_cpp.py` through the C++ library when it has the export, else numpy). It is a logistic regression with an ISO interaction, `L = log2(ISO / 1600)`:

    logit = w0 + sum_i w_i z_i + sum_i w'_i z_i L + w_L L,   z_i = clip((x_i - mu_i) / sd_i, -6, 6)

A missing feature takes the training median. Fit: L2 logistic (lambda 5 on the standardised weights) on 854 human-labelled frames in 47 bursts, ISO 400 to 12800. Leave-one-burst-out AUC 0.911 (bootstrap over bursts 0.877 to 0.937), +0.112 over the JPEG-only model; within-burst pair accuracy 0.934.

**Fallback J5.** Below ISO 1600 the labelled set holds no soft frames (50 frames in 4 bursts, all sharp), so the RAW gain is untested there, and the model falls back to J5: the same five JPEG features, no ISO term (leave-one-burst-out AUC 0.797). J5 is also used when the ISO is unknown, when the noise gate is off (below), and when neither RAW feature is available (not a CR3, no RAW decoder, an AF box too small for the RAW window, a sensor whose optical-black strip is not where the R5 Mark II has it). `mg_why` gives the reason for every J5 frame.

**In the analysis pass.** Since `MODEL_V` `merged2` the merged P(sharp) is the score of the AF-box mode for `cpp` rows. The worker (`boxbackend.analyse`, `field/rawgate.py` `add_to_row`) evaluates the noise gate for each single-box frame and, when it is on, decodes the AF box's sensor window plus the optical-black strip with crxfast (one thread per worker, `R52_RAW_THREADS`) and computes the two RAW features. The row stores `lum_r2post`, `lum_z2_log10`, `raw_gate` (`on`, `off` or `fail`), `raw_why`, `raw_dec`, `raw_ms` and `raw_gv` (the gate version, `rawgate.GATE_V`). After the burst pass (`es` is known), `rawgate.score_frames` computes `mg_p`, `mg_model` (`main` or `J5`) and `mg_why`, and `cppmodel.classify_row` uses `mg_p` as `fa_p` and cuts it with the merged bands below. The subject stage keeps its veto: a passing band becomes *wrongpart* when `p_bird` is below 0.5, and a frame without subject confidence is capped as before. *noedge* and *nodata* still come from the library's own band. Rows of the other box backends keep `focus_abs` (`fa4`) and have no merged p; `mg_why` says so. `af_field.py` applies the same step (`rescore_merged`), so its `frames.csv` and the viewer agree.

**In the library view.** The library view shows the same merged P(sharp) ([USER-GUIDE.md](USER-GUIDE.md#the-library-view)), in both the JPEG and RAW decodes. It uses the RAW features stored by the analysis pass; for a row without them (another backend) it applies the gate and computes them on demand. For `cpp` rows its p equals the stored `mg_p`. `fa_p` in the model is the box-only library p (`cppmodel.lib_band`), so the detector's subject score does not enter it. The on-demand path (`rawgate.features`: `rawcrop.info`, `rawfeat_cpp.box_window`, `rawcrop.sensor`) was checked against the offline path (rawpy decode, numpy `rawfeat.raw_features`, `merged.score`) on 20 frames: the model choice agrees on all 20, the largest difference in p is 2.9e-5, in `lum_z2_log10` 1.7e-4 (the 1 DN black-level difference between crxfast and rawpy).

### Merged model: noise gate

Algorithm map name: Noise Gate ([ALGORITHMS.md](ALGORITHMS.md)).

The RAW features cost a partial RAW decode (about 200 ms of CPU per decoded frame with one crxfast thread on a Zen 5 core, because the rows above the window must be entropy-decoded too), while the JPEG features come almost for free. Measured on 300 park1 frames in one process (197 with the gate on): 84 ms of CPU per frame without the RAW step, 218 ms with it. With 8 workers on a loaded machine (load 5 to 21), `af_field.py` on the 3,528 park1 frames ran at 46.6 and 29.6 files/s without the RAW step and 16.5 and 17.1 files/s with it, so the RAW step is now the largest cost of the analysis pass, about 2.5 to 3 times the rest. A 7,000-frame shoot takes about 7 minutes at 8 workers instead of about 2.5. The gate decides per frame whether the RAW features can help, from a noise score read before the RAW decode. It replaces the fixed ISO 1600 switch of `merged1`. `field/rawgate.py` calibrates the threshold per camera setting (Noise Anchor, below) and keeps a static rule per camera model (EXIF `Model`, `CAMERAS`) and a default for other cameras as the fallback.

Candidate scores (all available before the RAW decode):

| Score | Source | Extra cost |
|---|---|---|
| ISO | EXIF | none |
| `fa_sn`, the noise σ of the AF box in the JPEG | C++ library in the JPEG pass (`lib_noise_sigma`) | none, already measured |
| `rel_raw`, the expected relative RAW noise from ISO, exposure and the box's JPEG level | EXIF plus the JPEG box mean | none, but needs a per-camera noise model and tone curve |
| `iso_eq`, ISO × (reference pitch / pitch)² | EXIF and the sensor size | none |
| the RAW optical-black noise | RAW decode | the decode the gate is meant to save |

`fa_sn` was chosen: it measures the noise the JPEG features have to read through, whatever ISO, exposure, subject brightness or in-camera noise reduction produced it, and it costs nothing. `rel_raw` separated the gain better in windows (the gain rises at `rel_raw` about 0.075) but needs a calibrated noise model and tone curve per camera; it is a candidate for later.

Evaluation: 854 human-labelled frames in 47 bursts of one R5 Mark II body; leave-one-burst-out logits of the merged model and of J5 (`oof_5`), 1000 paired burst-bootstrap draws; `fa_sn` as the runtime computes it today. AUC pooled [95 % CI] and per ISO band (the band below 1600 holds no soft frame, so it has no AUC):

| Rule | RAW on (labelled frames) | AUC pooled | vs the ISO 1600 rule | AUC 1600-5000 | AUC ≥ 6400 | within-burst pairs |
|---|---|---|---|---|---|---|
| J5 everywhere | 0 | 0.798 [0.662, 0.906] | −0.112 [−0.244, −0.014] | 0.875 | 0.529 | 0.880 |
| ISO ≥ 1600 (`merged1`) | 0.941 | 0.910 [0.876, 0.937] | – | 0.911 | 0.875 | 0.934 |
| `fa_sn` ≥ 2.2 and ISO ≥ 1600 | 0.907 | 0.909 [0.875, 0.937] | −0.0006 [−0.0042, +0.0018] | 0.910 | 0.876 | 0.934 |
| **`fa_sn` ≥ 2.3 and ISO ≥ 1600** | 0.898 | 0.910 [0.875, 0.936] | −0.0003 [−0.0040, +0.0029] | 0.909 | 0.882 | 0.934 |
| `fa_sn` ≥ 2.4 and ISO ≥ 1600 | 0.884 | 0.909 [0.874, 0.936] | −0.0010 [−0.0047, +0.0029] | 0.908 | 0.884 | 0.931 |
| `fa_sn` ≥ 2.5 and ISO ≥ 1600 | 0.851 | 0.906 [0.872, 0.934] | −0.0039 [−0.0082, −0.0007] | 0.906 | 0.876 | 0.930 |
| `fa_sn` ≥ 2.6 and ISO ≥ 1600 | 0.800 | 0.906 [0.870, 0.934] | −0.0042 [−0.0102, +0.0005] | 0.906 | 0.876 | 0.933 |

The gain of the merged model over J5 as a function of `fa_sn` (windows of 200 frames sorted by `fa_sn`, AUC merged minus J5 [95 % CI]): −0.002 [−0.021, +0.020] on `fa_sn` 0.45 to 2.63, +0.008 [−0.020, +0.049] on 2.02 to 2.73, +0.037 [−0.002, +0.100] on 2.41 to 2.83, +0.047 [+0.007, +0.103] on 2.63 to 3.19, +0.099 [+0.029, +0.194] on 3.40 to 4.12 and +0.19 to +0.26 above 3.5. The crossover lies near `fa_sn` 2.4 to 2.6. The threshold 2.3 sits just below it: it scores the same as the ISO rule and is the highest threshold without a measurable loss (from 2.5 up the loss is significant). On the whole park1 shoot (3,261 single-box frames) the ISO rule decodes 0.91 of the frames, the gate 0.72 (39 of the gated frames are below ISO 1600 and stay J5 through the ISO floor).

The ISO floor stays: below ISO 1600 the model has no soft frames to learn from, so a frame there is J5 whatever its `fa_sn`. The floor is a limit of the model's support in nominal ISO (the model takes ISO as an input), not a noise level, so the calibration below does not move it.

**The threshold per camera setting (Noise Anchor, *proposed*).** `fa_sn` depends on the JPEG settings as well as on the body: the same R5 Mark II with the picture style Faithful (sharpness 0) shows about 0.63 times the JPEG noise of Fine Detail (sharpness 4) at the same ISO, so the static threshold of 2.3 would leave the RAW features off on most of its high-ISO frames (on one mixed folder, the RAW step ran on 0.48 of the Faithful frames). The RAW features themselves do not depend on the JPEG settings. When a folder is opened, `rawgate.calibrate` therefore gives each camera setting (EXIF `Model`, `HighISONoiseReduction`, `PictureStyle`, `Sharpness`) its own threshold, without labels:

1. It reads the headers of up to 192 CR3 files spread over the folder to find its camera settings and ISOs.
2. For each setting without an entry in the calibration file, it measures `fa_sn` (JPEG only, as the analysis pass does) on up to 24 single-box frames at ISO ≥ 1600, spread across ISO.
3. The ratio is the median over those frames of `fa_sn` divided by the reference curve ln `fa_sn` = 0.7733 + 0.3821 ln(ISO / 1600). The curve is fitted on the whole park1 shoot, the shoot the labels come from (6,137 single-box frames at ISO ≥ 1600; the intercept is set so that the shoot's median ratio is exactly 1).
4. The threshold is 2.3 × the ratio, with the ratio clamped to 0.4–1.0. The calibration never raises the threshold above 2.3: on the labelled set a higher threshold costs AUC (−0.014 [−0.029, −0.004] at 3.0), while a lower one only costs RAW decodes (1.4 to 2.3 all score 0.909 to 0.910).
5. A setting with at least 8 measured frames keeps its entry (the thresholds of cached rows must not move). With fewer, the static rules gate its frames and `raw_why` says why; the next folder tries again.

The runtime calibration (`rawgate.calibrate` on the whole folder; 6 file subsets per size: the whole folder and five random 80 % subsets) gives these thresholds, min to max:

| Folder, camera setting | 8 frames | 16 frames | 24 frames | 48 frames |
|---|---|---|---|---|
| park1 (the labelled shoot), Fine Detail | 2.07–2.30 | 2.16–2.30 | 2.18–2.30 | 2.22–2.30 |
| field0925, Fine Detail | 2.04–2.30 | 2.05–2.19 | 2.08–2.24 | 2.11–2.19 |
| field_gdrive0924, Fine Detail | 1.62–2.30 | 2.01–2.30 | 1.84–2.30 | 2.10–2.30 |
| ISO ladders and samples, Fine Detail | 1.86–2.04 (4 of 6 calibrated) | 1.89–1.93 | 1.89–1.92 | 1.89–1.92 |
| field_gdrive0924, Faithful, sharpness 0 | 1.20–1.38 | 1.34–1.53 | 1.32–1.45 | 1.35–1.44 |

On the labelled frames, the thresholds that the calibration of park1 produces (2.07 to 2.30) score the same as the static 2.3 (paired burst-bootstrap, 1000 draws): at 2.07, RAW on 0.918 of the frames, AUC 0.908 [0.874, 0.936], difference −0.0012 [−0.0038, +0.0006]; per ISO band 0.909 (1600–5000) and 0.874 (≥ 6400); at 2.18, RAW on 0.910, AUC 0.909, −0.0003 [−0.0025, +0.0011]; at 2.29, RAW on 0.900, AUC 0.910, +0.0001 [+0.0000, +0.0003], per band 0.909 and 0.882. The static 2.3 scores 0.910 [0.875, 0.936] with RAW on 0.898; the band below 1600 holds no soft frame. Cost with the worker pool of a 16-thread machine: 0.14 to 0.52 s per folder (192 header reads and up to 24 frames per new setting), 0.35 to 0.61 s with a cold page cache, and 0.014 to 0.14 s once every setting is calibrated; the calibration only runs when the folder has uncached frames.

A second label-free measure was tried and rejected: the noise transfer of the JPEG engine (`fa_sn` over the RAW G1−G2 noise times the JPEG-to-RAW tone slope, which also cancels a different sensor's noise). On the same body and setting it gave thresholds of 1.25 to 2.37 across folders, against 1.9 to 2.3 for the ratio at equal ISO, and it needs a RAW decode per sampled frame. The ratio assumes that equal ISO means equal RAW noise, which holds on one body but not across bodies: on another camera the ratio mixes the sensor's noise with its JPEG engine. No labelled frames of any other body or setting exist, so the transferred thresholds are untested against ratings; the table above shows only that they are stable and that they move in the expected direction.

**Other cameras.** The labels come from one R5 Mark II body. `fa_sn` depends on a camera's JPEG engine, so its threshold does not carry over as a number; Noise Anchor transfers it without labels, as above. The RAW features' noise model (`NOISE_A` in `field/rawfeat.py`), the optical-black columns (`OB_COLS`) and the model's coefficients are R5 Mark II calibrations too. A setting that Noise Anchor could not calibrate falls back to `CAMERAS`, and a camera without an entry there gets `DEFAULT`: `iso_eq` ≥ 1600, the ISO scaled to the photosite pitch of the R5 Mark II (36 mm / 8192 px); equal `iso_eq` means about equal RAW noise per photosite. The RAW step also checks that the optical-black strip lies in the sensor's left margin and falls back to J5 when it does not. To calibrate another body: rate a few hundred frames of it (sharp and soft, bursts across ISO 1600 to 12800, several light levels), compute the leave-one-burst-out logits of the merged model and of J5 on them, sweep the `fa_sn` threshold as above and add an entry to `CAMERAS`. The table holds no serial numbers; it is keyed by the model name only.

### Merged model: bands

The merged P(sharp) is calibrated on the labelled frames (the share of sharp frames in each p bin follows p), so its bands are cut on p directly, `merged.BANDS` = 0.90 / 0.70 / 0.40: ≥ 0.90 *sharp*, ≥ 0.70 *likely*, ≥ 0.40 *unsure*, else *soft*. The thresholds keep the meaning of the old bands (*sharp*: at least nine in ten frames sharp, *likely*: most frames sharp, *soft*: mostly soft) while the better model moves more sharp frames into the passing bands.

Sharp share and count per band on the 854 labelled frames (leave-one-burst-out gated merged p against the old library band of the same runtime rows):

| Band | Old (library p) | New (merged p) |
|---|---|---|
| sharp | 0.92 (103) | 0.96 (228) |
| likely | 0.87 (138) | 0.83 (214) |
| unsure | 0.62 (334) | 0.58 (160) |
| soft | 0.33 (270) | 0.12 (252) |

Pass = *sharp* or *likely*. Old: 241 frames pass, 0.892 of them sharp, 0.414 of the sharp frames pass. New: 442 pass, 0.898 sharp, recall 0.765. Differences with 95 % burst-bootstrap intervals: pass sharp share +0.006 [−0.041, +0.051], recall +0.351 [+0.188, +0.518], share of all frames that pass without being sharp +0.022 [+0.004, +0.045] (26 against 45 of the 335 non-sharp frames). Soft and very soft frames in the passing bands: 5 old, 5 new, of 157.

Confusion tables (rows: old band, columns: new band, frame counts; last column the sharp share of the row):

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

Below ISO 1600 (50 frames, all sharp) all 50 are *sharp* in the new bands (49 passed before). The alternatives 0.80 / 0.50 / 0.20 (pass sharp share 0.852, recall 0.921) and 0.85 / 0.60 / 0.30 (0.875, 0.863) pass more frames at a lower sharp share; 0.90 / 0.70 / 0.40 was chosen because it is the one that does not lower the sharp share of the passing bands. These numbers are in sample for the threshold choice (the p values themselves are leave-one-burst-out).

## Subject mode and subject sources

Design: `notes/superpowers/specs/2026-09-26-subject-mode-design.md`. The AF-box band rates the subject inside the camera's box. When the box lags behind a subject that is inside the depth of field, the box holds background and the frame fails although the user rates it sharp: 21 of the 91 sharp-rated frames fail the shipped model, and in 8 of them the box sits off the subject (box offset ≥ 0.65 box sizes, box/subject IoU ≤ 0.13). The Subject mode rates the subject instead, wherever the box is: every qualifying tile of the subject's mask, except the tiles that a foreign object in focus (a leaf, twig, grass blade or fence wire) crosses. Both modes work with each of three subject sources, so every frame has six bands (`cppmodel.BAND_KEYS`: `box.camera`, `box.yolo`, `box.hybrid`, `sub.camera`, `sub.yolo`, `sub.hybrid`). The viewer switches between them without re-analysing (M, S; [USER-GUIDE.md](USER-GUIDE.md#rating-mode-and-subject-source)).

### Sources

Algorithm map names: Region Crawler (Camera), Subject Detector (YOLO), Guided Crawler (Hybrid) ([ALGORITHMS.md](ALGORITHMS.md)).

| Source | Mask | Needs | Columns |
|---|---|---|---|
| Camera | the library's CPU subject finder (`sharp_subject_rgb`) seeded from the camera's AF box, on the colour search region of `field/subject.search_region` | `libsharp` only; any CPU, no GPU, no onnxruntime | `cs_*`, `cs_box`, `cs_sm_*` |
| YOLO | the YOLO11m-seg mask, as before (`field/subject.py`) | the detector | `fa_s_*`, `fa_z_*`, `subj_box`, `fa_sm_*` |
| Hybrid | the finder seeded with the YOLO mask's core: YOLO decides whether there is a subject and where, the finder removes occluders from the YOLO mask; the Camera mask then removes thin parts it cut off (`HYBRID_V` `h2`, below); the YOLO mask as it is when the finder separates nothing (`hs_fallback` 1) | the detector and `libsharp` | `hs_*`, `hs_box`, `hs_sm_*`, `hs_fallback`, `hs_fconf` |

`field/subject_cpu.py` wraps the library calls through the same library handle as the `cpp` box backend (`.so` or `.dll`). `af_field.subject_work` computes every available source per frame with one grey decode of the subject region, shared by all sources, and one colour decode shared by Camera and Hybrid. Each source gets the AF-box mode's subject features (`focus_abs.SUBJECT_KEYS` on its mask, under its prefix) and the Subject-mode features. Its mask travels in the journal as a packed string (`subject_cpu.pack_mask`), so the library view and `GET /api/subject` can use exactly the mask the features came from.

Journal rows carry a `sources` list, a per-source version (`src_v`), the packed masks and the time per source. The versions are: Camera `CAMERA_V.SM_V` (`c3.m3`; `c1` while the Defocus Cue is off or unavailable, `subject_cpu.camera_version`); YOLO `MODEL_V.CAMERA_V.SM_V` (`s2.c3.m3`) with occluder rejection on, because its Subject-mode features then depend on the Camera mask through the exclusion below, and `MODEL_V.SM_V` (`s2.m3n`) with it off, when the exclusion is not used; Hybrid `HYBRID_V.CAMERA_V.MODEL_V.SM_V` (`h2.c3.s2.m3`), because the Camera mask enters the Hybrid mask itself. `SM_V` `m3` covers the Subject-mode features (all tiles after occluder rejection); it gets an `n` (`m3n`) while the setting `occluder_reject` is off, on every source. A later run adds a missing source (for example YOLO on a machine with the detector after a Camera-only run) without redoing the others; `det_complete` checks each source's version and, for YOLO and Hybrid, the detector mode.

### Subject-mode features

Algorithm map names: Subject Tiles, Subject Score ([ALGORITHMS.md](ALGORITHMS.md)).

`sharp_measure_mask_ex_u8` (library, `r52-sharplib`) runs the version-3 kernels of `sharp_measure_u8` (structure-tensor coherence, grain correction, 160 px tiles on 16 grids, the same edge rules) inside the mask, then rejects the occluded tiles:

- A tile qualifies when at least half of it (`mask_cover` 0.5) lies inside the mask dilated by 8 px (`mask_band`), so the outline counts. Pixels outside that band are ignored inside the tile.
- **Occluder rejection** (`SHARP_MASK_REJECT`). A foreground object in focus almost always continues outside the subject. Sharp, coherent structure in a ring just outside the mask seeds; sharp, coherent samples of the subject's band within 24 px of a seed are flagged as occluder edges. The flags then grow along their own edge line into the subject: each flag carries the edge orientation it started from and reaches samples up to 16 half-res samples along that line, at most 1 sample off it, whose orientation is within 20°, for at most 300 samples. A twig that crosses the whole subject is followed across low-contrast stretches, while the subject's texture and outline, which turn, stop the growth. A tile is rejected when at least a quarter of its strongest candidates (the top 10 % by gradient) are flagged; outline points on flags are dropped. Constants and the choice of this rule: [Occluder rejection](#occluder-rejection).
- **Exclusion** (YOLO and Hybrid only, `subject_cpu.source_exclusion`). Pixels of the source's mask that lie outside the Camera mask but within 32 px of it (the part of a detector mask the Camera finder cut away next to the subject, typically a swallowed leaf) are treated as outside when the seed ring is placed, so an occluder there is seeded. They still count for the band and the tiles. The Camera source has no exclusion. Only the rejection reads the exclusion, so with `occluder_reject` off it is skipped (`subject_cpu.exclusion_live`) and a YOLO-only job does not run the Camera finder.
- `sm_es_c50_all`, `sm_es_n50_all`, `sm_ob_q25_all`: es_c50 and es_n50 as the box features (the mean over the grids of each grid's median over the kept tiles) and the weighted q25 outline blur of the kept points. These drive the band.
- `sm_es_c50_raw`, `sm_es_n50_raw`, `sm_ob_q25_raw`: the same before rejection. `sm_tiles_meas` counts the qualifying tiles over the 16 grids, `sm_tiles_rej` the rejected ones, `sm_rej` holds the rejected cells (image pixels, `x0,y0,x1,y1;...`, a cell counts when at least half of the qualifying tiles covering it are rejected) for the overlay.
- When every tile is rejected the features are NaN and the band is *noedge*.
- `sm_es_c50_best`, `sm_es_n50_best`, `sm_ob_q25_best` and `sm_zone`: the sharpest 3 × 3-tile zone of the kept tiles (`mask_zone` 3, about 480 px), the earlier model's features, kept as a library option (`SUBJECT_VARIANT = 'best'`). `sm_tiles_q` and `sm_tiles_total` count the tiles.

### Models

**AF-box mode, per source.** The rule of `cppmodel.classify_row` (contrast band, then the `p_bird` subject stage) on that source's subject columns. YOLO keeps the shipped `P_COEF`; Camera and Hybrid use `P_COEF_SRC[src]`, refitted on their own masks (Hybrid refitted on the `h2` masks of subject model `s2`; Camera's refit gave the same coefficients to 4 decimals, its masks did not change). The YOLO AF-box band is unchanged, bit for bit, on all 840 frames of the features file (`analysis-scripts/viewer/cppmodel_src_test.py`). The shipped `P_COEF` were fitted with the bird-only detector (`s1`); with all camera subject types (`s2`) they score 0.012 lower on the rated frames, within the noise ([Evaluation](#evaluation)), so they stay.

**Subject mode, per source.** `cppmodel.classify_subject`:

    p = logistic(b0 + b_c * es_c50_all + b_n * es_n50_all + b_ob * ob_q25_all)

with `b_miss` in place of the outline term when `ob_q25_all` was not measured. `cppmodel.SUBJECT_VARIANT` (`'all'`) selects the feature set; `'best'` gives the earlier sharpest-zone model, `'raw'` all tiles without rejection.

The coefficients were fitted on the 249 rated frames (full data, `subject_mode.py eval --sm`, 2026-09-26) on the `m3` features with the default rejection, Hybrid `h2` and subject model `s2` (`SUBJECT_COEF_PROVISIONAL = False`):

| Source | b0 | b_c | b_n | b_ob | b_miss |
|---|---|---|---|---|---|
| Camera | −2.81931 | 91.26613 | −78.99746 | −1.53790 | −7.06995 |
| YOLO | 4.44655 | 112.80678 | −125.61094 | −3.63865 | −4.57016 |
| Hybrid | −1.02434 | 81.66554 | −69.96105 | −2.67187 | −12.43557 |

**To refit**: recompute the Subject-mode features with the current library from the packed masks of a features CSV (`analysis-scripts/focus_abs/subject_mode.py smgrid --zone 3 --cover 0.5 --out sm_m3.csv`, CPU only; zone 3 and cover 0.5 are the library defaults, and the `all` variant does not depend on the zone), then run `subject_mode.py eval --sm sm_m3.csv`. It fits the `all` variant (after rejection) per fold, reports it next to `raw`, `best` and `bbox`, and prints the `SUBJECT_COEF` and `P_COEF` snippet for `field/cppmodel.py`. Rows are rescored on load, so a refit needs only a restart. A features CSV computed with the current code already holds these columns: in the benchmark run the smgrid table equalled them on all 840 frames (tile counts 0 against empty for sources without a subject).

Earlier coefficients: provisional ones fitted on unrated frames only, against the pseudo-label *the source's AF-box band passes* (see [Occluder rejection](#occluder-rejection)): Camera −14.32995 / 45.22606 / 31.47497 / −1.64494 / −1.76628, YOLO −1.99394 / 112.00266 / −64.50199 / −8.43491 / −9.65299, Hybrid −7.38973 / 38.61780 / 2.50459 / −1.16701 / −1.37481. The sharpest-zone model (variant `best`, `m2`, fitted on all 249 rated frames): Camera −2.37613 / 81.52989 / −73.96744 / −1.45822 / −7.24403, YOLO 0.16333 / 73.75315 / −73.39026 / −2.15871 / −11.51697, Hybrid 0.01195 / 77.63511 / −74.97726 / −2.39751 / −12.26141 (b0, b_c, b_n, b_ob, b_miss).

Bands, in this order:

1. *nodata* when the source did not run on the frame.
2. *nosubject* when it ran and found no subject (confidence 0) or no subject box. It filters like *unsure*.
3. *noedge* when no tile qualified, or every qualifying tile was rejected.
4. Otherwise p: ≥ 0.8 *sharp*, ≥ 0.5 *likely*, ≥ 0.2 *unsure*, else *soft*.

### Evaluation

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

- **The Subject mode does not beat the AF-box mode on these ratings.** Every Subject row is below the shipped row; YOLO's is significantly below. The Subject mode is a second view, for frames whose box lagged, not a replacement. Hybrid's Subject band (0.807) is the closest, and it catches the most wrong-part frames of any row (0.918).
- **Occluder rejection** raises every source against all tiles without it: Camera +0.020, YOLO +0.012, Hybrid +0.028 accuracy, and 0.049–0.065 more wrong-part frames caught (YOLO keeps fewer sharp frames: 0.593 against 0.626). The rule was chosen on unrated frames and synthetic occluders; this is its first score on the ratings.
- **All tiles against the sharpest zone** (both after rejection): about equal for Camera (0.787 against 0.791), all tiles ahead for YOLO (0.755 against 0.719) and Hybrid (0.807 against 0.775).
- **Mask-aware against bbox.** The mask-aware call beats the baseline (the subject's bounding box fed to `sharp_measure_u8`) for every source, by 0.05–0.15 accuracy and 0.05–0.11 AUC.
- **All camera subject types (`s2`) against the bird-only detector (`s1`)**, YOLO AF-box band, paired on the same frames: refit per fold −0.016 [−0.057, +0.025] (16 frames change pass/fail), shipped coefficients −0.012 [−0.040, +0.010] (5 frames change). Neither difference is significant, and the shipped coefficients were fitted on these frames with the `s1` masks, so part of the `s1` lead is in-sample fit. On the rated frames `s2` finds a subject in 238 frames against 227 and changes the YOLO mask (IoU < 0.99) in 19, 11 of them to another object (IoU < 0.5). The shipped `P_COEF` stay.
- **Against the earlier run** (`m2`, Hybrid `h1`, `s1`; same frames, same folds): AF box Camera 0.783 (same), Hybrid 0.811 to 0.799, YOLO refit 0.811 to 0.795; Subject all tiles without rejection Camera 0.767 (same), YOLO 0.775 to 0.743, Hybrid 0.803 to 0.779. Camera's masks did not change, so its rows repeat exactly; the YOLO and Hybrid losses come from the `s2` masks, the `h2` masks, or both (this run cannot separate them; `h2` changes 21 of 227 rated Hybrid masks by more than 1 % IoU on the `s1` masks, `s2` plus `h2` change 47 of 249).

**The 8 lagged-box frames** (out-of-fold bands and p; "recovered" = sharp-rated, the AF box fails, the Subject mode passes). All 8 are rated sharp.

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

At least one source recovers 5 of the 8 (7011, 7017, 7033, 7304, 7310): Camera 4, Hybrid 3, YOLO 2. The Subject band passes 5 of 8 for Camera and Hybrid and 2 for YOLO. 7038 fails everywhere; in 7217 the AF box already passes for Camera and Hybrid; in 6582 Camera finds no subject and the others fail.

**R52_6465 and its neighbours** (park1, not rated; full-data coefficients of this run):

| Frame | Camera box / subject | YOLO box (shipped `P_COEF`) / subject | Hybrid box / subject |
|---|---|---|---|
| R52_6464 | soft 0.123 / soft 0.015 | soft 0.011 / soft 0.005 | soft 0.064 / soft 0.012 |
| R52_6465 | wrongpart 0.003 / soft 0.046 | likely 0.725 / soft 0.124 | wrongpart 0.001 / soft 0.050 |
| R52_6466 | soft 0.002 / soft 0.001 | soft 0.000 / soft 0.000 | soft 0.000 / soft 0.000 |
| R52_6467 | soft 0.040 / soft 0.005 | soft 0.000 / soft 0.000 | soft 0.000 / soft 0.002 |

No Subject band and neither the Camera nor the Hybrid AF-box band rates R52_6465 sharp or likely. YOLO's AF-box band stays *likely* (p 0.725; 0.614 with the YOLO coefficients refitted on the `s2` masks), as before: the YOLO mask includes the leaf, and YOLO has no finder to remove it.

**Zone size and coverage** were chosen on the unrated frames only (the ratings file was not read): pseudo-label = the source's AF-box band on frames where the AF box sits on that source's subject (box centre in the mask, coverage ≥ 0.5, offset ≤ 0.5 box sizes; 110 Camera, 48 YOLO, 47 Hybrid frames of the 587 unrated ones), the Subject logistic fitted leave one burst out on those labels (`subject_mode.py select`). Mean AUC over the three sources:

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

With `h1`, Hybrid's AF-box band violated the requirement. The Hybrid mask kept a strip of the in-focus leaf along the subject: YOLO's mask covers it and the finder, seeded from YOLO's core, does not reject it, so the refitted `p_bird` saw crisp detail on the subject. In the viewer (fast detector mode, ncnn fp16) the `h1` Subject p was 0.677 for YOLO and 0.592 for Hybrid.

**Hybrid `h2`** (`sharp_subject_rgb_hybrid`, fix of R52_6465): `subject_sources` hands the Camera mask to the Hybrid finder. The library uses it only when it agrees with the YOLO seed (at least half of the Camera mask in the seed, covering at least 30 % of the seed core's weight); then it removes the parts of the Hybrid mask outside the Camera mask that are thin (largest inner distance at most 0.15 of the mask's). Thick parts stay, because the Camera finder under-segments multi-coloured subjects; a literal intersection of the seed with the Camera mask was measured and rejected (7 of 53 unrated frames with a clean YOLO mask and an under-segmented Camera mask lost more than 10 % of the mask, and on R52_6465 the mask spread onto the leaves). On R52_6465 the leaf strip leaves the mask (Hybrid mask 209691 to 195654 px). The Hybrid Subject-mode features now nearly equal Camera's (es_c50_best 0.200 against 0.201, same zone); the remaining "likely" comes from Hybrid's own Subject coefficients. On the 840 frames of the test set the Camera mask is used on 502; on the 520 unrated frames with a Hybrid mask the IoU with the `h1` mask has median 1.000, 51 frames under 0.99 and none under 0.9. On the rated frames (masks only, labels not read) 21 of 227 change by more than 1 % IoU, none by more than 10 %. The rated evaluation above is of `h2` (with subject model `s2`).

### Occluder rejection

Algorithm map name: Occluder Rejection ([ALGORITHMS.md](ALGORITHMS.md)).

The user's decision: the Subject mode rates all qualifying tiles of the subject, and tiles where a foreign in-focus object crosses the subject are rejected. The rule was chosen on **unrated frames only** (the ratings file was not read for any choice), with three kinds of evidence:

- **Pseudo-label AUC**: the Subject logistic fitted leave one burst out against *the source's AF-box band passes* on the unrated frames whose AF box sits on that source's subject (110 Camera, 48 YOLO, 47 Hybrid frames; the label is noisy and itself a whole-box measure).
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

**R52_6465** (an in-focus grass blade in front of a soft subject; the design requires that no source rates it sharp), provisional coefficients (the final values are under [Evaluation](#evaluation)): Camera p 0.021, YOLO p 0.050, Hybrid p 0.080, all *soft* (the prototype run on the features-file masks). In the viewer (fast detector mode, INT8 on the CPU) the bands were the same: Camera 0.021, YOLO 0.064, Hybrid 0.080, with 39 of 108, 117 of 215 and 56 of 109 tiles rejected.

**The 8 lagged-box frames** (all rated sharp by the user; reported only, not used for any choice; bands from the provisional coefficients, fitted on unrated frames; the rated, out-of-fold bands are under [Evaluation](#evaluation)):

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

The viewer page no longer offers this mode (removed on 2026-09-27: it did not work well in use). The server still computes the bands, so the rating file keeps its nine band columns and older rows stay readable; the page and the library view use only the AF-box and Subject bands.

The AF+Subject mode (`cppmodel.combine`, bands `mix.<source>`) gives one band per source from measurements the other two modes already have. There is no new image measurement for it:

- the AF box alone: `cppmodel.box_band(r)`, the contrast model on the `lib_*` features, without the subject stage of `classify_row`;
- the whole subject: `classify_subject(r, source)`, the Subject band;
- the AF-box mode's band with the subject stage: `classify_row(r, source)`, used only as the fallback of the on-subject case;
- where the AF box sits on the subject: `box_on_subject(r, source)` is true when `<prefix>cov` (share of the AF box on the mask) is at least `ON_COV` = 0.25, or, when there is no mask, when `<prefix>off` (centre offset over the AF-box size) is at most `ON_OFF` = 0.5.

A band passes when it is *sharp* or *likely* and fails when it is *unsure*, *soft* or *wrongpart*; *nodata*, *nosubject* and *noedge* cannot tell. The rule table (case names as stored in `c_mix.<source>` and in `bands['mix.<source>'][4]`):

| Case | When | Band |
|---|---|---|
| `agree` | Box and subject both pass or both fail | Pass: *sharp* if both are *sharp*, else *likely*. Fail: *soft* if either is *soft*, else *unsure*. p is the mean of the two, moved into the band's range. |
| `lag` | Box fails, subject passes, box off the subject | The subject's band and p. |
| `part.<level>` | Box and subject disagree, box on the subject (or its position unknown), part verdict available | The band and p of the highest-priority part measured: eye, head, upper body (`upper`), body (`field/parts.py`, `part_verdict`). |
| `onsub` | The same, without a part verdict | The AF-box mode's band and p (`classify_row`); without it, *unsure* (box fails) or *likely* (box passes). |
| `offsub` | Box passes, subject fails, box off the subject | *wrongpart*, with the subject's p. |
| `nosub` | Subject cannot tell (no subject, no edge, not computed) | The box band. |
| `nobox` | Box cannot tell, subject can | The subject band. |
| `none` | Neither can tell | The box band (*nodata* or *noedge*). |

In the viewer the box input is `box_band` on cpp rows. Older rows without library features use the AF-box mode's band of the source.

**Evaluation (2026-09-27, in sample).** 219 frames rated by the user in park1 and field0925 (73 sharp, 62 wrong part), with the features of `subject_mode/features.csv` and the `m3` Subject features. The pass verdict counts as right when it matches a *sharp* rating:

| Source | AF-box mode | Box alone | Subject (AF-box band where the subject cannot tell) | AF+Subject |
|---|---|---|---|---|
| Camera | 0.795 | 0.813 | 0.795 | 0.831 |
| YOLO | 0.849 | 0.813 | 0.813 | 0.863 |
| Hybrid | 0.854 | 0.813 | 0.831 | 0.868 |

The `agree` case covers 156 to 161 frames and is right on 0.89 to 0.90 of them. The on-subject disagreements (42 to 44 frames) are the hard part. Falling back to the box alone there was right on only 0.47 to 0.55 of them, about what calling every frame a fail gives (0.43 to 0.52). The AF-box mode's band was right on 0.61 (Camera), 0.76 (YOLO) and 0.74 (Hybrid), so `onsub` uses it. The subject stage's coefficients (`P_COEF_SRC`) and the Subject coefficients were fitted on the same frames, so these numbers are optimistic. `ON_COV` and `ON_OFF` are not fitted (`MIX_PROVISIONAL = True`). The part verdicts are meant to settle the on-subject cases.

## Subject parts (eye, head, upper body, body)

Algorithm map name: Parts Finder ([ALGORITHMS.md](ALGORITHMS.md)).

`field/parts.py`. With subject detection on, the camera focuses on the eye when it finds one, else on the head, else on the upper body, else on the whole subject. The parts stage finds those parts on the YOLO subject of a frame (YOLO is the only source that knows the subject's class) and measures each one, so a verdict can say whether the part the camera aims for is sharp. It is experimental and off by default in the viewer (settings page, *Experimental*). It adds columns and a verdict function; the verdict feeds only the AF+Subject band, as the `part.<level>` case of [AF+Subject mode](#afsubject-mode). The AF-box and Subject bands do not change. How the viewer schedules it: [ARCHITECTURE.md](ARCHITECTURE.md#subject-parts-eye-head-upper-body-body).

### Models and licences

| Subject | Model | File | Size | Licence |
|---|---|---|---|---|
| person (COCO 0) | YOLO11s-pose, COCO 17 keypoints, on the subject box grown by 10 % per side, letterboxed to 384 px on the long side | `yolo11s-pose.onnx` | 40.6 MB | AGPL-3.0 (Ultralytics), like the YOLO11-seg detector |
| animal (COCO 14–23: bird, cat, dog, horse, sheep, cow, elephant, bear, zebra, giraffe) | RTMPose-m trained on AP-10K, 17 keypoints (eyes, nose, neck, tail root, legs), top-down on a 256 × 256 crop of the box's long side × 1.25 | `rtmpose-m_ap10k.onnx` | 54.5 MB | MMPose code Apache-2.0; the AP-10K annotations are CC-BY-4.0 on their GitHub page but listed as non-commercial in the MMPose documentation, so **treat these weights as not cleared for commercial use** |
| vehicles, other classes, no class | none | | | |

`python3 launch.py --get-models` gets both into the model folder, with the detector models. It runs `tools/parts_models.py --out <model folder>`, which downloads them (the ONNX SDK zip of RTMPose from OpenMMLab, checked by SHA-256; the YOLO `.pt` from the Ultralytics release, exported to ONNX with a dynamic input size, which needs ultralytics and torch). `R52_PARTS_PERSON_MODEL` and `R52_PARTS_ANIMAL_MODEL` take a file name in the model folder or an absolute path. The models run on the CPU through onnxruntime (numpy and Pillow do the rest); `R52_PARTS_PROVIDERS` picks another provider. The detector's default provider list is not used: on the test machine onnxruntime chose WebGPU, and 16 workers sharing the integrated GPU took 956 ms per pose call against 132 ms on one CPU thread each.

Candidates that were not chosen: YOLO11n-pose (41 ms per crop at 384 px on 1 thread; with no people in the test set its accuracy could not be compared, so the middle size was taken), YOLO11m-pose (174 ms), RTMPose body7 (Apache-2.0 code, but body7 includes non-commercial datasets; kept as the alternative for people), DeepLabCut SuperAnimal (non-commercial). There is no bird keypoint model under a permissive licence; AP-10K has no birds, but on birds its eye and nose keypoints land on the head in most side and front views (below).

A person pose below `PERSON_CONF_MIN` (0.5) confidence is taken for an animal and the animal model runs instead: the detector calls birds `person` at times (on the test folder every `person`, `cat`, `dog` and `bear` checked was a bird), and YOLO-pose then finds a weak person in a crow (confidence up to 0.74).

### Parts

All parts are boxes in full-resolution pixels. Keypoints below `KP_MIN_PERSON` (0.5) or `KP_MIN_ANIMAL` (0.4) confidence, and keypoints outside the subject box grown by `IN_GROW` (10 %) per side, are not used.

| Level | Person | Animal | Minimum side |
|---|---|---|---|
| eye | a square around each eye keypoint, side 0.6 × the larger of the eye-to-eye distance and 1.6 × the eye-to-nose distance | a square around each eye keypoint, side 0.6 × the larger of the eye-to-eye and eye-to-nose distances | 256 px (`EYE_MIN`) |
| head | a square over nose, eyes and ears, side 1.5 × their extent | a square over eyes and nose, 1.5 × their extent | 256 px (`HEAD_MIN`) |
| upper | shoulders to hips (without hips: down by the shoulder width), grown 10 % | the torso (neck, shoulders, hips, tail root), grown 10 % | 256 px each side (`UPPER_MIN`) |
| body | the whole YOLO mask (the YOLO source's Subject-mode features) | the same | |

`pt_eye` is the sharper eye (higher p), `pt_eye2` the other; two eye squares that overlap by more than half are one square over both. A part box with less than half of its area (`IN_MIN`) inside the grown subject box is dropped; head and upper are clipped to it and dropped when the clipped short side is under 256 px. The 256 px minimum comes from the library's geometry: 160 px tiles on 16 grids 40 px apart; a 256 px square gets a tile with at least half its area inside the crop on every grid, a 192 px square does not (the grids at offsets 80 and 120 miss). On a small or distant subject the eye square therefore covers most of the head, and the eye and head levels measure much the same pixels.

### Measurement and verdict

Each part is measured with the Subject mode (`subject_cpu.mask_features`: `sharp_measure_mask_ex_u8` with occluder rejection, the YOLO source's exclusion against the Camera mask) on the grey image cropped to the part's box, with the YOLO mask inside it. The crop is what limits the part: subject pixels outside it are neither measured nor taken for the occluder ring. p is `cppmodel.classify_subject` with the YOLO source's Subject-mode coefficients (`PARTS_COEF_PROVISIONAL = True`: no fit on part ratings exists).

`parts.part_verdict(row)` returns `(level, p, band)`: the first of eye, head, upper, body whose box is set, whose p is finite and that had at least `MIN_TILES` (4) qualifying tiles over the 16 grids, with `cppmodel.subject_band(p)`. It returns `('', nan, 'nodata')` when the parts were not computed (no `pt_v`) and `('', nan, 'noparts')` when they were but no level qualified (no subject, a vehicle or an unknown class, too few tiles). The body level is the YOLO Subject-mode band itself.

Columns (`parts.COLS`, plus `pt_coco`):

- `pt_v` (`PARTS_V`, `p1`), `pt_cls` (`person`, `animal` or `''`), `pt_coco` (the subject's COCO class id, −1 for none);
- for each level L in `eye`, `head`, `upper`, `body`: `pt_L_box` (`x0,y0,x1,y1` or `''`), `pt_L_conf` (the eye keypoint's confidence, the mean confidence of the keypoints that made a head or upper box, 1 for body), `pt_L_p`, `pt_L_n` (qualifying tiles over the 16 grids);
- `pt_eye2_box`, `pt_eye2_p` (the other eye), `pt_ms` (time of the stage in the worker).

### Evaluation

**Keypoints** (contact sheets of 40 test-folder subjects, judged by an agent, not human ground truth). The test folder (3,714 frames of one shoot) has birds only: no people and no mammals, so the person path and the animal path on mammals are not validated on real subjects. On birds, the AP-10K eye and head boxes sit on the head in most side and front views (crows, sparrows, starlings, a jackdaw). They fail in flight poses and back views (large boxes, now dropped by the inside-the-subject checks) and split two eyes too far apart now and then; a visible eye is missed at times.

**Against the on-subject fallback** (combined band `cppmodel.combine`). On the frames where the AF box sits on the subject but the Subject-mode and AF-box bands disagree (the `onsub` case, 42–44 of 219 rated frames per source), the combined band falls back to the AF-box band of the full rule (`classify_row`). Using the part verdict there instead, when one exists (accuracy of *passes* against *rated sharp*):

| Source | AF-box band | part verdict, else AF-box band | eye/head/upper only, else AF-box band | whole mix without parts | whole mix with the part case |
|---|---|---|---|---|---|
| Camera | 27/44 = 0.61 | 30/44 = 0.68 | 25/44 = 0.57 | 0.831 | 0.845 |
| YOLO | 32/42 = 0.76 | 31/42 = 0.74 | 30/42 = 0.71 | 0.863 | 0.858 |
| Hybrid | 32/43 = 0.74 | 33/43 = 0.77 | 31/43 = 0.72 | 0.868 | 0.872 |

By level (frames, part verdict right, AF-box band right): eye Camera 32/22/22, YOLO 31/24/25, Hybrid 35/28/27; upper 3/1/3, 2/0/1, 2/0/2; body 7/7/2, 9/7/6, 6/5/3. The eye level ties the fallback; the gains on Camera and Hybrid come from the body level (the YOLO Subject-mode band on frames where the source's own mask disagreed), the upper level loses. Differences of one to three frames are within the noise of this set. With the provisional coefficients the part verdict does not beat the fallback; a fit on part-level ratings (which eye, which part is sharp) is the next step before it can.

### Speed

Zen 5 (Ryzen AI 7 PRO 350, 16 threads), onnxruntime CPU.

- Per pose call in one process (crop decode included), median, 16 threads / 1 thread: RTMPose-m AP-10K 42.4 / 63.3 ms; YOLO11s-pose at 384 px 62.3 / 75.8 ms.
- `parts_backfill.py` on the test folder, 16 workers of 1 thread, class stored: 3,395 frames in 39.4 s, **11.6 ms per frame of wall time**. Per frame in a worker (CR3 read, decodes, pose, part measurement): 162.7 ms median, 252.6 ms p90; pose 132.4 ms, part measurement 37.4 ms (medians).
- The same with the class recovered by the detector (journals from before the stage; shared ncnn fp16 session on the integrated GPU): 800 frames in 52.9 s, 66.1 ms per frame of wall time; the detector call is 1,024 ms median under that load. In the viewer the class comes from the YOLO call of the same worker, so this cost does not arise for new frames.
- Counts on the test folder (parts kind, detector class): animal/bird 2,893; no class 231; animal/cat 157; animal/bear 60; animal/dog 33; animal/`person` (a pose below 0.5) 10; person 4; giraffe 4; elephant, sheep, airplane 1 each. Verdict levels: eye 1,574, body 1,016, upper 542, noparts 263. Levels with a box: body 3,163, eye 1,589, upper 1,581, head 776.

## Known limitations

- **Motion blur is not separated from defocus** by name. Without the detector a motion-blurred bird usually lands in *unsure* or *soft*. With it, the bird model's interior blur keeps motion-blurred birds out of the passing bands (0 of 19 rated motion frames pass, leave-one-burst-out), but the band says *soft* or *wrongpart*, not motion.
- **The box is the camera's box.** The AF-box mode rates whatever is inside the AF box. If the box lags the bird or sits beside it, the model rates the background inside the box. That is the *wrong part* case below. When that background has no crisp edge (clear sky) and the bird mask does not reach the box, the band is *no edge* (fa4c), not the bird's band. The Subject mode rates the subject wherever it is, at lower accuracy on the rated frames; see [Subject mode and subject sources](#subject-mode-and-subject-sources).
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
| Band | *wrongpart* |
| Rank in burst | 13 of 13 |

The outline rule catches it because the soft head outline supplies most of the major edges, so their median blur is high.

### Example: R52_7040 to R52_7049 (not caught)

R52_7040 to R52_7049 (park1 `100EOSR5`, ISO 4000) show a white wagtail walking in tall grass. The head box sits on grass blades in front of and around a soft head. You rated eight of these frames *wrong part sharp* (7040, 7041, 7042, 7043, 7045, 7046, 7047 and 7049). The model does not catch any of them:

| Frame | Burst | Band | `p_sharp` | `fa_ob` (px) | `fa_obn` | Rank |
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
