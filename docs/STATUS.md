# Where things stand

As of 2026-11-11, `merged38` scoring with the Sensor readout Camera row. The rules are in [RULES.md](RULES.md) and the algorithm map in [viewer/ALGORITHMS.md](viewer/ALGORITHMS.md). This page is a snapshot of what the runtime does today: versions, numbers, what is off, what is open. The history is in `git log` and [../notes/](../notes/).

**Keep it current.** Update this page in the same change that ships, retires or re-weights an algorithm, or moves a version constant. `python tools/check_status.py` fails when the version table below disagrees with the code; the `magpie-change` and `checkpoint` skills run it.

**Camera AF ring visual check** (owner: "check this handoff doc, implement these changes, I assume we'll need to dig through crxfast and sharplib, no?"): an opt-in experimental image-tools layer reads the optional crxfast ABI-2 export on demand. It draws tracked-box and raw-centre histories without changing the rated target, scoring, stored frame readings or model/cache versions. The EOS R7 ring (crxfast layout `r7`, unvalidated reverse engineering, eagle's decode in notes/eagle/KNOWLEDGE.md 5ck) gives the tracked area and raw centre of 128-byte records and the raw centre of 64-byte records, no target (owner, 2026-11-24: "yes, add the R7 fields too"); the newest area agrees with the AFInfo2 box within 70 AF image px in 22 of 26 sample files. The R5 Mark II's second ring (crxfast layout `112`, 112-byte records, unvalidated: 3,442 of 27,609 archive files, among them every file with MeasuredEV < 0 and every Manual Focus file) gives the tracked area only; 250 of those files have one, all one scene, within 71 AF image px of the AFInfo2 box, and the other 3,192 answer no history. Its raw point, target and focus distance stay null (not verifiable: no sample is stored in both layouts). The CTMD AFSamplingRate key is now read from those files too (it matched the stamp cadence within 10 % in 3,185 of 3,442; 60 over 30 Hz stamps in 167). The status text gives the newest sample's AF focus distance step (crxfast `focus_mm`, a step of the lens's distance table in mm: R7 128-byte records at +0x3e, unvalidated; R1/R5 Mark II-family 168-byte records at +0x58, equal to FocusDistanceLower in 1202 of 1494 sampled R5 Mark II files; null on the other layouts; owner, 2026-11-24, asked whether to show the R7 focus distance: "Yes"). Manual Focus frames of every body draw no ring and answer "Manual focus: no AF position to draw" (FocusMode from crxfast's metadata reader; owner, 2026-11-24, asked whether MF files should show the AF point, which barely moves there: "No"). With an older crxfast build that reads the R7 ring as sample times only, R7 files answer "no history". Raw-centre meaning and rotated/cropped/small-RAW geometry remain unverified; ages are relative to the newest ring sample, not shutter time. The existing AFInfo2 overlay is unchanged. Since 2026-11-04 the layer is gated behind Settings > Experimental > Camera AF ring (the row appears only after *Show experimental options* is turned on; off by default, kept in this browser): while the flag is off the image-tools button is hidden and the page makes no `/api/afring` request; the endpoint itself is unchanged (root-gated, display-only, on demand).

The layer suppresses aspect mismatches over 0.5%, missing margins, crop offsets or aspect code, and reported nonzero margins, crop offsets or aspect codes, as well as positive cropped dimensions that differ from the AF-image dimensions. Missing crop metadata is explicitly incomplete; even a zero-valued report does not verify geometry. Layouts identify fields the camera did not record; identical raw-only positions share an age-and-count label, never a connecting line.

Multi-image RAW Burst CR3s: only the first CTMD sample is read; its association with later images is unverified.

## The scoring chain for a CR3 frame

```mermaid
flowchart LR
    T["Target<br/>the camera AF box, or the user's box / mask"] --> A["Analysis pass (RAW)<br/>Box Edges (two-pass), Spectral Cutoff,<br/>RAW Edge Width, Detail SNR, Frame Noise,<br/>motion smear"]
    A --> L["Level v3<br/>blur u (log2 px) from the readings,<br/>limit u_lim from pixel pitch, f-number, noise"]
    L --> S["Score S = 100 · 2^-max(0, u - u_lim)<br/>level: sharp / likely / soft / very soft"]
    S --> R["Burst rank = rank of S<br/>(ties share)"]
    B["Burst advisories<br/>Green Detail, Burst Octaves, Edge Steepness"] -.->|shown only| S
```

1. **Target.** Every algorithm reads the box or mask the frame is rated on: its single camera AF box, or the box or subject mask the user selected (Box, Subject or Auto mode, M). A frame with several AF points, manual focus or no AF data, and no selection, stays unrated and the page asks for a subject. **Empty Target** leaves a target with no shared green-plane structure (sky, a blank wall) unrated.
2. **Analysis pass**, stored per frame and keyed by `CACHE_V`. sharplib (ABI 4, required; builds that lack `sharp_measure_tile` or `sharp_measure_tiles_nf` are refused at start, `field/cppbox.py` `REQUIRED_EXPORTS`) and crxfast (ABI 2) measure the target on the RAW Box grey (full crxfast decode, Box Shrink, Scoring Tone). The readings:
   - **Box Edges**: the 75th-percentile tile steepness, the geometric mean of the 120 px and 240 px tile passes (`merged32`), read on the RAW Box at every noise level (`merged33`: the JPEG Box Switch is retired); a pixel enters the two passes only when its local range reaches the Noise Range Floor, the range the frame's own noise reaches at its grey (`merged34`).
   - **Spectral Cutoff**: G1 x G2 cross-spectrum cutoff.
   - **RAW Edge Width**: Gaussian edge sigma in px, used only when the fine band is detected.
   - **Detail SNR**: the fine band, z_f = 10^tdf.
   - **Exposure Noise** (`sn_ref`): from the frame's own Frame Noise line and Dark Strip; no camera tables. Since `GATE_V` `g27` (owner, 2026-11-11: "Fix all of them, cache rebuilt is cheap, check how the scores react.") the noise-only SD behind the Detail SNR and the Empty Target bounds reads the noise variance where the level is (`emptytarget.noise_var`, the level moments `m4` and `s4` of the reading).
   - **Motion smear**: `box_mb`, `box_es_dirs`.
3. **Level v3** (`field/levelv3.py`, default since `merged30`; `MAGPIE_LEVEL=off` is the `merged27` debug fallback):
   - Each reading gives a blur estimate through its own calibrated line. The posterior over u (log2 sensor px, equal-disc diameter) gives u2.
   - The RAW Edge Width bounds it: u = min(u2, u_ew), censored at the calibration floor. Since `merged37` (owner, 2026-10-28: "Implement Floor cliff, H1-a, F5") a reading at the 0.40 px floor keeps the bound too (u = min(u2 pulled to the floor, max(u_ew, u_floor))), so a narrower edge reading never reads blurrier: the floor cliff (S 17 at ew_s 0.400 against 92 at 0.405, eagle's review) is gone.
   - Input guards (`merged36`, `levelv3.gate`): a Spectral Cutoff at its 1/128 c/px floor with c_zc < 0.5 is left out (PIN guard: the content line was fitted on c_zc >= 1.25 and read such frames as S 100), and on a texture-only target a cutoff below the fine band (0.08 c/px) leaves the RAW Edge Width out (Texture Width Gate). Owner, 2026-10-28: "51200 ISO flips - eh, if lower ISO frames turn out better - worth it. As I stated, we limit the workable range between 12800 and 25600, that's roughly where the detail turns to mush."
   - The limit is u_lim = log2 hypot(0.9, 0.42 · Airy) + β Ln (physical diffraction scale, `merged31`).
   - **RAW Detail** (part `rd`, **on by default since `merged38`**; owner, 2026-10-28: "re-add raw details to the algorithm stack, let it run on plain non textured subjects" (merged37, off) and "Turn on the rest of the rd improvements, turn it on in the main score" (merged38)): `lum_z2_log10` joins the posterior on a plain target only (no Box Edges reading and c_zc < 1.25), beside another reading; it never rates a frame on its own. Its line is a Tobit fitted on the 439 plain zone reads of the texture ladders the level applies it to (agent labels, 6 targets): every read enters with its value, detected (z2 >= 3 null sd = 5.82) or not, and only a read at the stored floor (z2 0.3) as censored, so there is no step at the detection test; the line is read at Ln clamped to 2.0, its fit range. Its scatter in u is about 10.6 log2 px, so its weight is tiny. merged37's line, fitted on the detected reads only, read a just-detected z2 as blur (eagle); that penalty is gone. The evidence that the reading carries defocus information stays weak (slope CI [-0.003, 0.172] on 6 targets, the kill rule fires narrowly; `notes/2026-10-28-merged38.md`). The Inspector shows RAW Detail as a score row with weight, contribution and bar on plain targets.
   - Parts (`MAGPIE_LEVEL_PARTS`): split, content, ew, smear, unmeas, diffr, rd are all on by default.
4. **Score and level.** S = 100 · 2^-max(0, u - u_lim). It is one-shot: S never reads another frame. Bands: sharp at 74, likely at 45, soft at 28, else very soft.
   - Confirmed motion smear caps a frame at *likely* and holds it at Soft or better. Smear counts with the Blur Meter off.
   - A texture-only target (no Box Edges tile: `fa_tile75` missing) is not capped since `merged35` (owner, 2026-10-28: "uncap the texture only frames, let them rise to sharp. I'll review more shots and see if anything is failing egregiously."): it is scored from its Spectral Cutoff, RAW Edge Width and Detail SNR and may read Sharp. Since `merged36` the two input guards above apply to it.
   - A frame with no fine band, no smear and no Spectral Cutoff reading is *not measurable*: no S, no rank, level `noedge`.
   - Above the noise clip, a frame without a detected fine band is *noise-limited*: no S, no rank, level `unsure` (`merged34u`).
   - **Unsure** (owner, 2026-10-27: "Unsure is okay. I think we need to change the logic a bit and avoid the no-edge/noise uncalibrated and all that stuff and instead just show "Unsure" and elaborate the reason in the help message. But yeah, unsure is fine unless other algos can determine is better."; "Unsure for all can't-rate states."): the page shows every can't-rate state (not measurable, noise-limited, no reading, errored, no target, no subject, no data) as one level, *Unsure*, with the reason and what would make it rateable in the note and the tip; one *Unsure* filter chip finds them all. No other algorithm rates them (eagle's low-noise study: none beats Box Edges).
   - The JPEG-only J5 model scores files with no RAW reading (not a CR3, a failed decode, a box under 32 px). Its level is at most *likely* when capped. It shows no number.
5. **Burst rank** = the competition rank of the shown S (1, 1, 3). There is no other ranking formula and no tiebreak. A burst that is fully in focus reads 100 and rank 1 on every frame (owner, 2026-10-25).
6. **Burst advisories.** Green Detail, Burst Octaves (Burst Registration) and Edge Steepness are shown in the Details and never enter S or the rank. `MAGPIE_RGD=0` and `MAGPIE_BL=0` turn the first two off.
7. **Inspector, Algorithms panel** (owner, 2026-10-27: "please add the coloured bars, the weight, all that stuff like we had before"): the score rows are the readings level v3 reads (Box Edges, Spectral Cutoff, RAW Edge Width, the Detail SNR gate, RAW Noise, Level Cap), each with its weight and its contribution to S in log2 sensor px on one fixed −3..+3 bar (`levelv3.breakdown`: precision shares of the posterior, the RAW Edge Width alone when it binds the min, RAW Noise's rise of the limit, the cap's change of S; the rows sum to u_lim − u). Display only: computed beside `level_of`, S, the level and the rank are unchanged, no version constant moved. Edge Steepness is listed with the advisories. Since 2026-10-28 (owner debug package 96c1: a subject box on plain cardboard at ISO 25600, S 73.9, every row but RAW Detail and Fourier read off) a box with no Box Edges tile keeps its rows, weights and contributions; the rows are off only with no box reading at all.

In Subject mode the same chain runs on the Subject ROI (the whole subject mask, or a user box). Burst Registration of the zone crops feeds only the advisories.

## Version constants

Bump the one that matches a change in values (RULES.md, "Numbers and models"). `tools/check_status.py` reads this table.

| Constant | Value | Module |
|---|---|---|
| `CACHE_V` | `c32` | `af_field.py` |
| `GATE_V` | `g27` | `field/rawgate.py` |
| merged `MODEL_V` | `merged38` | `field/merged.py` |
| `cppmodel.MODEL_V` | `lib3g16h` | `field/cppmodel.py` |
| `focus_abs.MODEL_V` | `fa4h` | `field/focus_abs.py` |
| `subject.MODEL_V` | `s4` | `field/subject.py` |
| `SM_V` | `m8` | `field/subject_cpu.py` |
| track `VERSION` | `t37` | `field/track.py` |
| pairscore `SCORE_V` | `ps14` | `field/pairscore.py` |
| pairs `VERSION` | `pr8-png` | `field/pairs.py` |
| `RGD_V` | `rgd7` | `field/regdetail.py` |
| `BL_V` | `rb1` | `field/bandladder.py` |

Notes:
- `CACHE_V` and `GATE_V` carry a tag for a non-default `MAGPIE_RAW_BOX_SHRINK`.
- merged `MODEL_V` carries the level v3 parts (`+v3:split,...`).
- `focus_abs.MODEL_V` is `fa4g` with `MAGPIE_WRONGPART=1`.
- ABI numbers: sharplib 4, crxfast 2.
- crxfast opens CR3 files natively since 2026-10-26 (crxfast 33a501d): LibRaw is no longer a dependency of the library; `-DCRXFAST_LIBRAW_REFERENCE=ON` fetches LibRaw 0.22.1 only for the `crxbench` reference tool. The decoded pixels are the same.
- The JPEG path is retired (`merged33`, `GATE_V` g25, `CACHE_V` c30; owner, 2026-10-27: "Alright, retire the JPEG path."; design and numbers `notes/eagle/2026-10-27-own-render.md`). Every CR3 frame with a RAW reading reads its RAW Box for `fa_p`, `fa_tile75` and `es_n50` at every noise level; the JPEG Box Switch below Exposure Noise 1.70, the JPEG Tone Gate and the Noise Route are gone, and level v3's JPEG offsets no longer apply to a CR3 frame. The embedded JPEG box is measured only for a frame with no RAW Box (the J5 fallback: not a CR3, a failed decode, a box under 32 px); a frame with a RAW Box stores `lib_*` NaN with `lib_skip` 1 and its `fa_*` box columns from the RAW Box. Since 2026-10-27 (owner: "JPEG code - ensure that it only fires for JPEG images."; `cppmodel.MODEL_V` lib3g16h, track `VERSION` t36, pairscore `SCORE_V` ps14) a Subject zone or Pair Rating crop (`track.measure`) defers its JPEG box the same way (`boxbackend.LazyBox`, `finish_box`): on diag + bif (166 frames, 154 zones) the JPEG box is measured 0 times in the first pass and 0 times for the zones (154 times for the zones before). The unreachable switch code is gone (page `boxWord`, `boxTip`, `BOX_SRC_TIP`; `jpeg_reject` pass-throughs; `cppbox.u8_percentiles`), and `cppmodel.classify_row` keeps the Fusion Score's `noedge` / `unsure` verdict, so the old fa4 subject model can no longer rate a frame level v3 could not measure. What still reads the JPEG of a CR3 frame, on purpose: the Blur Meter and the box edge anisotropy (`box_mb`, the smear cap), the preview descriptors and thumbnails, the subject detector and trackers, and the on-demand focus map and Inspector `dec=jpeg`.
- The imgcore facade and the monolib (one library over sharplib and crxfast, `field/facade.py`) were reverted on 2026-10-27 (owner: "revert the monolib efforts then, not worth it to keep the extra complexity. Monolib, facade, all can be reset."): about 0 ms on the first pass, and LTO gave nothing either. The viewer reads through sharplib and crxfast directly; see `notes/2026-10-27-monolib-dropped.md`.

## Ground truth and the numbers

- **Labels.** The owner's ratings are the only ground truth:
  - pair picks, sets H (high-ISO stacks), C (card stacks) and P (AF-pulse bursts): 1478 decided pairs;
  - eye-box grades (26);
  - card stack peaks and controls;
  - N near-miss grades (199 frames);
  - the diagnostic cases (`$MAGPIE_RAWS/groundtruth/diag-2026-10`, `CASES.txt`; acceptance checks, never fit targets).

  The 854-frame graded set is retired. Agent labels are always named as such.
- **How to measure.** Use the `magpie-harness` skill (`.claude/skills/magpie-harness/scripts/`). `mh_truth.py gate --base <old tree> --tree <new tree>` recomputes everything from the RAWs: the pairs with the Ground Truth Order Stability table, the top-5 flips, the eye / card / diag / N level checks, the diagnostic cases and the level shares. `mh_score.py` scores single frames and compares two trees.
- **merged32 numbers** (2026-10-26, recomputed from the RAWs):

  | Check | Result |
  |---|---|
  | Pair agreement | 1139.5/1478 (77.10 %); vs merged31: 22 flips (+12, -10), top-5 11 flips (+6, -5), no set or ISO-band CI below 0 |
  | Weakest cell | H, 74 % |
  | Eye boxes | 21/26 within one level (PASS); owner-sharp eyes read Soft or worse: 0/15 |
  | Card rule | PASS |
  | N | 196/199 within one level; AUC 0.725 (0.774 on the frames at their listed path) |
  | Diagnostic cases | 2-7 and 9 PASS; Case 8 FAILS (R52_0031 reads 51, owner: sharp) |
  | Level shares, six rated shoots (agent measurement) | 44.6 / 14.3 / 19.9 / 21.2 % (sharp / likely / soft / very soft); the owner accepted the physics limit over the old 5/15/35/45 target |

- **merged33 numbers** (2026-10-27, `mh_truth.py gate` against merged32, recomputed from the RAWs; outputs `retire-jpeg/` with the bulk data):

  | Check | Result |
  |---|---|
  | Pair agreement | 1135.5/1478 (76.83 %); vs merged32: 11 flips (+3, -8), top-5 (447 pairs, baseline top 5) 10 flips (+3, -7). Paired CI below 0 on the scene bootstrap for all pairs (-0.3 [-0.8, -0.0]) and below ISO 1600 (125 pairs: -3.2 [-6.6, -0.4]); the burst bootstrap touches 0. Every move is in C and P below ISO 1600; H, C-full and the 1600+ bands are unchanged. 9 of the 10 top-5 flips are pairs of two sharp frames that now tie at 100. eagle's larger low-noise set (1285 owner pairs, L, C, R, V2) reads the change as neutral, +0.1 [-1.4, +1.7]. The owner accepted this cost with the decision |
  | Eye boxes | 21/26 within one level (PASS), owner-sharp eyes read Soft or worse 0/15: unchanged |
  | Card rule | PASS, unchanged: 0/12 in-focus peaks read Very soft or Soft, 4/4 controls Soft or Very soft, AUC 1.000 (run 2026-10-27 once the external SSD was mounted) |
  | N | 196/199 within one level, unchanged; AUC 0.727 against 0.725 at merged32 (0.770 against 0.774 on the frames at their listed path); one owner-likely frame moved from likely to sharp |
  | Diagnostic cases | unchanged: 2-7 and 9 PASS, Case 8 FAILS (R52_0031 reads 51) |
  | Level shares, six rated shoots (agent measurement) | 46.6 / 13.1 / 18.9 / 21.5 % (was 44.6 / 14.3 / 19.9 / 21.2); frames at 100: 1076 (was 877) |

- **merged34 numbers** (2026-10-27, Noise Range Floor, `mh_truth.py gate` against merged33 at 650a7cc, recomputed from the RAWs; outputs `be-darkgate/` with the bulk data; note `notes/2026-10-27-box-edges-noise-floor.md`):

  | Check | Result |
  |---|---|
  | Pair agreement | 1138.5/1478 (77.03 %); vs merged33: 5 flips (+4, -1), top-5 (447 pairs, baseline top 5) 1 flip (+1, -0); no set or band with a paired CI below 0 |
  | Eye boxes | 21/26 within one level (PASS), owner-sharp eyes read Soft or worse 0/15: unchanged |
  | Card rule | PASS, 16/16 within one level, no in-focus peak Very soft, every control Soft or Very soft: unchanged (rerun with the SSD mounted) |
  | N | 196/199 within one level (full set, SSD mounted), unchanged; AUC owner-sharp vs rest 0.727 to 0.726; in-burst graded pairs 73.1 to 72.9 % (765 pairs; 77.2 to 77.4 % on the 460 pairs of frames at their listed path); one owner-soft frame moved from likely to soft, no owner-graded frame moved the wrong way |
  | Diagnostic cases | unchanged: 2-7 and 9 PASS, Case 8 FAILS (R52_0031 reads 51) |
  | Level shares, six rated shoots (agent measurement) | 46.5 / 13.0 / 18.8 / 21.6 % (was 46.6 / 13.1 / 18.9 / 21.5); frames at 100: 1072 (was 1076) |
  | card3 low-ISO stacks (620 frames, agent labels) | the dark stacks lose the constant Box Edges (st27, st28: 20 to 0 frames; st21 20 to 0; st20 20 to 2; mean S of frames 6-16: st28 52 to 20, st27 57 to 21, st21 82 to 46, st20 70 to 36); flat stacks unchanged but st10 (far residual +0.053); st24 and st25 in-focus frames read up to 0.36 log2 blurrier, R52_5080 loses Box Edges (Sharp to Probably sharp); st25 R52_5078 reads 73.9, accepted by the owner |

- **merged38 numbers** (2026-10-28, RAW Detail in the score with the floor-censored line, `mh_truth.py gate` against merged37 at 5e0fae7, recomputed from the RAWs; outputs `merged38/rd/` with the bulk data; note `notes/2026-10-28-merged38.md`):

  | Check | Result |
  |---|---|
  | Pair agreement | 1141.5/1478 (77.23 %), unchanged: 0 flips, top-5 (451 pairs) 0 flips; no set or band with a paired CI below 0. No owner pair holds a plain target without Box Edges, so the pairs cannot see this change |
  | Eye boxes, card rule, N, diagnostic cases | unchanged (eye 21/26 PASS, AUC 0.809; card PASS; N 196/199, AUC 0.733; diag 2-7 and 9 PASS, Case 8 fails) |
  | Owner-labelled frames that move | one: card peak R52_3875 (owner sharp, plain texture-only, z2 13.3 detected) 78.7 to 84.6. R52_3855 stays 100, R52_0044 100, R52_3281 Unsure, card-102 R52_1439 84.3 |
  | Level shares, six rated shoots (agent measurement) | 46.9 / 12.6 / 18.8 / 21.6 %, unchanged; 0 of 5075 frames move |
  | Texture ladders (2840 zone reads, agent labels; the line is fitted on them, in-sample) | 596 reads move, at most 5.6 S points; merged37's dropped peak frame (s3g-cardboard run 6 zone 1 frame 2) reads 93.0 (89.8 with rd off, 73.3 with merged37's line); one far read (3.9 log2 px off) enters Sharp, 73.9 to 75.6, none leaves it; within-run Spearman against the labels 0.732 to 0.730 [-0.007, +0.003] |

- **RAW Detail numbers, merged37's line, part `rd` switched on** (2026-10-28, `mh_truth.py gate` against merged37 (the floor branch at cb1ae99), recomputed from the RAWs; outputs `merged37/rd/` with the bulk data; off by default, so the shipped values are merged37's):

  | Check | Result |
  |---|---|
  | Pair agreement | 1141.5/1478 (77.23 %), unchanged: 0 flips, top-5 0 flips; no set or band with a paired CI below 0 |
  | Eye boxes, card rule, N, diagnostic cases | all unchanged (eye 21/26 PASS, card PASS, N 196/199 AUC 0.733, diag 2-7 and 9 PASS, Case 8 fails) |
  | Level shares, six rated shoots (agent measurement) | 46.9 / 12.6 / 18.8 / 21.6 %, unchanged |
  | Texture ladders (2840 zone reads, agent labels) | 16 zone reads move, all plain texture zones; 14 far or blurred ones read a little lower (S 1-36); one valid peak frame drops from Sharp to Probably sharp (s3g-cardboard run 6 zone 1 frame 2, sn 8.2, 89.8 to 73.3) |
  | Does the gated reading carry defocus information? (plain ladder reads, agent labels) | detection does: plain reads are detected 29-33 % near focus and 2 % at 3+ log2 px of blur; its size hardly does: the line's leave-one-target-out u error is 2.97 log2 px against 3.19 for no reading (7 %, under the pre-registered 10 %); at sn >= 3.7 (ISO 12800 and above) 25 of 575 plain reads pass the test |
  | Decision | off by default (eagle's review): the Gaussian line was fitted on detected reads only, so a just-detected z2 reads as u about 7.7 log2 px, blur evidence, where detection itself is the evidence for focus; that is the peak frame's drop above. No owner-labelled set holds a plain target without Box Edges, so nothing human-labelled can see it. A next version needs a detection-probability term with noise and owner pairs on plain targets |

- **merged37 numbers** (2026-10-28, no floor cliff, `mh_truth.py gate` against merged36 at e187468, recomputed from the RAWs; outputs `merged37/floor/` with the bulk data):

  | Check | Result |
  |---|---|
  | Pair agreement | 1141.5/1478 (77.23 %), unchanged: 0 flips, top-5 (451 pairs, baseline top 5) 0 flips; no set or band with a paired CI below 0 |
  | Eye boxes | 21/26 within one level (PASS), owner-sharp eyes read Soft or worse 0/15; three owner-sharp eyes move from Probably sharp to Sharp (R52_0529 54 to 100, R52_0630 62 to 100, R52_0698 47 to 100) and one owner-likely eye too (R52_0700 68 to 100); AUC owner-sharp vs slight 0.794 to 0.809 |
  | Card rule | PASS, unchanged |
  | N | 196/199 within one level, unchanged; AUC owner-sharp vs rest 0.726 to 0.733; in-burst graded pairs 72.9 to 73.7 % |
  | Diagnostic cases | unchanged: 2-7 and 9 PASS (Case 2: R52_0608 92.5 to 99.1, R52_0609 stays 100), Case 8 FAILS (R52_0031 reads 51) |
  | Level shares, six rated shoots (agent measurement) | 46.9 / 12.6 / 18.8 / 21.6 % (was 46.7 / 12.8 / 18.9 / 21.6) |
  | Texture through-focus ladders and card3 (2867 zone and frame reads, agent labels: step from the B peak) | 7 move, all up and all at the peak or one step from it (two cardboard edge zones 65 to 96, Probably sharp to Sharp); no far zone-frame gains |
- **merged36 numbers** (2026-10-28, PIN guard and Texture Width Gate, `mh_truth.py gate` against merged35 at 101c582, recomputed from the RAWs; outputs `pin-g1/` with the bulk data; eagle's review `notes/eagle/2026-10-28-edge-fourier-review.md`):

  | Check | Result |
  |---|---|
  | Pair agreement | 1141.5/1478 (77.23 %); vs merged35: 5 flips (+4, -1), all in set H at ISO 51200; top-5 (447 pairs, baseline top 5) 4 flips (+3, -1); no set or band with a paired CI below 0. R52_6370 (texture-only, S 63.4 to 21.8) fixes 3 top-5 pairs; the wrong one is R52_6608 (S 40.1 to 12.3) against R52_6603, accepted by the owner |
  | Eye boxes | 21/26 within one level (PASS), owner-sharp eyes read Soft or worse 0/15: unchanged |
  | Card rule | PASS, unchanged; R52_3855 (owner likely) still reads Sharp 100 through the cutoff's content term (the gate drops its RAW Edge Width, which did not bind) |
  | N | 196/199 within one level, AUC 0.726: unchanged |
  | Diagnostic cases | unchanged: 2-7 and 9 PASS, Case 8 FAILS (R52_0031 reads 51) |
  | Level shares, six rated shoots (agent measurement) | 46.7 / 12.8 / 18.9 / 21.6 % (was 46.8 / 12.8 / 18.8 / 21.6); 16 frames move, 1 leaves Sharp for Unsure (card-101 R52_3281, Box Edges present, cutoff pinned); the 9 merged35 newcomers stay Sharp (card-102 R52_1439 100 to 84.3) |
  | Texture through-focus ladders (agent labels, rescored through read_frame + merged.explain) | far zone-frames (5+ steps off) reading Sharp 45 to 3; texture zone-frames within one step of the peak reading Sharp 176 to 174 of 231; 150 zone-frames become Unsure (46 were Sharp, 36 of them far) |

- **merged35 numbers** (2026-10-28, texture-only targets uncapped, `mh_truth.py gate` against merged34u at 04477a2, recomputed from the RAWs; outputs `texture-uncap/` with the bulk data):

  | Check | Result |
  |---|---|
  | Pair agreement | 1138.5/1478 (77.03 %), unchanged: 0 flips, top-5 0 flips; no set or band with a paired CI below 0. The pair crops with no Box Edges tile were all below 73.9 or already tied |
  | Eye boxes | 21/26 within one level (PASS), owner-sharp eyes read Soft or worse 0/15: unchanged |
  | Card rule | PASS, unchanged; two card peaks move from Probably sharp to Sharp (R52_3875 owner sharp, R52_3855 owner likely) |
  | N | 196/199 within one level, AUC 0.726: unchanged |
  | Diagnostic cases | unchanged: 2-7 and 9 PASS, Case 8 FAILS (R52_0031 reads 51) |
  | Level shares, six rated shoots (agent measurement) | 46.8 / 12.8 / 18.8 / 21.6 % (was 46.5 / 13.0 / 18.8 / 21.6); 9 frames move to Sharp (5 below ISO 1600, 1 at 1600-5000, 3 at 6400 and above), none move down; capped frames 956 to 823 |
  | Texture through-focus ladders (agent labels: step from the B peak, valid peaks, flat texture zones) | Sharp at step 0 / 1 / 2 / 3 / 4-8: 82 / 79 / 67 / 46 / 8 % (n 68 / 136 / 119 / 87 / 356; base 0 % at every step); 45 of 1368 far zone-frames (5 to 18 steps off) read Sharp: 8 from a narrow RAW Edge Width far from focus (the 7 known gate leaks and one leaf edge), 36 blur-evidenced frames with the Spectral Cutoff at its pin and little coarse content, where the cutoff's content term is extrapolated below its fit (eagle review, open item 10) |

- **g27 numbers** (2026-11-12, the noise-only SD fix; `mh_truth.py gate` against main at 164bcf6, recomputed from the RAWs with the offload SSD mounted; outputs `noise-fixes/gate2/` with the bulk data):

  | Check | Result |
  |---|---|
  | Pair agreement | 1142/1478 (77.27 %); vs merged38 at g26: 3 pairs change (+2, -1), all in H at ISO 6400 and above; top-5 (451 pairs, baseline top 5) one flip, the wrong way: R52_6581 (ISO 25600), whose fine-band z falls from 3.5 to 2.96, loses the RAW Edge Width bound and reads 23.4 (was 30.4); no set or band with a paired CI below 0 |
  | Eye boxes | 21/26 within one level (PASS), owner-sharp eyes read Soft or worse 0/15: unchanged |
  | Card rule | PASS, unchanged: 0/12 in-focus peaks Soft or Very soft, 4/4 controls Soft or Very soft, 16/16 within one level |
  | N | 195/199 within one level (was 196): R52_1043 (owner slight, ISO 12800) loses the RAW Edge Width bound the same way (fine-band z 3.43 to 2.95) and reads Very soft 12.7, was Soft 29.2; AUC 0.733 unchanged. It is the only one of the 257 level-check frames that moves |
  | Diagnostic cases | unchanged: 2-7 and 9 PASS, Case 8 FAILS (R52_0031 reads 51) |
  | Level shares, four rated shoots (agent measurement: park1, park30sep, card-102, cam0929-card1; 1588 frames) | 70.4 / 15.8 / 7.8 / 6.1 %, unchanged. Not measured: card-101 (its frames are on neither drive) and card-100 (186 of its 905 listed frames are missing) |

- The m27-1 order of `merged29` had 87.1 % pair agreement; the shown S of `merged38` has 77.2 %. Measured on 2026-11-11 (pair crops recomputed from the RAWs, rank only; `notes/2026-11-11-high-iso-review.md`): the level's own first posterior (Box Edges and Spectral Cutoff, no content term, no RAW Edge Width bound, every frame) still orders 87.2 % of the pairs, so the rule that the rank is the shown score is not what costs the ten points. About 3.6 points are ISO 51200 frames with no score (the Unsure rule), about 2.4 the cutoff's content term at the shown score, the rest ties at the 100 ceiling and the RAW Edge Width bound (open item 16).

## Viewer interface

- Folder explorer (2026-11-02, owner: "Only show folders that contain raw files (don't limit it to cr3's only)" and "Give a button to start rating and building previews for all roots"): background discovery shows only RAW-containing branches and their ancestors. A shared extension catalogue recognizes future formats separately from CR3/ORF decoding. Search and Refresh keep the image selection; recent entries have inline remove/undo in the tree instead of a duplicated recent row. Prepare all roots queues normal focus analysis and persistent thumbnail/preview creation, with progress, errors and cancellation. Unsupported RAWs are skipped explicitly; personal ratings and source folders stay untouched. Saved previews are version/signature keyed and included in Settings cache usage/reset. No score, measurement or version constants change.
- Stacks (2026-11-02, owner: "Remove both the sharpness bar and the text, remove the hover bar"): cards have no per-card buttons, sharpness stripe/count, preview hint or hover progress overlay. The displayed frame's camera AF box and points follow its image and rotation. Click selects, double-click opens and Enter opens the selected frame. Pointer/touch scrubbing remains; arrows move between cards.
- Stacks card compacted (2026-11-04, owner: "We're getting quite a bit dead space next to the images at the moment. I'd like to see the short exif readout of the burst, I'd like to get a narrower card, but with the same image readout. The N copied text is weird and probably not required, needs to be shortened, 'all copied' can go. Cover - can go away."): the card is narrower (Card size slider 200–400 px, default 240; the image column is 53 % of the card, min 96 px, no max) and the image keeps only the AF box overlay — no star, frame-count, C or pick/reject badges on the card. The meta/sum/cover lines are one wrapping chip row: time, the burst's shutter / aperture / ISO / focal length (a compact en-dash range when the value changes anywhere in the burst, read over all its frames even when a filter hides some), fps for bursts, picks/rejects, and "N of M copied" against the burst's total (nothing when all are copied). The Cover line is gone from the card; who chose the cover frame stays in the card's tooltip and aria-label. A container-query ladder shortens the time chip (HH:MM:SS.ss → HH:MM:SS → HH:MM) and the copied chip ("N of M copied" → "N/M") below 260 px and 220 px card width, and the rate chip is dropped below 220 px. Display only: no version constant moves.
- Folder checks: diagnostic (50 frames) and bird-in-flight (116 frames) smoke pass; all-roots preparation saves 332 images for 166 frames across both folders, with no errors. A fresh process reuses saved images without decoding. Scratch checks cover discovery/pruning, future formats, rescan, cancellation, errors, source-signature invalidation and reset during an in-flight decode. Independent browser QA passes search, keyboard navigation, inline remove/undo, delayed-scan bookmark restoration and manual-selection preservation at 375 and 1440 px, without horizontal overflow.
- Settings (owner: "rework settings so the whole layout doesn't jump around when one of the sections is collapsed"): fixed Display, Workflow and Processing groups replace balanced columns. The dialog and header stay fixed; groups scroll, keyboard focus stays inside, and closing returns it to the toolbar. UI typography uses the same native system font as the rating pages.
- Browse sidebar (owner: "move the hover bar to the left bottom corner 'Burst preview' section" and "Why would i use [ ] for image scrolling when arrows are used normally"): **Burst preview** follows the hovered image without changing selection and centralizes its frame selection, position, brief EXIF and sharpness rating. Bracket-key browse previews are removed.
- Stacks card + Burst preview rework (2026-11-04, owner-confirmed): the card's measure chips are text only (no icons) with a per-measure accent colour from the existing theme vars (shutter --link, aperture --bg-v, ISO --motion, focal length --sharp, fps --soft). On a card at least 300 px wide the chips stack vertically, below that they wrap in a row. The other chips (time, picks, rejects, copied) are dim, and on the selected card all chips go #f7faff. The frame-count badge is back on the card photo (bottom-right, only for bursts). The Burst preview frame slider is replaced by a horizontally scrollable thumbnail strip (one button per shown frame of the burst, lazy thumbs, current frame outlined in --sel and scrolled into view); clicking a thumb selects that frame exactly as the slider did, the strip takes no arrow keys (←/→ keep navigating the grid/cards), and it hides for single-frame bursts. Display only: no version constant moves. Frame count and fps have separate rows, fixing their concatenation. Leaving the cards and sidebar restores selection; clicking the preview opens the displayed image. Full-burst counts and culling remain below. Blind mode hides sharpness and focus counts; rating buttons are withheld for an unselected hover frame. Display only; no version constants change.
- Display only: no scoring, measurements or version constants changed. Diagnostic (50 frames) and bird-in-flight (116 frames) smoke checks pass with zero errors/tracebacks. Burst preview checks cover native touch, filtered and Sections sliders, rapid image/AF/sidebar synchronization, hover reset without selection/hash changes, and separate "Frame 1 of 7" / "11.3 fps" rows. No sideways overflow at 375, 768, 1024 or 1440 px. Independent UI QA passed 24 native slider key steps with retained focus/DOM identity, preview-click opening, blind-score hiding and rating-target safety (writes intercepted). Earlier checks also cover AF geometry at all four rotations and Settings focus, scrolling and stable dialog bounds.

## Subjects and tracking

- Detector: YOLO11m-seg, on demand only (T, AutoSubject). The viewer defaults to `fast` (ncnn fp16 on a GPU, else INT8 on the CPU); `af_field.py` defaults to `exact`.
- Trackers: Detector Tracker (`combined`) with the networks on, else Template Tracker (`classic`). Landmark and Pan Diff are experimental; Crawl is deprecated and hidden.
- Anchor Tracker *(proposed, opt-in)*, 2026-10-28 (owner: "Can you revive the old anchor tracker that we had that was purely c++?"): the sharplib Point Runner's H3 carry (the C++ part of the Point Tracker removed on 2026-10-06, without XFeat), anchor on the most textured 128 px window of the user's box, box translated with it, H3-vs-M2 disagreement over 3 % of the width makes a `coast` frame, `MAX_COAST` in a row `lost`. Last entry of *Burst tracker* and K; Automatic never picks it. Its boxes reach the Subject zones, and so S, by the same path as the Detector Tracker's on frames that pass the loss test; its coast frames are Unsure and out of the rank (owner option C, item 13).
- Tracking resolution (`MAGPIE_TRACK_DET_LONG`, Settings *Tracking resolution*), 2026-10-28 (owner: "Please also add an option to increase the resolution for the NN tracking."): the detector input of the tracker's searches only; default 640 leaves every key as before; another size adds `+d<px>` to the track version in the keys.
- The Subject ROI is the whole subject mask, or a user box with no mask. The eye and head parts were dropped on 2026-10-19.
- Subject levels are not yet measured against pair ratings (the pair sets hold AF-box frames).

## Speed

- Performance work merged through `f1f940e` (2026-10-30): worker controls and the slow-drive warning passed independent QA; idle/reopened folders clear both the warning and stale rates. All 23 drive checks and the merged-tree 116-frame smoke test pass. Saved context, limitations and regression pitfalls: [performance handoff](../notes/2026-10-30-performance-handoff.md).
- The two-pass Box Edges cost about 25 % of the first pass at `merged32` (bif folder, 116 frames: 18 s to 22.5 s). `sharp_measure_tiles` (one library call per box, 2026-10-26) brings it to about 17.6 s (median of 7, `taskset -c 0-3`), with every stored reading bit-identical, so `CACHE_V` did not move. The sharplib build must have the export (probed with `hasattr`; an older ABI-4 build still starts on the old three calls).
- Biggest lever left: the CR3 decode (about 36 % of cycles). Default worker count is `usable - 2`; repeated on 2026-10-29 (bif, `taskset -c 0-3`, 7 interleaved reps, warm page cache): `-j 4` 10.70 s against the default `-j 2` 13.69 s; on all 32 CPUs `-j 24` to `-j 32` tie (about 4.9 s) while each worker costs about 280 MB, so the default is unchanged; scored rows identical across all configurations. Each worker runs its native libraries on one thread. `tools/bench_workers.py` (2026-10-29) measures the sustained, throttle-aware frames/s per worker count on a given machine and recommends the smallest `-j` within 5 % of the best; see `docs/viewer/DEVELOPMENT.md` (Browsing benchmarks).
- Worker count at runtime (2026-10-29, owner request): Settings > Performance has an *Analysis workers* slider (applies to a running pass within a second or two: more workers start at once, fewer free their memory when the pass ends; kept in `workers.json`, `-j` wins), *Find best worker count* (Measure, about 1 min on the open folder, offers *Use N* = the smallest count within 5 % of the best, since past it workers cost memory and heat for little speed) and *Auto workers* (experimental). Rows identical whatever the count (`tools/check_workers.py`).
- Folder loader (2026-10-26, owner's design: global bar, all bursts at once, thumbnails in a queue): a header scan (`Store._layout`, about 120 ms for 116 frames) publishes every frame and burst as `pending` before the first pass starts; the scores replace them when the pass ends (no partial scores in between, because a subset would number the bursts differently). The page loads thumbnails itself (6 at a time: the hero of each burst, then its first frame, then its last, then the rest; owner, 2026-10-27) and keeps the decoded previews of the hero, first and last frame of the selected burst and its neighbours. Fix (2026-10-27, owner: "Card - remove, show the burst skeletons, show the loading progress in the bar, fix the loader"): the "Analysing N more frames" card and the grid's loading notes are gone (the bar is the only loading text); the header scan now holds the score loop off from before it starts and waits for a scoring already running (a partly cached folder used to publish its cached rows scored first and the layout then lost the race), and a JPG, ORF or unreadable CR3 header becomes an untimed single instead of dropping the whole layout; a pipe or device named .CR3 no longer hangs the header scan (it blocked in open() since the layout landed). Display only: no version constant moved.
- Native port (owner, 2026-10-26: "Let's port everything, I want as little done in python as possible, it should be a UI controller."): the u8 percentiles of `jpeg_tone` (`sharp_u8_percentiles`, bit-identical; its binding went with the JPEG Tone Gate on 2026-10-27) the Empty Target reading (`sharp_raw_empty_target`, a few ulp from numpy, every derived reading equal, about 5 ms a frame saved) and the Scoring Tone (`sharp_tone_m`: exact median, table gamma; 66 of 10 million grey pixels differ, by one level; about twice as fast as numpy) and the Blur Meter (`sharp_blur_region`: binning, tile choice, edge gate, increment variances, crossover, ellipse fit, line rejection; same tile counts and statuses as numpy on 40 synthetic crops, `blur_px` within 3e-4 relative, 2.4 times as fast) now run in libsharp, each probed with `hasattr` and falling back to numpy. The direction-bin medians of `fastsharp.measures` run in `libr52fa` too (`bk_dir_medians`, bit-identical on 560 values of 40 synthetic frames; the mean and std of the box cost 0.2 ms and stay numpy). The Dark Strip of the first pass (`rawfeat._band`: `ob_measure`, `settle_rows`) runs in libsharp (`sharp_raw_ob_measure`, equal to numpy on 1,858 real and synthetic bands, 0.23 ms against 0.86 ms a frame), the RAW window is no longer copied after its decode and the plane means come from the fine-detail call (both bit-identical); about 1.4 ms a frame. The Malvar-He-Cutler demosaic of the Pair Rating crops and of the numpy RAW render runs in `focuskern` (`fk_demosaic_mhc_f32`, bit-identical, checked by the load self-test; 3 times as fast as numpy); it is not on the first pass, whose RAW luma already ran in `fk_luma_mhc_u16`. The preview descriptors (`gdesc`, `bdesc`) resize the PRVW luma in `focuskern` (`fk_box_resample_u8`: Pillow's BOX coefficients and sums, equal to PIL in the load self-test and on every bif row), about 0.5 ms a frame; the other PIL resizes are off the first pass (subject stage, tracking, pair crops). Measured with py-spy (`--native`, bif, 2026-10-26): 94 % of the first pass runs inside the native libraries; the Python side (numpy, PIL, interpreter, file reads) is about 6 %, some 7 ms a frame. The largest native shares are the Box Edges (36 %), the RAW window decode (25 %) and the JPEG decode (10 %). The Empty Target transforms both green planes in one packed FFT (sharplib, band sums within 9e-15 relative, 11.7 to 6.6 ms a call). The noise route (`GATE_V` g24 to g25) is retired with the JPEG Box Switch (2026-10-27): every CR3 frame measures its RAW Box, and the JPEG box measure runs only for a frame with no RAW Box. Cost on bif (116 frames, `taskset -c 0-3`, two interleaved runs, median of reps 2-3): 122.0 to 120.4 ms a frame overall (-1.6 ms); frames that read both boxes before 135.2 to 118.6 ms (-16.6, the JPEG measure skipped); frames of the old JPEG route 122.7 to 132.0 ms (+9.3, the RAW Box measured, the JPEG measure skipped); frames with no single box unchanged (12.3). S, level and the reason line of 195 frames (diag, bif, card-eyebox) are identical with and without the skipped JPEG measure. The Blur Meter skips a frame exposed faster than 1/1000 s (`blurmeter.fast_cols`, `CACHE_V` c29; eagle's idea 4): its smear could never reach the 30 px rule, so S is unchanged; the frame shows no blur value. 62 % of six-shoot frames, about 4 ms a frame on bif with Motion measurements on (the viewer's default is off). The ledger of every step, with ms and accuracy, is kept with the bulk data (`native-port/LEDGER.md`).
- Slow drive (2026-10-29): the folder's drive read rate while busy (`field/drivespeed.py`); slower than USB 2 (35 MB/s, 10^6 B) warns in amber; bif on its NVMe reads about 3,200 MB/s while busy (`O_DIRECT`, 81 % busy), no warning.
- Earlier wins (bit-identical) are in [../notes/2026-10-17-hawk-browse-handoff.md](../notes/2026-10-17-hawk-browse-handoff.md).
- A corrupted or hostile CR3 cannot take the viewer down:
  - bad files become error rows;
  - each task has a deadline (`MAGPIE_TASK_TIMEOUT`, 90 s);
  - a crashed worker pool restarts;
  - `tools/check_bad_files.py` tests all of it.

## Off by default and experimental

- Off by default: the Border Taper *(proposed, experimental, `MAGPIE_BORDER_TAPER=on`; see open item 1)*, the *wrong part sharp* level (`MAGPIE_WRONGPART=1`), Occluder Rejection, Blur Meter (its smear cap still counts), AutoSubject, Defocus Cue.
- Camera AF ring overlay: gated behind Settings > Experimental > Camera AF ring (the row appears only after *Show experimental options* is turned on; off by default, kept in this browser). While the flag is off the image-tools button is hidden and no AF history is requested; switching the flag off while the overlay is on turns it off. Display-only: no version constant moves.
- Experimental pages: Pair Rating (Settings, Experimental).
- Browser version (`web/`, work in progress, not published): the viewer page with its `/api` answered in the browser and crxfast in WebAssembly. Library and Image view with the camera JPEG and the RAW view; Open folder via Upload (the default on Linux) or with folder access (Chromium), a welcome card and folder drops; picks kept in the browser's IndexedDB or a Magpie folder the user chooses (top-bar chip, export and import), remembered folders reopened after a reload; Copy picks (Shift+P: copy into a folder, download, pick lists); the first pass of a single-box frame: its JPEG half (box statistics and preview descriptors) and its RAW half (RAW readings and the RAW Box with the Noise Range Floor), identical to the native rows (the RAW half to native built for the scalar ISA path; FFT and libm readings within 1e-11 relative); the Motion measurements (Blur Meter) are left out and hidden (owner, 2026-12-08); other features not ported are greyed; no scoring yet. Plan and checks: `notes/2026-12-07-browser-port-spike.md` sections 11 and 12, `web/README.md`.
- *(proposed)* names awaiting approval: Exposure Noise, Part Stage, Edge Capture (see below).

## Open for the owner

1. **Edge Capture** (`notes/eagle/2026-10-26-case-0504-0505.md`): a fixed AF box catches a high-contrast outline (a jaw on a shirt) when the subject moves, and Box Edges and RAW Edge Width read it instead of the eye. Two fixes need a decision:
   - (a) register the box on the same subject content within a burst. Does that fit the one-shot rule?
   - (b) a Border Taper in sharplib. Built as the collaborator's F5 (owner, 2026-10-28: "Implement Floor cliff, H1-a, F5 (I'll check it on the moving subjects a bit later)"), **off by default** (`MAGPIE_BORDER_TAPER=on`, sharplib `sharp_measure_tiles_tp`). Switched on against merged36 (recomputed from the RAWs): pairs 1146/1478 (+15, -10), top-5 +8 / -7, eye 19/26 FAIL (2 owner-sharp eyes Soft), Case 5 FAIL (R52_1343 81 to 64), card PASS, N 195/199, shares Sharp 46.9 to 45.7 %. It fixes the debug pair (R52_0504 43.4 > R52_0505 41.8, was 45.7 < 58.3). On the bif bursts (116 frames, moving birds; agent smoke, no labels) 31 frames move, 27 down, 6 Sharp to Probably sharp. Still needs about 10 moving-subject bursts with owner pair picks, read this way (eagle's review): camera AF-box rows only (on a Subject or mask target the taper also weighs down the subject's own outline at the ROI border); burst 156 (R52_0504 / R52_0505, which set the constants) left out of pass/fail; paired against taper off, bootstrapped by burst. With the switch on RAW Edge Width runs through the numpy reference, so the on numbers also carry any numpy / C++ drift; compare against an off baseline read the same way. Switched off, the new library gives the same S and readings as the old one (42 diag and eye frames, 0 differ).
2. **R52_2706** (underexposed): reads 100 Sharp from a 4-tile RAW Box reading. Is that right by eye?
3. **Case 8**: the eye pooled with softer hair in a 212 px box.
4. The owner's **eye database**, to validate the eye-box path when it lands.
5. **f/2.8 face-print** through-focus stack, to settle the Box Edges under-read at wide apertures (spec in `notes/eagle/2026-10-26-box-edges-dof.md` section 4).
6. **Spectral Cutoff refit** (branch `cutoff-refit`): result is keep the coefficients as shipped; retest on `merged34`, since the Noise Range Floor changes which frames carry Box Edges.
7. **Burst anchoring** (branch `burst-anchor`): negative; burst measures stay advisory only (one-shot rule).
8. **Texture study** (branch `texture-design`): in progress.
9. **Box Edges Tone Anchor** (branch `be-gainanchor`): refuted by eagle (`notes/eagle/KNOWLEDGE.md` 00.6 item 8); the Noise Range Floor shipped instead.
10. **Texture-only Sharp, false Sharps** (`merged35`, `merged36`): the PIN guard and the Texture Width Gate shipped as `merged36`. Left open: the cutoff's content term can still read a texture-only frame Sharp where CUT1 reads it blurred (R52_3855, owner likely: u2 -0.02 against u1 4.06 log2 px), F1 one-bin notch bridging and S2 fourth scale. The level v3 floor cliff was fixed in `merged37`; H1-a was refuted (item 11) and F5 is off by default (item 1(b)).
11. **H1-a** (debiased RAW Edge Width, merged37 item 2): built and refuted on the RAWs (eye R52_0044 100 to 16, Case 7 and Case 5 fail); not shipped, branch `m37-h1a` kept. Why and the next forms: `notes/2026-10-28-merged37.md`.
12. **RAW Detail in the level** (part `rd`): on by default since `merged38` with a line fitted on the plain reads it is applied to, censored only at the stored floor (no more blur penalty for a weak detection, no step at the detection test). Its evidence is weak (6 ladder targets, agent labels; no owner pairs on plain targets). Next evidence: plain targets (cardboard, wall, paper) with owner pair picks. Leave it out with `MAGPIE_LEVEL_PARTS=split,content,ew,smear,unmeas,diffr`.
13. **Anchor Tracker boxes in S**: decided 2026-10-28, option C (owner: "Anchor tracker should go through the same processing as the subject tracker from the sharpness ranking perspective. Looks like the C option to me."). A frame the Anchor Tracker places with its loss test passed (`anchor`) is scored like a Detector Tracker frame (S, level, rank); a `coast` frame keeps its box on the page but is Unsure (rawgate.ANCHOR_COAST_WHY via `zone_hold`) and out of the rank; `lost` and `out` frames have no box. Detector Tracker coast frames are unchanged (still scored). The three texture bursts of 2026-10-28 are still to be run (their SSD was unmounted).
14. **Sensor readout** (owner, 2026-10-29: "Container depth is irrelevant really, we just care about the sensor"; approved derived reporting with abstention): the Camera row shows `12-bit (derived)`, `14-bit (derived)`, or Unknown with a reason. `field/readout.py` (`readout1`, policy `owner-2026-10-29`) resolves exact-model/mode rules and R8-family edge evidence; the four EFCS-tagged marker hits are conflicts, not measured 12-bit claims. Positive RAW Burst count establishes electronic capture without a filename rule. The R5's ambiguous 13-bit conditions and unsupported inputs stay unknown. On demand only (`GET /api/exif?ro=1`); scores, noise and analysis-cache versions unchanged. Diagnostic CLI: `tools/inspect_readout.py`; tests: `tools/check_readout.py`. Electronic single-shot RAW and other bodies' electronic RAW still need independent measurement validation. Study: `notes/2026-10-29-readout-edge-marker.md`.
15. **Auto workers** (experimental, off by default): moves the in-flight cap from the worker CPU time per frame; a signal measured on mixed frames, so it is noisy and can step the wrong way on a short pass. Keep it experimental until it beats a fixed count on long folders. Measure offers the smallest count within 5 % of the best because the last few workers add memory (about 280 MB each) and heat for little speed on this hot machine.
16. **Cutoff content term** (2026-11-11; `notes/2026-11-11-high-iso-review.md`, `notes/eagle/2026-11-11-cutoff-two-limit.md`): the content term of the Spectral Cutoff credits a frame for a weak coarse band, but the coarse band itself falls with blur (inside the H bursts its rank correlation with Burst Octaves is +0.87), so the blurrier frame of a pair gets the larger credit. Two redesigns failed their pre-registered rules and are not shipped: a two-limit form (rank and level rules) and a joint model with the true content as a nuisance (level rule: eye 20/26, owner-sharp R52_1018 Very soft, Case 2 a tie). Left for the owner: the gate G06 (content term only when the frame's cutoff is at or above 0.06 cycles per px, from the disc MTF, not swept) reads 1171.5/1478 (79.26 %, +48 / -18 against `merged38`, top-5 one flip, the right way; emulated on recomputed readings, the card rule and the ladders not run) at the cost of one owner-sharp eye, R52_1018, falling from 46.6 to 8.1. Level evidence on the Burst Octaves reference (owner, 2026-11-11: "I'll agree with Bust Octaves mostly and they'll genuinely be more correct than me at extreme levels, so use them as reference"; not a per-frame owner rating): peak frames read Sharp on 21 of 23 card stacks (7 of 7 at ISO 6400 and above) and on 0 of 8 H stacks (S 28 to 64; two of the eight have no frame in focus by geometry), far frames read Sharp 0 of 199. The H under-read follows the H scenes, not the ISO.
17. **Maths audit** (2026-11-11, `notes/2026-11-11-maths-audit.md`; owner: "Fix all of them, cache rebuilt is cheap, check how the scores react."). Where each finding stands:
    - **Noise-only SD of the Detail SNR and the Empty Target bounds**: fixed, `GATE_V` g27 (numbers above).
    - **Frame Noise slope** (reads 1 to 4 % low on a wide range of tile means): the refined estimator is in sharplib (`sharp_raw_noise_frame2`) and not switched on. With it the gate (recomputed from the RAWs, together with the SD fix) read pairs 1144/1478 (+6, -3) but the eye rule failed, 20/26: owner-sharp R52_1018 fell from 46.6 to 43.9 (Soft), and 12 of 172 level-check frames moved by more than half a point (-2.6 to +0.9). Cause: a larger slope strengthens the Box Shrink, so Box Edges reads a little lower (R52_1018: 0.191 to 0.185) on a line fitted with the old slope. It needs a refit of the Box Edges line on readings made with the new slope (`analysis-scripts/levelcheck/collect_be2p.py`, whose frame list still points at the old `shoots/` layout).
    - **RAW Edge Width as a credible bound** (reading plus one sd of its line): tested and killed (`notes/eagle/2026-11-11-audit-spikes.md`): H ISO 6400 -1.1 [-2.3, -0.3], eye 20/26, Cases 5 and 7 fail. The hard minimum stays.
    - **Box Edges local range** (synthetic, no labels; same note): the kernel reads a 0.7 px edge 0.44 log2 less steep at a contrast of 8 noise sd and 0.10 less at 31 sd (ISO 12800), about 1.15 log2 px of blur between a weak and a strong edge of the same width. Subtracting the expected noise range removes most of it in a numpy emulation. Next: the correction in the kernel behind a switch, real frames (ladders, H pairs at ISO 6400 and above), then a refit of the Box Edges line.
    - **Posterior grid start**: both other lower bounds lose pair agreement (eagle); kept from -0.5 and stated as a prior.
    - **Two Airy definitions** (`merged.airy_px` against `diffraction.sigma_airy`): not done.

## Parked

Owner review, 2026-11-03: of the previously parked efforts, only **Pan Diff / Motion Seed** is worth keeping for possible
follow-up. Motion Seed already ships on the experimental Pan Diff path; the automatic detector-seeding alternative was
parked on latency. Recheck the present accuracy, runtime and available data before resuming the old plan:
[motion tracker note](../notes/2026-10-03-motion-tracker-parked.md).

The other parked efforts are not planned for pursuit: Burst Smear, sharpness thresholds and falloff tuning, Subject
mask-shift stability, an NN sharpness scorer, high-ISO noise research, an all-RAW viewing/detection/tracking pipeline,
Defocus Map, JPEG-guided masks, a single-frame blind rater and TAPIR. Their historical notes are retained, not current
work orders. This decision does not mean every underlying question was resolved, nor does it remove any shipped feature.

## Recently removed

| What | When | Where |
|---|---|---|
| JPEG Box Switch, JPEG Tone Gate, Noise Route (owner: "Alright, retire the JPEG path.") | 2026-10-27 | `merged33`, `notes/eagle/2026-10-27-own-render.md` |
| User fusion weights (sliders, Weight Page, `fusion_user.json`) | 2026-10-26 | `3c51d3e` |
| Burst order by Stage A (m27-1, `PHI_REF`): rank is the rank of S | 2026-10-26 | `merged30` |
| Band Ratio level, RAW Edge Width posterior / Line Width variants, RAW Detail as a level input (re-added on plain targets as part `rd`: merged37 off by default, merged38 on), the merged28 gate | 2026-10-25 | owner decisions, `notes/eagle/` 5bq-5br |
| Burst relativity in the score (burst-centred C, burst medians) | 2026-10-22..25 | `merged25`-`merged27` |
| ResFiLM neural ranker | 2026-10-17 | `fdef109` |
| 854 graded set as ground truth | 2026-10-17 | owner decision |
| Noise Gate, Noise Anchor; Defocus Map view | 2026-10-11 / 10-18 | `5ba7c78` |
| python and numpy box backends (sharplib required) | 2026-10-03 | `29206fa` |
