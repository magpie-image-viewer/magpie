# Where things stand

As of `fa754e3`, 2026-10-18.

**The scoring model (`merged12n`, the reference-exposure noise variant of `merged12b`) is provisional.** It was merged before the owner's held-out validation ratings (set `validation-2026-10-18`) were done. It is kept on main by the owner's decision; if the validation pairs fail it (kill rule: a paired 95 % CI entirely below 0 against `merged11z` in any set or ISO band), it is reverted. Its evidence so far is leave-one-scene-out on the earlier pair sets H, C, P and R. `merged14` (2026-10-19) replaces it on eagle's design: held-out pair agreement 80.3 % over all sets (H 82.9, C 91.0, P 95.7, R 72.4), numbers in `notes/eagle/2026-10-19-merged14-design.md`; the same kill rule applies against the validation set.

This page says what the runtime does today, which versions it is on, what is off, and what is open. It is a snapshot, not a history: the algorithm map is [viewer/ALGORITHMS.md](viewer/ALGORITHMS.md), the rules are [RULES.md](RULES.md), the story of each change is in `git log` and [../notes/](../notes/).

## The scoring chain for a CR3 frame

```mermaid
flowchart LR
    T["Target<br/>one AF box, or the user's box / mask"] --> A["Analysis pass<br/>RAW grey, Detail Contrast,<br/>RAW Edge Width, noise"]
    A --> F["Fusion Score<br/>(burst-centred two-stage, merged14)"]
    B["Burst advisories<br/>Registered Green Detail,<br/>Burst Octaves"] -.-> F
    F --> L["Level<br/>sharp / likely / soft / very soft"]
```

1. **Target.** A frame is scored on its target: its single camera AF box, or the box or mask the user selected (T or AutoSubject), whose rectangle is scored as if it were a single AF box. A frame with several AF points, manual focus or no AF data and no selection stays unrated and the page asks for a subject (`NO_TARGET_WHY` in `field/rawgate.py`).
2. **Analysis pass**, stored per frame and keyed by `CACHE_V`. The C++ library (sharplib, ABI 4, required) measures the box on a grey image made from the RAW (full crxfast decode with Box Shrink): Detail Contrast p and its 75th-percentile tile, and the RAW noise sigma. RAW Edge Width (read from the Bayer mosaic against the frame's own noise model, Frame Noise; no camera tables) and the edge-spread reading `es_n50` complete the inputs. RAW Detail was retired 2026-10-18: it had no weight since `merged12`, and the pass no longer computes or stores it.
2a. **Empty Target** (`field/emptytarget.py`, eagle's rule, 2026-10-18). The analysis pass also reads the structure the target's two green planes share (`raw_td`); when the folder is scored, a target whose shared structure is below 1.0 % of its level in every band (sky, a blank wall: *empty*), or too weak to tell from the noise (*noisy*), is **unrated**: level *No target* with the reason in the frame's note, no Fusion Score, not ranked, and out of the burst's terms and medians. It applies to the camera AF box, a user box and a subject zone alike. Run subject detection (T) to rate the frame on its subject. A target under 32 green-plane px a side, or a frame with no Frame Noise line, is not tested. Not merged: acceptance sheet pending. See [ALGORITHMS.md](viewer/ALGORITHMS.md), [empty-target.md](sharpness_algorithms/empty-target.md).
3. **Fusion Score** (`merged14`, 2026-10-19, replaces `merged13`; the paragraph below is the `merged12` baseline, `merged14` changes are in the list after it). `merged14` (spec `notes/eagle/2026-10-19-merged14-design.md`): Stage A is twelve terms: `z_fa_p`, `z_fa_tile75`, `z_x_E`, edge spread `les`, and the two Detail SNR terms `tdf` / `tdm` (the Empty Target band sums over their noise-only SD, from the frame's noise line, log10 floored at z 0.3), each with its noise interaction; Green Detail (`xrel`) and Burst Octaves (`bl`) left the score and are burst advisories shown in the Details; stage B has new coefficients and `K_SLOPE`; when the frame's Reference-Exposure Noise is below 1.70 (about ISO 1600 on the R5 Mark II; `merged14n`, 2026-10-20, replaces the EXIF ISO rule, notes/eagle/2026-10-20-noise-switch.md) the box terms `fa_p`, `fa_tile75`, `es_n50` come from the embedded JPEG box (z-scored with J5's mu and sd), sn_ref, `x_E` and the Detail SNR stay RAW. Older text: `merged12`, replaces `merged11z`, 2026-10-18. Stage A: a burst-centred term C over eleven readings (`z_fa_p`, `z_fa_tile75`, `z_x_E`, their noise interactions, Green Detail `xrel`, Burst Octaves `bl`, edge spread `les`); a missing reading contributes 0, a single frame has C = 0. Stage B: a blur width $\hat u$ in log2 sensor px from `Ln`, C and the burst medians of `z_fa_tile75` and `z_x_E` (`Ln` reads the frame's Exposure Noise `sn_ref` since `merged12n`: its Frame Noise line at a fixed reference exposure, flat inside a burst, no longer the box's own noise sigma; v2: inside a burst only `Ln` and C move $\hat u$, so the order follows C; the per-frame direct terms of the first merged12 draft scrambled it); $p_{blur3} = \sigma(2.405 (\log_2 3 - \hat u))$ is the logit's p and ranks the burst; the p shown is the chance of the Sharp level (`merged12p`, below). RAW Detail (`lum_r2post`, `lum_z2_log10`) is stored but has no weight (`merged.RAW = ()`). No JPEG pixel enters it. A two-feature JPEG model (J5) runs only when there is no RAW Box noise at all: not a CR3, a failed decode, or a box under 32 px; its level is sharp at 0.82, likely at 0.45, else soft.
4. **Burst advisories** (Burst Registration, on by default; since `merged14` not in the score): Green Detail (`xrel`) and Burst Octaves (`bl`) are computed when a burst is registered and shown in the Details as advisories. `MAGPIE_RGD=0` and `MAGPIE_BL=0` turn them off.
5. **Level and score.** Four levels, *sharp*, *likely*, *soft*, *very soft*, cut from fixed bands of an absolute score S, 0 to 100 (`merged27`, 2026-10-25): sharp at S 74 or more, likely at 45, soft at 28. $S = 100 \cdot 2^{-\max(0, e)}$, $e = u_{abs} - u_{lim}$: $u_{abs}$ is the frame's own blur (merged27, one-shot: the edge reading, or on the fallback path its own one-frame $\hat u$; the level never reads other frames, so a frame has the same S alone and in any burst); $u_{lim}$ is the body and lens limit, $\log_2\sqrt{0.9^2 + a^2} + 0.12 L_n$ ($a$ the Airy width from EXIF). The relative rule, the caps and the level sets are gone. A frame with no edge tile, Exposure Noise (`sn_ref`) above `SN_MAX` 13.11, or confirmed directional motion smear is ranked and capped at *likely* (score $S \le 73.9$, no graded penalty below the cap). The smear detector reads `box_mb` and `box_es_dirs` directly, so it caps with the Blur Meter off too; the Blur Meter's own `blur_px` >= 30 px also counts when the meter ran. Stage A is one weight set on every page (no registration-gated static-stack weights: one-shot rule). *Unsure* is only an errored frame; *nodata* stays. The shown number is S (no % sign); the chance of the Sharp level (`p_lvl`), `p_blur3` and the burst ranking `mg_rank` stay in the Details. J5 frames show no number; J5 honours the same caps (level at most likely). The burst ranking `mg_rank` is order only: C is Stage A centred within the burst, so the in-burst order is the order of the frame's own Stage A sum (the centring is one constant per burst); it never enters S or the level. Pair crops and zone rows read the same features as the AF box row (merged27 parity), so the same pixels take the same path and level. Until the registered-ROI work lands S reads the current target ROI.

In Subject mode (M) with a selected subject, the headline is the Fusion Score on the Subject ROI (the whole subject mask; the AF box is not an input; Subject ROI, `subject-roi` branch; the eye and head parts were dropped on 2026-10-19: 265 of 283 own ROIs on the part by agent label, but whole bursts sat on the wrong part), same model and cuts. The Subject Score (cuts 0.80 / 0.50) is the fallback.

The `merged12` weights were fitted on the owner's pair ratings (spec `notes/eagle/2026-10-18-merged12-spec.md`).

## Version constants

Bump the one that matches a change in values (see [RULES.md](RULES.md), "Numbers and models").

| Constant | Value | Module |
|---|---|---|
| `CACHE_V` | `c27` | `af_field.py` |
| `GATE_V` | `g23` | `field/rawgate.py` |
| merged `MODEL_V` | `merged32` | `field/merged.py` |
| pairscore `SCORE_V` | `ps12` | `field/pairscore.py` |
| `focus_abs.MODEL_V` | `fa4h` (`fa4g` with `MAGPIE_WRONGPART=1`) | `field/focus_abs.py` |
| `cppmodel.MODEL_V` | `lib3g16g` | `field/cppmodel.py` |
| `subject.MODEL_V` | `s4` (plus the model and `+fast` tag) | `field/subject.py` |
| `SM_V` | `m7` | `field/subject_cpu.py` |
| track `VERSION` | `t33` | `field/track.py` |
| `RGD_V` | `rgd7` | `field/regdetail.py` |
| `BL_V` | `rb1` | `field/bandladder.py` |
| pairs `VERSION` | `pr8-png` | `field/pairs.py` |

`CACHE_V` and `GATE_V` carry a tag for a non-default `MAGPIE_RAW_BOX_SHRINK`. ABI numbers: sharplib 4, crxfast 2.

## Ground truth and data sets

- **Pair ratings are the only ground truth** (owner decision, 2026-10-17). The 854-frame graded set is retired: no training, tuning or reporting on it. Agent labels are always labelled as agent labels.
- **Set H**: high-ISO focus stacks, 22 bursts, all ISO 6400 and above, human pairs.
- **Set C**: card focus stacks, 11 scenes, one lens, ISO 100 to 25600, human pairs; never used in a fit.
- **Set P**: AF-pulse field bursts, 12 usable of 19; for ranking only, never for the absolute level.
- **Set N**: near-miss absolute grades, 200 frames in 13 bursts, human grades.
- Evaluation is pair agreement per set and ISO band with a scene-level bootstrap, through `analysis-scripts/pairval/validate.py`. Details and baselines: [../notes/2026-10-17-nn-training-data-handoff.md](../notes/2026-10-17-nn-training-data-handoff.md).
- **Per-algorithm pages** (what each reading measures, where it is strong or weak by ISO band and content type): [sharpness_algorithms/README.md](sharpness_algorithms/README.md).

## Subjects and tracking

- Detector: YOLO11m-seg. It runs only on demand (T, AutoSubject), never in the default pass. The viewer default mode is `fast` (ncnn fp16 on a GPU, else the INT8 model on the CPU); `af_field.py` and the module default to `exact` when unset.
- Fast against exact (exact is a model, not human labels): fast keeps the subject on 99.5 % of frames but changes the Subject level on 8.6 %, and a 1 px mask change alone moves 4.2 to 4.7 %. Decision: keep fast. Parked: [../notes/2026-10-17-parked-subject-level-stability.md](../notes/2026-10-17-parked-subject-level-stability.md).
- Trackers: Detector Tracker (`combined`) with the networks on, else Template Tracker (`classic`). Landmark and Pan Diff are experimental; Crawl is deprecated and hidden. Nearest Subject picks the instance, Anchor Zone picks the zone.
- Subject mode scores the zone as a burst: the headline, level, rank and the Library View rows are the full Fusion Score over the registered zone crops (the burst advisories Green Detail and Burst Octaves, burst terms), merged at read time by `zone_merged`; frames without the subject are left out and counted. Not yet measured against pair ratings (the pair sets hold AF-box frames).

## Speed

- Merged, bit-identical: second detector session, detector warm-up when idle, burst measurements in the analysis pool, one-pass C luma kernel, C++ subject measurement kernels, SIMD track-peaks kernel, demosaic only where used, in-place tone mapping. A 50-frame bird burst tracks in 16.5 s against 33.95 s (median wall). Switches: `MAGPIE_DET_SESSIONS`, `MAGPIE_DET_WARM`, `MAGPIE_TRACK_POOL`, `MAGPIE_SUBMEASURE`. Source: [../notes/2026-10-17-away-run-plan.md](../notes/2026-10-17-away-run-plan.md), [../notes/2026-10-17-hawk-browse-handoff.md](../notes/2026-10-17-hawk-browse-handoff.md).
- Not merged, owner decision needed: zoomed-view prefetch (faster held-key paints, up to 900 MB of bitmaps); lossy track options (reusing the tracker's detection lost subject masks; a smaller detector input diverged).
- Open findings: the `libboxkern` Laplacian differs from numpy by up to 9.6e-9 although the kernels should be bit-identical; `/api/track` before a folder settles can differ run to run.
- The Library View image of a RAW frame is shown with the Carrier Notch and a capped Scoring Tone gain (display only: no score or measurement reads them, no version constant moved; `field/rawcrop.py` `box_grey(display=True)`).


## Off by default and experimental

- Off by default: the *wrong part sharp* level (`MAGPIE_WRONGPART=1`), Occluder Rejection, Blur Meter, AutoSubject, Defocus Cue.
- `merged32` (2026-10-26, owner: "Two boxes - okay"; spec `notes/eagle/2026-10-26-box-edges-dof.md`): Box Edges is the two-pass reading, the geometric mean of the 75th-percentile tile steepness at the 120 px and 240 px tile (sharplib `sharp_measure_tile`, additive, ABI stays 4; `cppbox.box_edges_2p`; columns `rb_es_q75_2p`, `lib_es_q75_2p`), read by level v3 on the RAW and the JPEG box, whose Box Edges lines `BE` / `BE_ONE` are refitted on it (u_geo stacks only, leave-one-scene-out). Bumps: `CACHE_V` c27, `GATE_V` g23, `cppmodel.MODEL_V` lib3g16g, merged `MODEL_V` merged32. Stage A's `fa_tile75` standardisation is not refitted. The heat map still shows the single-pass `es_q75`.
- `merged31` (2026-10-26, owner: "go with all three"; spec `notes/eagle/2026-10-26-strict-limit.md`): the level's system limit uses the physical diffraction scale `KD_LIM` 0.42 (the forward lines keep their calibration `KD` 0.6), a RAW Edge Width reading at its 0.40 px floor is censored at the calibration floor instead of tying at the floor's score, and a NaN Box Edges reading is capped like a missing one. Frames read stricter: more S below 100 and fewer ties at 100. Case 8 fails (known).
- Level v3 is on by default since `merged30` (`MAGPIE_LEVEL=off` is the `merged27` fallback for debugging; parts in `MAGPIE_LEVEL_PARTS`; Level Posterior in `docs/viewer/ALGORITHMS.md`). The burst rank is the competition rank of the shown S; equal scores share a rank and a frame with no S has none.
- Experimental pages: Pair Rating (Settings, Experimental).
- Names approved 2026-10-18: Burst Registration, Burst Octaves (the Region-Balanced reading since rb1), Green Detail, Target ROI. Noise Ceiling stays *(proposed)*: it is under review in the refit.

## Open and parked

- NN sharpness scorer: training data handed off ([../notes/2026-10-17-nn-training-data-handoff.md](../notes/2026-10-17-nn-training-data-handoff.md)); not in the runtime.
- Parked: Subject level stability under small mask shifts (2026-10-17); high-ISO noise research ([../notes/2026-10-15-parked-noise-research.md](../notes/2026-10-15-parked-noise-research.md)); full RAW pipeline for viewing, detection and tracking ([../notes/2026-10-11-raw-pipeline-parked.md](../notes/2026-10-11-raw-pipeline-parked.md)); Defocus Map view (removed 2026-10-18; the Defocus Cue stays in the Crawl Tracker; [../notes/2026-10-08-defocus-parked.md](../notes/2026-10-08-defocus-parked.md)), JPEG-guided masks ([../notes/2026-10-07-jpeg-guided-masks-parked.md](../notes/2026-10-07-jpeg-guided-masks-parked.md)), blind rater ([../notes/2026-10-07-blind-rater-parked.md](../notes/2026-10-07-blind-rater-parked.md)); TAPIR point tracker ([../notes/2026-10-06-tapir-parked.md](../notes/2026-10-06-tapir-parked.md)); motion tracker without a seed ([../notes/2026-10-03-motion-tracker-parked.md](../notes/2026-10-03-motion-tracker-parked.md)).
- Open for the owner (2026-10-18): two Pair Rating jobs, both prepared on branch `pairs-val-top4`: (1) the sharp-end top-up, 3 more pairs among the top 4 frames (1v4, 2v4, 3v4) on the 38 card and 12 AF-pulse bursts, set files `card-2026-10-17-ssd-top4.json` and `afpulse-2026-10-17-ssd-top4.json`; (2) the validation set, 40 held-out bursts, 6 answers each, `validation-2026-10-18.json` (mode `gapval`). Start commands are in `magpie-data/pair-sets/README.md`.
- Open for the owner: restart the live viewer for the speed-ups; rerate three AF-pulse bursts so set P can reach the trainer; two minor loading-spinner items (a 176 ms blink between seed and track; the target-mask size label is visible in blind mode).
- Staleness of the older docs: [../notes/2026-10-18-checkpoint-staleness.md](../notes/2026-10-18-checkpoint-staleness.md).

## Recently removed

| What | When | Commit |
|---|---|---|
| User fusion weights (Fusion weights card, Model Weights page, `fusion_user.json`, `weights_set`) | 2026-10-26 | branch `sparrow-retire-weights` (no version bump: S and the level are unchanged) |
| ResFiLM neural ranker (module, Library View row, `rf_*` fields) | 2026-10-17 | `216f766`, merged in `fdef109` |
| Clustered multi-point AF zone mode; no-target frames unrated | 2026-10-17 | `0d61da7` (`CACHE_V` c15, `GATE_V` g15) |
| Body-constant noise fallbacks (per-frame noise only) | 2026-10-17 | `18cb712` (`GATE_V` g14) |
| 854 graded set as ground truth | 2026-10-17 | owner decision, see Ground truth |
| The *soft* level (three levels) | 2026-10-13 | `c0d36ca`, merged in `8ee8074` |
| Noise Gate, Noise Anchor; JPEG features out of the CR3 score | 2026-10-11 | `971db56`, merged in `5ba7c78` |
| Automatic *wrong part sharp* level (now opt-in) | 2026-10-10 | `cc9394a`, merged in `f8846a9` |
| Point, Target and Eye trackers; Mask Check and Box Ellipse | early October | comment above `VERSION` in `field/track.py` |
| python and numpy box backends (sharplib required) | 2026-10-03 | `e515d53`, merged in `29206fa` |
| Camera and Hybrid subject sources; AF+Subject page mode | 2026-09-27 / 28 | [viewer/FOCUS-MODEL.md](viewer/FOCUS-MODEL.md) |

---

Rule: update this page in the same change that ships, retires or re-weights an algorithm.
