# Deep-research handoff: single-shot sharpness from Magpie's algorithms

2026-10-19, magpie. For a deep-research agent with no access to this repository. Everything it needs is below.

## The question

Magpie rates the focus of Canon CR3 raw files (wildlife, mostly birds in flight, shot in bursts of 5–60 frames). Its
best model today is **burst-relative**: a frame's level comes from comparing it with the other frames of its burst.
That fails or degrades for single frames, short bursts, bursts where every frame missed, and focus stacks with very
different content. The owner wants to know:

**Can the existing measurements, or new ones built on the same RAW data, give a reliable sharpness verdict from one
frame alone, with no burst?** If yes, which methods, how accurate, and at what cost. If no, what is the best
single-shot estimate we can make and how should it say "cannot tell"?

The verdict wanted per frame is one of four levels (Sharp, Probably sharp, Soft, Very soft) plus an **absolute 0–100
score**, where 100 means "the best this camera body and lens can do at this aperture and ISO".

## The setting

- **Camera:** Canon EOS R5 Mark II (45 MP stacked BSI sensor, 4.39 µm pitch, low-pass filter, dual-pixel AF). The
  answer must also scale to other bodies (an R6 at 20 MP must not have every frame called soft).
- **Lenses:** long telephotos, often f/7.1–f/11, so diffraction is part of the blur budget (the Airy disc is about
  2.2 px at f/10).
- **ISO:** 100 to 51200; 6400–25600 is common in shade. Noise is the biggest source of error.
- **Subject:** birds, moving. Defocus, subject motion and camera shake are all present. The target is either the
  camera's AF box (about 490 px square) or a subject mask from a detector (whole bird, head, eye).
- **Data access:** the full RAW mosaic (both green planes separately, black and white levels, optical-black strips),
  the embedded JPEG, EXIF, and the Canon maker notes (AF points, AF mode, focus distance, burst counter).

## What the pipeline measures today

All readings are computed on the target region (AF box or subject zone). The table says which ones work on a single
frame and which only mean something relative to the burst.

| Reading | What it measures | Single frame? |
|---|---|---|
| Detail Contrast (`fa_p`) | How much steeper the fine-detail edges are than the coarse outlines, plus outline blur; noise-corrected features, logistic model | Yes (an absolute P(sharp), trained on labelled shoots) |
| Box tile 75th percentile (`fa_tile75`) | Edge steepness of the 75th-percentile tile in the box | Yes, but depends on scene contrast |
| RAW Edge Width (`x_E`) | Edge spread width on the RAW mosaic, from the cross energy of the two green planes (noise cancels between them) | Yes (in sensor px), but noisy with few edges |
| Frame Noise (`sn_ref`) | Per-frame noise model var = a·m + b from the two green planes, at a reference exposure | Yes; a covariate, not a sharpness reading |
| Diffraction correction | Removes the blur the aperture alone causes | Yes (physics from f-number and pitch) |
| Empty Target | Whether the target has any detail above the noise (sky, blank surfaces) | Yes; a gate |
| Green Detail (`gd_z`) | Detail energy of each frame against the burst's best frame, after aligning the frames | **No** (burst reference) |
| Burst Octaves (`bl_rel`) | Energy in octave bands against the burst median, per tile | **No** (burst reference) |
| Edge Steepness, burst-normalised (`es_rel`) | Edge steepness divided by the burst's 75th percentile | **No** |

**Fusion model (merged12/13):**
- **Stage A** combines the burst-centred inputs into C. Its 11 terms are the three z-scored box inputs, each also times
  log ISO, plus Green Detail, Burst Octaves and their noise interaction.
- **Stage B** maps C to an estimated blur `u_hat` (log2 sensor px): u_hat = 1.41 + 0.46·Ln − 0.28·C − 0.20·med z_tile75
  − 0.34·med z_x_E, where Ln = log2(ISO/1600) and med is the burst median.
- **Score:**
  - Each burst is anchored at its best frame scored alone, without the burst terms.
  - e = u_abs − log2 hypot(0.9 px, Airy) − 0.12·Ln.
  - S = 100 · 2^−max(0, e).
  - Bands: Sharp ≥ 74, Probably sharp ≥ 45, Soft ≥ 28.

**What the burst terms are worth:**
- On the owner's pair picks, the fusion ranks 93.5 % of within-burst pairs correctly.
- Removing Green Detail and Burst Octaves drops that by **35 points**.
- So almost all of today's ordering power is burst-relative. That is exactly what a single shot lacks.

## Known failures of the absolute (single-frame) part

- Across 26 focus stacks, **no single reading tracks the best frame's absolute blur** (best Spearman 0.33). The absolute
  anchor is calibrated mainly by the physical floor, not by a measurement.
- Indoor high-ISO stacks (ISO ≥ 6400) score only 24–47 at true focus. Two ISO 25600 stacks whose best frames are 8.3 and
  3.9 px blurred score 100. High noise is a blind spot in both directions.
- Shipped u_hat moves by +1.7 log2 when a stack is cut down to its near-focus frames. The burst median centring leaks
  burst composition into a frame's value.
- Scene-dependent readings (edge steepness, tile percentiles) confuse "low contrast" with "soft".
- Motion blur and defocus are not separated.

## Ground truth available for validation

The research should say how each proposed method would be validated against these.

- **Pair picks** (the main ground truth): the owner's "which of these two is sharper" choices within bursts and stacks.
  1,478 pairs over 68 bursts in the current sets, with burst-level bootstrap CIs.
- **Owner's level words:** on reference stacks, for example 6 frames of one stack graded Sharp / Probably sharp /
  Soft / Very soft.
- **Near-miss grades:** frames the owner graded sharp or not across several shoots.
- **Focus-stack geometry (`u_geo`):** blur derived from focus-distance geometry across 26 stacks. It is agent-derived,
  not human-rated, and is used for cross-stack checks (current agreement 85.8 %).
- About 8,000 unlabelled field frames (two park shoots) for level-share sanity checks. On a typical shoot the owner
  expects roughly 30 / 41 / 14 / 15 % across the four levels.

## Constraints on any answer

- **Runtime:** Python with **numpy only** (no SciPy, no scikit-learn), plus a C++17 library with a C ABI for heavy
  kernels. Small neural networks are acceptable if they run through the same path as the existing subject detector
  (ONNX / ncnn, CPU, a few tens of ms per crop).
- Per-frame cost should stay within a few hundred ms on a desktop CPU for a 45 MP frame.
- It must work offline, per body, with no per-lens lab calibration from the user. Self-calibration from the user's own
  shots is fine.
- It must report **"cannot tell"** honestly when noise or a lack of detail makes a verdict impossible, rather than
  guess.

## Research questions

1. **No-reference blur estimation on RAW:**
   - What is the state of the art for estimating defocus blur in pixels from one image with no sharp reference
     (edge-spread fitting, spectral slope, local phase coherence, kurtosis, learned NR-IQA)?
   - Which survive ISO 6400–25600 noise when the two green planes are available as independent noisy copies?
2. **Physical floor and scaling:**
   - How to predict the sharpest achievable edge for body + lens + aperture + ISO (pixel aperture, low-pass filter,
     Airy, lens MTF at typical telephoto apertures, demosaic), so that 100 means the same thing across bodies?
   - What public data exists (lens MTF, camera OLPF strength) and what can be self-calibrated from a user's own
     sharpest frames?
3. **Separating causes:** can motion blur (directional), camera shake and defocus (isotropic, depth-dependent) be told
   apart from one frame, and should the score treat them differently?
4. **Content independence:** methods that normalise out scene contrast and texture density, so "a soft-looking but
   low-texture feather area" is not called soft. Bird plumage has quasi-regular microstructure (barbs and barbules);
   is a "known texture frequency" prior viable?
5. **Learned single-shot models:** can a small model be trained on this project's own data with **burst-derived labels**
   (the burst-relative pipeline as teacher, the single-frame model as student)? How much labelled data does that need,
   and how does it compare to analytic methods on noisy frames?
6. **Camera metadata:** does the Canon R5 Mark II CR3 (maker notes, dual-pixel data, AF info) carry anything usable
   about focus error (phase-detect defocus amount, AF confidence, focus distance at capture versus subject distance)?
   Are there dual-pixel RAW modes on this body, and what would a DP disparity map give?
7. **Calibration and honesty:** how to turn a blur estimate and its uncertainty into calibrated levels plus a
   "cannot tell" state, including at high ISO.

## Magpie's own ideas to evaluate

1. **Green-plane cross spectrum as a noise-free MTF estimate.**
   - The two green planes see the same scene with independent noise, so their cross spectrum estimates the signal
     power spectrum without the noise floor. (The project already uses this for noise and edge width.)
   - The frequency where the signal spectrum falls to a fixed fraction of its natural-image 1/f² extrapolation
     estimates the system MTF cutoff in cycles per pixel, relative to the Airy and pixel limits.
   - Single frame, physical units, independent of noise in principle. To test: its variance on small or low-texture
     ROIs.
2. **Edge-by-edge ESF fitting with a known floor.**
   - Fit each strong edge in the RAW mosaic with the known floor PSF (pixel aperture ⊗ OLPF ⊗ Airy) convolved with an
     unknown defocus disc. Aggregate the defocus diameter robustly across edges and orientations.
   - Orientation spread gives a motion-versus-defocus cue: one direction blurred means motion.
3. **Longitudinal chromatic aberration as a defocus sign.**
   - Out of the focal plane, telephotos show colour-dependent blur: green sharp, red and blue fringed in opposite
     directions in front of and behind focus.
   - The relative edge widths of R, G and B on the mosaic could give the sign and rough size of the focus error from
     one shot.
4. **In-frame reference instead of in-burst reference.**
   - Use the frame's own sharpest region at the subject's depth as the reference, the way the burst uses its best
     frame. Examples: a perch, or a nearby leaf that the focus-distance tag says should be in the focal plane.
   - Combine with depth of field from focus distance, aperture and subject size.
5. **Subject-size depth prior.** A detector gives the species class and the size in pixels. A rough species size gives
   subject distance, and the focus-distance tag gives the focal plane. Their difference predicts blur, which can be
   checked against the measured blur as a consistency vote.
6. **Distil the burst pipeline into a single-shot model.**
   - Every burst gives free relative labels.
   - Train a small CNN or gradient-boosted model on ROI crops, using noise-model and diffraction inputs, to predict the
     burst-anchored u_abs. Evaluate on held-out bursts and on the pair picks.
   - Burst-free inference, with burst-quality supervision.
7. **Texture-frequency prior for plumage.** Feather barb spacing is roughly fixed in physical size per species group.
   At a known subject distance it maps to an expected spatial frequency on the sensor. The presence or absence of energy
   at that frequency is a content-aware sharpness test.
8. **Three-state output.** From the Frame Noise model and the ROI's detail energy, compute before scoring whether a
   blur of 1, 2 or 4 px is distinguishable at all. Report "cannot tell" instead of a number when it is not, which would
   fix both high-ISO failure directions.
9. **Dual-pixel disparity, if obtainable.** Phase disparity at the subject is a direct defocus measurement. Check what
   the camera stores and whether any open decoder reads it.

## What we want back

- A ranked shortlist of methods: expected accuracy on noisy telephoto bird frames, evidence (papers, benchmarks, code),
  compute cost, and whether it fits numpy + C++ + small ONNX.
- For each, a validation plan against the ground truth above, with a kill criterion.
- A direct answer on question 6 (what Canon R5 Mark II files actually contain).
- A recommended architecture for a single-shot score with a "cannot tell" state, and what part of today's pipeline it
  keeps.
- Pointers to public datasets of real defocus or motion blur with ground-truth blur sizes, ideally at high ISO.
