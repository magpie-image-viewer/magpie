# Subject rating mode and subject sources: design

Date: 2026-09-26. Status: approved in chat (hybrid + camera + YOLO sources, sharpest-part rating); this
file awaits the user's review.

## Problem

The focus band today is anchored on the camera's AF box. The subject stage (`focus_abs.classify`,
`cppmodel.classify_row`) only checks the box: `p_bird` takes the box's sharpness `p_leg` as an input, and a
blurry box drags the subject down. A frame where the AF box lagged behind the subject but the subject is
inside the depth of field is sharp to the user and failed by the model.

Evidence on the 249 rated frames (YOLO masks, row 'fa4 + legacy p, contrast band'): 21 of 91 sharp frames
fail. In 8 of them the AF box sits off the subject (box offset >= 0.65 box sizes, box/subject IoU <= 0.13):
R52_7011, 7017, 7033, 7038, 7304, 7310, 7217 and 6582.

A second weakness is the mask source. YOLO masks leak into occluders (R52_6465: the in-focus grass blade
makes the frame rate likely 0.73). The CPU subject finder in r52-sharplib excludes occluders (the same
frame rates wrongpart 0.00) but misses more subjects and cannot tell a thing from stuff.

## Goals

1. A second rating mode, **Subject**, that rates the sharpest part of the subject, independent of where
   the AF box landed. The existing mode, **AF box**, stays as it is.
2. Three subject sources, all supported and all working end to end:
   - **YOLO**: the YOLO11m-seg mask, as today.
   - **Camera**: the r52-sharplib CPU finder seeded from the camera's AF box (the camera's own subject
     detection: eye, head or body box). No neural network; runs on any CPU.
   - **Hybrid**: YOLO decides whether there is a subject and where; the CPU finder, seeded from the YOLO
     mask's core instead of the AF box, removes occluders from it.
3. Both modes work with every source: 2 modes x 3 sources = 6 bands per frame, each from a model fitted
   for that source.
4. The viewer switches mode and source live, without re-analysing.

Non-goals: new detector models; changing the AF-box mode's box features; per-class tuning.

## Library (r52-sharplib)

### Seeded subject finder

```c
SHARP_API int sharp_subject_rgb_seeded(const uint8_t *rgb, int width, int height, ptrdiff_t stride,
                                       const int box[4], const uint8_t *seed, sharp_subject *out,
                                       uint8_t *mask);
```

- `seed` is a width x height prior mask (255 = likely subject, 0 = unknown). NULL means box-seeded,
  exactly as `sharp_subject_rgb`, which becomes a thin wrapper.
- With a seed, the foreground colour model comes from the eroded seed core instead of the box core. The
  region outside the dilated seed forms the background model. The seed replaces the box for seed choice,
  the salient-blob fallback and the stuff rule. `box` still gives the scale.
- Hybrid mask = YOLO mask AND the seeded finder's mask, plus finder pixels inside the YOLO box that touch
  the core (thin parts YOLO trimmed). The occluder test is the finder's rejection inside the YOLO mask.

### Mask-aware sharpness features

```c
typedef struct sharp_subject_features {
    float es_c50_best, es_n50_best, ob_q25_best;   /* the sharpest zone of the subject */
    float es_c50_all,  es_n50_all,  ob_q25_all;    /* all qualifying subject tiles */
    int   tiles_q, tiles_total, zone[4];           /* zone: the sharpest zone, image px */
    float ms;                                      /* time spent, ms */
} sharp_subject_features;

SHARP_API int sharp_measure_mask_u8(const uint8_t *gray, int width, int height, ptrdiff_t stride,
                                    const uint8_t *mask, float iso, sharp_subject_features *out);
```

- The same v3 kernels as `sharp_measure_u8`: structure-tensor coherence, grain correction, the 16 tile
  grids and the same edge rules.
- A tile qualifies when at least half of it lies inside the mask dilated by 8 px, so the outline counts.
  Pixels outside that band are ignored inside the tile.
- The sharpest zone is the 2 x 2-tile cluster (about 320 px) with the highest median `es_c50`, over all
  grids; `*_best` are its features. The zone size is a tuning parameter (see Evaluation).
- A debug variant fills the existing `sharp_debug` per-tile layer, so the viewer's library view can show
  the subject's tiles.
- Deterministic; same ISA-path tolerances as the box features.

## r52 (Python)

- `field/subject.py`: `find_subject` keeps returning the YOLO result. A new `field/subject_cpu.py` wraps
  the two library calls through the existing `field/cppbox.py`-style ctypes binding (cross-platform:
  .so / .dll).
- `af_field.subject_work` computes, per frame, the features of every available source:
  - Camera: always (library only, about 30 ms).
  - YOLO: when the detector is available (GPU venv, or CPU onnxruntime).
  - Hybrid: when YOLO is.
  - Per source: the existing `focus_abs.SUBJECT_KEYS` features on that source's mask (the AF-box mode's
    subject stage) and the `sharp_subject_features` (the Subject mode).
  - Column prefixes: `fa_s_` stays YOLO; `cs_` is Camera; `hs_` is Hybrid; the Subject-mode features are
    `<src>_sm_*`.
- One decode per frame: the subject region's grey decode is shared by all sources, and the RGB region
  decode is shared by Camera and Hybrid.
- Journal rows (`field/_viewer/subject.jsonl`) carry every source's features plus a `sources` list, so a
  later run adds a missing source (for example YOLO on the GPU machine after a Camera-only laptop run)
  without redoing the others. `det_complete` checks per source and also checks `s_model` (fixing today's
  gap where a model change is not re-run).

## Models

- **AF-box mode, per source**: today's rule (contrast band, then the `p_bird` subject stage), with
  `P_COEF` refitted for each source's masks. The YOLO coefficients stay as shipped.
- **Subject mode, per source**: logistic `p = sigmoid(b0 + b1*es_c50_best + b2*es_n50_best + b3*ob_q25_best
  + b4*missing)`, bands at the same cuts (sharp >= 0.8, likely >= 0.5). No subject (conf 0): band
  `nosubject`, which filters like `unsure`.
- Coefficients live in `field/cppmodel.py` beside the current ones, one set per source and mode, fitted by
  a new `analysis-scripts/focus_abs/subject_mode.py`.

## Evaluation (before anything ships)

On the 249 rated frames, leave one burst out, cluster bootstrap over bursts:

1. Subject mode for each source: accuracy, AUC, sharp kept and wrongpart caught. The 8 lagged-box frames
   are listed one by one: recovered or not.
2. Sharpest zone against all tiles (goal: the zone version), and zone size 1x1 / 2x2 / 3x3, chosen on
   the unrated frames' agreement with the AF-box mode where the box sits on the subject, not on ratings.
3. Baseline: the subject's bounding box fed to today's `sharp_measure_u8`, to show whether the mask-aware
   call earns its place.
4. AF-box mode with each source's refitted `P_COEF`.
5. Report every number, including losses. The rated frames have been scored 8 times already, so treat
   small wins as optimistic.

The rating semantics fit Subject mode: the user rated whether the subject is sharp, so a lagged box with
a sharp subject is labelled `sharp`.

## Viewer

- Toolbar: **Rating: AF box | Subject** (key `M`) and **Source: Camera | YOLO | Hybrid** (key `S` cycles
  them), remembered in localStorage. A source that has not been computed is greyed out, with the reason in
  its tooltip (detector not available, or still running).
- The grid bands, filters, ★ burst pick and sort follow the active mode and source; the server sends all
  six bands per frame, so switching is instant.
- AF panel: both modes' bands for the active source, e.g. "AF box: soft · Subject: sharp (box lagged
  1.4 box sizes)"; a line for each other source's band when it disagrees.
- Overlay: the active source's mask outline (Camera orange, YOLO cyan, Hybrid green); in Subject mode
  also the sharpest-zone rectangle. The library view in Subject mode shows the subject's tiles and heat
  map instead of the box's.
- Progress: the detector pass computes Camera for all frames first (fast, cursor-first), then YOLO and
  Hybrid. Two bars as today, the second labelled by source.
- Ratings snapshot (`POST /api/rate`): records mode and source along with the features.

## Cross-platform and speed

- Camera works on any Windows or Linux CPU with no GPU and no onnxruntime; it is the default source when
  no detector is available.
- The cost per frame is about 30 ms (finder) plus 5-10 ms (mask features) per source, on top of YOLO for
  YOLO and Hybrid.
- No AMD-specific code. The library is built for Zen 5 first, with portable fallbacks as today.

## Testing

- Library: unit tests for the seeded finder (seed NULL reproduces `sharp_subject_rgb` bit for bit;
  synthetic two-colour subject with an occluder bar) and for the mask features (a mask equal to a box
  reproduces the box features within tolerance; a blur series inside a mask is monotone).
- r52: equivalence of the viewer's journal rows with an offline run for every source, and the Subject
  mode evaluation script above.
- Viewer, headless Chrome on a test port with scratch state: switching mode and source updates the
  grid, panel and overlay without reload; greyed-out sources; no console errors; no scroll bars at
  1920x1080 and 1366x768.

## Open points

- The zone size and the 50 % tile-coverage rule are set in evaluation step 2.
- If Subject mode with Camera stays far below YOLO, it still ships (the user wants all three), with its
  measured accuracy stated in the viewer help.
