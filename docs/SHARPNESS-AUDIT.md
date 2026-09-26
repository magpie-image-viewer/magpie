# Sharpness-measure audit: which conclusions rest on noise-sensitive focus scores (2026-09-25)

Read-only audit. No script, CSV or findings file was changed. Scratch code is in the session scratchpad
(`strip_noise.py`, `es_noise.py`); it imports `af_bird.py` and `field/sharp.py` read-only. No key file, blind-ID map or raw
image was opened.

## 1. Bottom line

- **The af_field edge-steepness score (`es`, `es_rel`, `verdict`, and everything derived from them) carries no screen or
  park *finding*.** Every place it is used in a park report is either a side remark, a supporting check next to the lens
  tag or a blind eye check, or the choice of a reference image for the raters. What *is* exposed is the tool claim that
  the score "works within a burst" on real CR3s (F29, `AF-FIELD-TOOLS.md`, `VIEWER-HANDOFF.md`). That claim was
  validated only on screen stills at ISO 800–2000 with high-contrast cartoon edges. It was never tested on a noisy frame,
  and it fails exactly in the defocus range that matters in the field.
- **The af_bird dot-strip focus (`dot_sharp` → `ruler_profile` → `focus_on_ruler` → `z_focus_mm`, `focus_err_mm`,
  `focus_err_dof`) carries most of the screen findings** (F2–F8, F10–F12, F14, F16, F19, F21, F23, F24, F26, F28). Its
  exposure is low: every screen batch with a known ISO was shot at ISO 800–2000. The strip is a full-contrast black and
  white dot pattern whose focus peak stands at about 9× the profile median. A synthetic test with noise up to
  12 grey levels moves the located focus by less than 0.7 mm (95th percentile). The strip also agrees with the
  camera's own lens-distance tag at r = 0.98–0.995 in every batch.
- **`sharp_screen` (Laplacian on the barcode band) and `box_lapn` / `ring_lapn` carry no conclusion.**
- **The one live dependency in the blind park results** is that 57 of the 87 stage-2 reference (REF) images were
  picked by the highest `es_rel` in t0−8…t0−1. In those bursts the median ISO is 2,400–5,000, and up to 12,800. The
  primary does not use the REF in its share, but the REF anchors the raters' "sharp" criterion. The perched report's C1
  bracket also assumes that the REF frames were really sharp.

## 2. The measures and how noise acts on each

### 2.1 Class A: af_field edge steepness (`field/sharp.py`, `field/burst.py`)

- `es` is the median of |grad| / local range over the top 10 % gradient pixels whose 21-px local range is at least
  25/40/60 grey levels (`field/sharp.py:94-107`, `:139-162`). The docstring says sensor noise is excluded by the range
  floor (`field/sharp.py:8-10`). That holds only when noise is small compared with the floor. Near a low-contrast edge,
  the range passes the floor, and then the top-10 % gradients are noise spikes.
- **Re-derived here** (`es_noise.py`: an erf step edge, 300×300 box, Gaussian noise; es60, falling back to es40):

  | contrast | noise σ | es at edge width 3 / 5 / 8 / 12 / 20 / 30 px |
  |---|---|---|
  | 100 | 0 | 0.228 / 0.174 / 0.120 / 0.086 / 0.064 / 0.056 |
  | 100 | 2 | 0.255 / 0.182 / 0.126 / 0.098 / 0.088 / 0.093 |
  | 100 | 5.6 | 0.247 / 0.184 / 0.144 / 0.134 / 0.148 / 0.166 |
  | 60 | 5.6 | 0.253 / 0.202 / 0.184 / 0.181 / 0.194 / 0.236 |
  | 200 | 5.6 | 0.328 / 0.231 / 0.165 / 0.128 / 0.112 / 0.121 |

  This matches the main session's figures. With σ ≈ 5.6 (ISO 12,800 in the embedded JPEG), es stops falling at about
  8–12 px of blur and then rises. The failure scales with contrast/noise: a 200-level edge still falls to 20 px.
- **What that means in DOF units.** On the 8192-px embedded JPEG the pixel pitch is 36/8192 = 4.4 µm. A defocus of
  DOF/2 gives a blur circle equal to the CoC, 0.03 mm, which is about 7 px. This holds for any lens and distance, because
  DOF is defined by the CoC. An in-focus edge reads about 5 px wide, 1 DOF off is about 14 px, and 3 DOF off is about
  40 px. **So at ISO 6,400–12,800, "in focus" versus "1–3 DOF off" is the flat or rising part of the curve.** A burst
  that is soft throughout gets es_rel ≈ 0.8–1.0 and is rated sharp.
- `es_rel` = es / the burst's 75th percentile, and `sharp` means es_rel ≥ 0.75 (`field/burst.py:71-72`, `:284-297`,
  `:312-321`). A relative score cannot flag an all-soft burst. The `ref_low` flag (`field/burst.py:374-377`) compares
  against the folder median, which is itself mostly noisy frames in park1.
- **Park1 check** (`field/park1/frames.csv`, single-box frames): the sharp share is 0.82 / 0.83 / 0.81 / 0.88 / 0.89 in
  the ISO bands ≤ 800 / ≤ 1,600 / ≤ 3,200 / ≤ 6,400 / ≤ 12,800. It rises with ISO. The median es is 0.238 → 0.191.
  R52_6466 (ISO 12,800, f/7.1) has es 0.209, es_rel 1.02, verdict `sharp`, floor 60.
- `ring_es`, `ring_rel`, `bg_ratio` and `bg_rel` use the same edge statistic on the ring, so they inherit the same
  failure. `mb` / `mb_ex` compare es across four direction bins. Noise spikes are isotropic, so on a noisy, defocused box
  the bins equalise and `motion` is suppressed rather than faked. `smear_px` is kinematic and unaffected. `box_lapn` /
  `ring_lapn` (RMS Laplacian / std) rise with noise directly.
- Not in scope, but checked: the frozen-box test uses grey changes above 6 levels in 32×22 preview cells
  (`field/burst.py:185-197`). Averaging over a ~50×50 px cell cuts σ = 5.6 to about 0.1, so noise can't trip it.

### 2.2 Class B: af_bird Laplacian measures (`af_bird.py`)

- `dot_sharp` = RMS Laplacian / mean over one strip bin (`af_bird.py:558-567`). `ruler_profile` computes it in 64 bins
  across the strip (`:540-555`). `focus_on_ruler` takes the smoothed argmax, requires the peak to be at least 1.4× the
  median, and refines the peak with a log-parabola (`:585-603`). `depth()` turns that into `z_focus_mm`,
  `focus_err_mm`, `dof_mm` and `focus_err_dof` (`:720-730`). Every screen "in focus", "soft", "focus lag" and "mm
  behind" number comes from here.
- Why noise hurts it much less than es: the strip is black/white dots at full contrast. Noise adds roughly the same
  Laplacian energy to every bin, which raises the median, not the location of the peak. The danger would be more
  `flat` readings, not a wrong focus position.
- **Re-derived here** (`strip_noise.py`: 12-px random dots, black 20 / white 225, 64 bins over ±50 mm of depth, a blur
  of 6.8 px per DOF/2, 20 draws per cell):

  | noise σ (grey levels) | flat readings | \|focus error\| median / 95th pct, at focus −20, 0 and +25 mm |
  |---|---|---|
  | 0 | 0/60 | 0.08–0.20 / 0.30–0.35 mm |
  | 2 | 0/60 | 0.08–0.13 / 0.16–0.32 mm |
  | 5.6 | 0/60 | 0.13–0.22 / 0.32–0.45 mm |
  | 12 | 0/60 | 0.10–0.31 / 0.40–0.66 mm |

  This is idealised: Gaussian blur, no in-camera noise reduction, no monitor grid. Real evidence points the same way:
  strip peak/median 9.0 in batch 15 (`AF-BATCH15-VALIDATION.md:30`), perched strip SD 2.2–3.8 mm (F26, F28), and strip
  vs lens tag r = 0.98–0.995 (`AF-FIELD-TOOLS.md:208`; F27, `AF-FINDINGS.md:163-166`).
- `sharp()` = RMS Laplacian / std over the barcode band (`af_bird.py:529-537`), stored as `sharp_screen` (`:634`). It is
  printed only in `bird_summary.txt` as "screen sharpness after/before takeoff" (`af_bird.py:1032-1034`). The one report
  use is `AF-THEORIES.md:112` (T5 focus hunting "untestable here", flat-screen batch).

## 3. ISO per batch (from existing CSVs; no raw decoded)

Source: `analysis-scripts/field/val/<batch>/frames.csv` (the blind af_field runs of the screen batches, column `iso`), plus
`field/park1/frames.csv` and `field/gdrive0924/frames.csv`. `bird_frames.csv` and `bird_cache.json` don't carry ISO.

| Batch | Stills | ISO min / median / max | f-number | Used by |
|---|---|---|---|---|
| batch4 | 3,589 | 800 / 800 / 800 | 1.4–1.6 | F10, F14, F16, F21 |
| batch5 | 1,332 | 800 | 1.4 | F14, F16 |
| batch6 | 584 | 800 | 1.4 | F12, F14 |
| batch7 | 2,947 | 800 | 1.4–1.6 | F11–F13, F15, F18, F26 |
| batch10 | 1,692 | 1,600 / 1,600 / 2,000 | 1.4 | F23 (withdrawn part), F26 |
| batch11 | 4,781 | 1,250 / 1,600 / 1,600 | 1.4 | F23, F24, F26 |
| batch12 | 3,124 | 1,600 | 1.4 | F23, F26 |
| batch13 | 5,100 | 1,600 | 1.4–1.6 | F23, F24, F26 |
| batch14 | 5,653 | 1,600 | 1.4 | F24, F26 |
| batch15 (M JPEG) | 2,484 | 1,600 | 1.4 | F18, F25, F26, F28 |
| batch3, batch_tmp_displaytilt, batch4_more_tilt | 2,185 / 1,516 / 258 | **not in any CSV or cache** | – | F1, F4, F9, F17, F21, F22 |
| park1 (field) | 7,389 | 100 / 3,200 / 12,800; 59 % ≥ 3,200, 31 % ≥ 6,400 | 5.0–10 | all FIELD-PARK1-* |
| gdrive0924 (field) | 541 | 100 / 4,000 / 12,800; 44 % ≥ 6,400 | 2.8–16 | F29, `AF-FIELD-TOOLS.md` phase 2 |

The three unknown batches are the same indoor RF 50 f/1.4 set-up and are most likely ISO 800 like batch4. One
`exiftool -ISO` call per batch on the SSD would settle it.

Park subsets: the primary takeoffs (`analysis-scripts/park1/phaseB/bursts_primary.csv`) have median ISO 5,000 at TS −2
and 2,375 at TS +2, with a maximum of 12,800 in both. The H2 V1 stretches (16 stretches, 186 frames) have median ISO
2,500: 42 % of frames are at ≥ 3,200 and 12 % at ≥ 6,400. By lens-report set (`park1-lens/inv_bursts.csv`), the
median ISO is 3,200–6,400, and 27–58 % of bursts are at ≥ 6,400.

## 4. Did the screen validation of `es` cover noisy frames? No.

- `analysis-scripts/fieldlib/validate_screen.py` joins af_field's blind output with af_bird's strip ground truth,
  `err_box_dof = (z_focus − z_box) / (DOF/2)` (`analysis-scripts/fieldlib/validate_screen.py:69`). It has no ISO or noise stratum (grep finds
  no `iso`). Its 31,286 stills are exactly batches 4–7 and 10–15, and 1,692 + 4,781 + 3,124 + 5,100 + 5,653 + 2,484 +
  3,589 + 1,332 + 584 + 2,947 = 31,286. **The ISO range covered is 800–2,000**, a one-stop contrast that the per-batch
  AUCs don't separate from the page and layout changes.
- The content is a vector cartoon with high-contrast edges on a bright monitor. In that regime es falls monotonically
  out to more than 5 DOF/2 units: median es 0.244 at ≤ 0.5 and 0.093 at > 5 (`field/validation/screen_validation.txt`,
  calibration block). That is the clean curve of §2.1 and says nothing about σ ≈ 5.6 on feathers.
- The ground truth is itself the class B strip. That is acceptable at these ISOs, because the strip is independently
  validated by the lens tag.
- The report does name the gap: "The field adds extenders, f/11–16 diffraction, other picture styles and ISO 12,800"
  (`AF-FIELD-TOOLS.md:225`). Its own field check already saw noise at work: median es 0.218 at ISO ≤ 800 against 0.176
  at ISO ≥ 6,400, and "noise edges in a dark night frame score high" (`AF-FIELD-TOOLS.md:286-287`). Yet it still lists
  "the within-burst ranking" under "Transfers" (`AF-FIELD-TOOLS.md:218`). The only real-burst support is gdrive burst
  198 (`AF-FIELD-TOOLS.md:290`), 4 frames at **ISO 800**.
- The screen AUC of 0.97 within a takeoff (`AF-FIELD-TOOLS.md:183`, `AF-FINDINGS.md:174`) is valid for the screen at
  ISO 800–2,000 only.

## 5. Conclusion-by-conclusion table

Classes: **A** = af_field es / verdict family; **B** = af_bird Laplacian strip or screen sharpness; **C** = lens
focus-distance tag (0x4058) or screen / box geometry only; **D** = blind agent ratings (Claude agents, not people). "Within" means a comparison
inside a burst or stretch, which is partly robust because noise and rendering are shared. "Absolute" means a level
compared across bursts, series or settings.

### 5.1 Screen findings (`AF-FINDINGS.md`)

| Finding (path:line) | Class | ISO | Comparison | Risk | Rerun needed |
|---|---|---|---|---|---|
| F1 box lag, freeze share, box loss (`AF-FINDINGS.md:48-51`) | C | 800 or unknown (batch3 / displaytilt) | – | none | – |
| F2 freeze is real (`:52-56`) | C, plus B for "lens moves 7.5 mm while head moves 80 mm" (`:54`) | 800 / unknown | within takeoff | low | none; optionally repeat the 7.5 mm with the lens tag (F27) |
| F3 lens focuses on box; reversal exception (`:57-58`) | B vs C (box geometry); the exception is also confirmed by the lens tag (F24 table) | 800–1,600 | absolute mm, cross-series | low | none |
| F4 miss changes sign with direction (`:59-61`) | B | 800 + unknown (displaytilt) | absolute mm, cross-layout | low | fill in the ISO of displaytilt / batch4_more_tilt |
| F5 soft within 150–290 ms (`:62`) | B (`focus_err_dof`, `af_bird.py:726-730`) | 800 | per takeoff | low | none |
| F6 takeoff type dominates (`:63-66`) | B (in-focus shares) + C (box loss, freezing) | 800 | cross-type | low | none |
| F7 head vs body box (`:67-74`) | B + C | 800 | cross-type | low | none |
| F8 frozen boxes, 81 mm off (`:76`) | B | 800 | absolute | low | none |
| F9 flat-screen sideways lag (`:80`) | C | unknown (batch3) | – | none | – |
| F10 approaching, no preset differed (`:81`) | C (loss, box lag) + B (focus lag, share in focus) | 800 | cross-series | low | none |
| F11 A/D no effect, batch 7 (`:82-86`) | B | 800 | cross-series | low | none |
| F12 batch 6 gain was noise (`:87`) | B | 800 | cross-series | low | none |
| F13 / F25 TS at twig (`:88-96`, `:146-150`) | C (`af_overlap`) | 800 / 1,600 | – | none | – |
| F14 no preset effect without twigs (`:97`) | B + C | 800 | cross-series | low | none |
| F15 twigs cost tracking (`:98`) | C | 800 | – | none | – |
| F16 Case Auto vs presets (`:99`) | B | 800 | cross-session | low | none |
| F17 box jitter (`:100`) | C | 800 / unknown | – | none | – |
| F18 occlusion lag, head/body switch (`:101-104`) | C | 800 / 1,600 | – | none | – |
| F19 strip vs lens distance (`:108-112`) | B vs C (the cross-check itself) | 800 | – | none | – |
| F21 approaching layout, body box, focus 50–60 mm in front (`:114`) | C + B | 800 | – | low | none |
| F22 second bird (`:115`) | C | 800 / unknown | – | none | – |
| F23 A/D −2 = +2 on erratic flight (`:119-124`) | B (in-focus share, mean \|error\| in mm) | 1,600 | interleaved blocks, absolute mm | low | optional: repeat the equivalence with the lens tag (F27), as done for F24 |
| F24 lead: A/D −2 hangs back after near-side reversals (`:125-145`) | B, replicated with C (lens distance column in the table) | 1,600 | per takeoff | low | none from this audit |
| F26 wobble real; no moiré / glare link (`:151-162`) | B + C (lens tag alternation); image grid amplitude for moiré | 800–2,000 | within takeoff | low | none |
| F27 lens focus distance tag (`:163-166`) | C (checked against B) | 800 / 1,600 | – | none | – |
| F28 M JPEG good enough (`:167-170`) | B (strip ok 96.3 %, perched SD) | 1,600 | cross-session | low | none |
| **F29 af_field sharpness "only works within a burst"** (`:171-180`) | **A**, validated against B | **screen 800–2,000; field 100–12,800** | within (screen AUC 0.97) generalised to the field | **high for the field-transfer part; low for the screen numbers** | noisy-frame validation (§6, items 1–2); reword "works within a burst" to "within a burst at low ISO, screen-validated only" |
| Recommendation 2, 4, 6 (`:187-197`) | via F23 / F24, F4 / F5, F26 | as above | – | low | – |
| Test 6 "unculled bursts … analysed with `af_field.py`" (`:231-232`) | A (planned) | field | within | **medium**: the plan would use a score that fails at high ISO | fix or validate es on noisy frames first, or rate blind |

### 5.2 Other screen reports

| Report / section | Class | ISO | Risk | Note |
|---|---|---|---|---|
| `AF-BATCH13-ANALYSIS.md` / `-VALIDATION.md` (in focus, \|error\|, overshoot) | B + C | 1,600 | low | underlies F23 |
| `AF-BATCH14-*` (stalls, post-reversal lag) | B + C (lens tag replication) | 1,600 | low | underlies F24 |
| `AF-BATCH15-*` (twig primary, M JPEG) | C (primary); B (JPEG strip quality) | 1,600 | none / low | – |
| `AF-WOBBLE-OUTLIERS.md` / `-VALIDATION.md` | B (strip profiles via `analysis-scripts/wobble/lib.py:30-40`) + C | 800–2,000 | low | the moiré test conditions on strip focus |
| `AF-FABLE-REVIEW.md`, `AF-VALIDATION.md` | B + C | 800–2,000 / unknown | low | – |
| `AF-THEORIES.md:112` (T5 "untestable", screen sharpness 0.9–1.0) | B (`sharp_screen`) | unknown (flat screen, batch 2/3) | none | the conclusion is "untestable" |
| `AF-FIELD-TOOLS.md:164-198` screen validation | A vs B | 800–2,000 | low as a screen statement | – |
| `AF-FIELD-TOOLS.md:211-225` "Transfers: … the within-burst ranking" (`:218`) | A | field untested | **high** | only support is a 4-frame ISO 800 burst (`:290`) |
| `AF-FIELD-TOOLS.md:277-293` gdrive blind check (es ≈ chance) | A vs D | median 4,000 | none: the negative result is, if anything, explained further by noise | – |
| `VIEWER-HANDOFF.md:77-82`, `:102`, `:109-110`, `:133` (stars, "best of burst", sharp %, defocus hint) | A | field | **high for user-facing use** | "ranks frames within a burst well (AUC 0.97)" is a screen-only claim; at ISO ≥ 6,400 "best frame" can be the noisiest soft frame |
| `FINDINGS.md`, `AF-SPEEDUP.md`, `CANON-AF-GUIDE-NOTES.md` | none | – | none | EVF, speed and guide notes |

### 5.3 Park field reports

| Report / section (path:line) | Class | ISO | Comparison | Risk | Rerun needed |
|---|---|---|---|---|---|
| `FIELD-PARK1-ANALYSIS.md:42-45`, `:293-303` H2 V1 "box sharpness follows the lens, best at lag 2" | A (es_rel ~ quadratic(fd), per stretch) + contact sheets by eye | median 2,500, 12 % ≥ 6,400 | within stretch | **low**: noise can only dilute R² and can't create a lag-specific peak; lag 2 matches the screen (F27) | optional: rerun restricted to ISO ≤ 3,200 |
| `:305-310` V3 \|Δes_rel\| grows with lens step | A | same | within burst | low | – |
| `:312-315` V2 "direction of single zig-zags can't be read from es" | A | same | within | low as a statement about es; don't read it as "zig-zags are not visible" | – |
| `:47-57`, `:322-400` H2 reversal rates, A/D and TS contrasts | C (lens tag, box geometry) | – | – | none | – |
| `:114-117`, `:412` "es_rel ≥ 1 on back-focused frames because the box holds background" | A (qualitative) | B126 etc. | – | none: the conclusion "not a head-sharpness score" stands; noise is a second cause the text doesn't name | add "and noise at high ISO" |
| `:523` / `analysis-scripts/park1/stage2.py:13`, `:127`: stage-2 REF = the rater's 1:1 sharp frame, **else max es_rel** | A feeding D | primary bursts median 5,000 (TS −2) / 2,375 (TS +2), up to 12,800 | anchor for the absolute rating | **medium-low** for the phase B primary (REF not in the share; null result; low power). 57/87 REFs came from es_rel (`analysis-scripts/park1/phaseB/posthoc.txt:7`). ISO differs by arm, so a soft-REF leniency could differ by arm | tabulate REF source × arm × ISO; blind re-rate the 57 es_rel REFs sharp/soft; sensitivity dropping bursts with a soft REF |
| `:759` H3 `rho_bg` (ring/box es vs lens distance) | A | dark 2,000–2,500 | within burst | none | reported as uninformative |
| `:761-835` H3 extremes classification (OBJ / BIRD) | D (unblinded analyst, by eye) + C | – | – | none from this audit | – |
| `:905-1312` §8 phase B primary, proposed F30 | D (+ A via REF) | as above | per takeoff | low apart from the REF item | as above |
| `FIELD-PARK1-PERCHED.md:53` (no REF; absolute rating, deliberately avoiding es_rel) | D | – | – | none | – |
| `FIELD-PARK1-PERCHED.md` E1–E3, C2–C5 (`:376-545`, `:683`) | D | park | – | low | – |
| `FIELD-PARK1-PERCHED.md:596-603` C1 bracket "pre-t0 0.59–0.66 vs 0.72" | D, with the bracket argument resting on REF frames "chosen for being sharp", and 57/87 REFs chosen by es_rel | primary bursts, median 2,400–5,000 | cross-set absolute | **medium** | same REF re-rating; recompute the bracket with only rater-chosen REFs |
| `FIELD-PARK1-PERCHED-VALIDATION.md:75-79` Q3 used a gradient-energy script (`sh.py`) on 22 of 36 bursts | D mixed with an A-like instrument | park | within burst | low: E1 0.740 without those rows, 0.745 without Q3 | – |
| `FIELD-PARK1-LENS.md` §0–§2, §4–§12 (steadiness, excursions, TS, burst starts) | C + D (blinded eye check `:289-331`) | median 3,200–6,400 | – | none | – |
| `FIELD-PARK1-LENS.md:183` "box es at peak / reference 0.81" and `:282-287` §6.1 "es is a weak per-episode indicator" (sens 0.60, spec 0.80) | A vs D | same | within burst | none: the conclusion is already negative; noise is a likely cause | – |
| `FIELD-PARK1-LENS.md:223` "image evidence: es_rel at frames 0–1 is 0.063 lower in off-starts" | A | same | within burst | low: side support for a lens-tag finding | drop or rerun at ISO ≤ 3,200 |
| `FIELD-PARK1-BOX.md` (detection, box states, `frozen` precision / recall) | C + D | park | – | none | – |
| `field/park1/bursts.csv` `sharp`, `sharp_of_tracked`, `first_drop_ms`, `ref_low` | A | park | within / absolute | **high if quoted**. No report quotes them as results, apart from the B17 `REF-LOW` example | don't use until es is noise-validated |

## 6. Reruns in order of value

1. **Validate or fix es on noisy frames, using data that already exist.**
   - Take in-focus screen crops (batches 7 and 13), add real ISO 12,800 noise (for example noise patches cut from flat
     sky in park1 frames), and rerun `validate_screen.py` per noise level. This is fast and needs no shooting.
   - Better: the phase B stage-2 ratings (635 frames) and the perched pass A ratings are blind "head sharp / soft"
     calls on park frames at ISO 100–12,800. Joined to af_field's `es_rel`, they give a real-content, real-noise
     ground truth. `FIELD-TEST-1.md:29` planned exactly this, and it was never done. Someone with key access has to do
     the join; this audit did not open the keys.
2. **Noise-aware es.** Estimate σ per crop (for example the MAD of the Laplacian in low-range areas) and raise the
   range floor to max(60, k·σ), or drop crops whose best edges lie near the noise floor (`nodata`). Then recheck the
   synthetic curve of §2.1 at σ = 5.6: es must fall monotonically to at least 30 px.
3. **Stage-2 REF audit** (item in §5.3): count REF source × arm × ISO, blind re-rate the 57 es_rel-chosen REFs, and run
   the phase B primary and the perched C1 bracket without bursts whose REF was soft.
4. **Reword the tool claims** in F29, `AF-FIELD-TOOLS.md:218` and `VIEWER-HANDOFF.md:77` to "screen-validated at ISO
   800–2,000; not validated on noisy field frames". Suppress "best of burst" stars when ISO ≥ 6,400 until item 1 is done.
5. **Fill in ISO** for batch3, batch_tmp_displaytilt and batch4_more_tilt, one `exiftool -ISO` per folder.
6. Optional, low priority: repeat F23's equivalence and F2's "lens moved 7.5 mm" with the lens tag (F27), so that no
   screen finding rests on the strip alone.

A screen batch shot at high ISO (the same monitor, lens and electronic shutter, with the monitor dimmed or a faster
shutter speed to force ISO 6,400–12,800) would test the strip and es together against the lens tag. Given §2.2 and the
existing lens-tag agreement, it is not needed for the screen findings. It becomes useful only if es is to be trusted in
the field.
