# Validation: perched-bird sharpness baseline, park field test 1 (FIELD-PARK1-PERCHED.md §6–§10)

**Written 2026-09-25 by the validator (skeptic).** Every headline number was re-derived with the validator's own code, from the frozen rating copies, the keys, `field/park1/frames.csv` and the stage-1/stage-2 files. The analyst's scripts were only used to diff results. The binding reference is §1 of FIELD-PARK1-PERCHED.md, including the §1.7 amendments A1–A6.

**Scripts.** The working folder is `$MAGPIE_RAWS/park1-work/val-perched/`, copied to `analysis-scripts/val-park1-perched/`. The copy leaves out `rerate/blind/` (copies of rater images, which carry blind IDs) and `rerate/map.csv` (validator code → blind ID). No script output contains a blind ID. To reproduce, run `cd $MAGPIE_RAWS/park1-work/val-perched && ./run_all.sh` (about 30 s). `v_rerate.py` needs `rerate/map.csv`, which exists only outside the repo.

## 0. Verdicts

| # | Claim (analyst) | Re-derived | Verdict |
|---|---|---|---|
| 1 | Integrity: frozen hashes, time order, key custody, no leaks, rules before outcome-by-group | all hold (§1) | **CONFIRMED**, with 4 notes (§1.5) |
| 2 | E1 = 0.727 [0.676, 0.775], 114 bursts / 18 runs; pooled 0.717 | 0.7270 [0.678, 0.775], runs [0.672, 0.783]; pooled 0.7170 | **CONFIRMED** |
| 3 | E2: 0.196 of judged images soft with clutter crisper; 0.694 of soft | 0.1963 [0.153, 0.242]; 0.694 | **CONFIRMED** |
| 4 | E3: box off − box on = −0.36 [−0.53, −0.14]; within burst −0.36, p 0.005 (n 17) | numbers reproduce exactly | **WEAKENED**: the box-off set is 3 different things; the part where the box was really off gives −0.30 [−0.51, −0.03], within burst −0.27, p 0.10 (§4) |
| 5 | Pass-B controls agree 0.875 (κ 0.73) ≥ 0.7 | 0.875 (21/24), κ 0.727 | **CONFIRMED**; the CI's lower end is 0.71–0.75 depending on the seed |
| 6 | Calibration Fleiss κ 0.76 (sharp vs soft 0.60) | 0.7608; 0.6044 | Numbers **CONFIRMED**; as evidence of agreement **WEAKENED**: all disagreement sits in 1 of 6 bursts (§3) |
| 7 | C2–C5 null after Holm; C5 run level −0.047, p 0.58 | −0.0466, exact p 0.5754; smallest Holm p 0.74 | **CONFIRMED** (low-power nulls) |
| 8 | C1: pre-t0 0.664 vs perched 0.717 (−0.053); bracket 0.59–0.66 | −0.053 [−0.156, +0.048]; 0.591 without REF copies | Number **CONFIRMED**; the bracket's low side is biased low. Use 0.664, better t0−2 / t0−1 separately (§5.1) |
| 9 | Reading: once the bird is located, head sharpness after takeoff ≈ the perched level | gap 2–5 points after distance matching; CIs allow ~15 | **WEAKENED**: "no detectable penalty", not "≈ equal" (§5.2) |
| 10 | Reading: the takeoff loss is in locating / box holding | not testable from this material | **UNTESTABLE** here (§5.2) |
| 11 | Lead: t0−1 less often sharp than t0−2 (−0.19, p 0.007, post hoc) | −0.194 [−0.323, −0.065], p 0.007 | **CONFIRMED as a lead**. It isn't a REF or crop artefact, but it is post hoc (§5.3) |
| 12 | Lead: body box < head box | within burst −0.21 under both box rules | **CONFIRMED as a lead**, confounded with pose and crop rule (§5.4) |
| 13 | Lead: dense clutter lower | dense − rest −0.13, permutation p 0.087 (post hoc); the declared trend is null | **WEAKENED** (§5.4) |
| 14 | Sensitivities move E1 by ≤ 1.8 points | S-sess 0.725, S-amb 0.725, S-noQ3 0.745 (86 bursts) | **CONFIRMED** |
| 15 | Rater facts: order 1 from a first session, the rest from a second; Q3 used a gradient measure in pass A | both true, with corrections (§1.3) | **CONFIRMED**. The second session is 6aba280a, not 69fc2c1d, and Q3 also used the measure in pass B, on 22 of 36 pass-A bursts in all |

**Numbers that don't reproduce:** none that matter.
- The control-agreement CI's lower end is 0.708–0.750 over 20 bootstrap seeds (analyst: 0.75).
- The smallest Holm p is 0.736 here against 0.757 (Monte-Carlo C4 p 0.184 vs 0.189).
- Pairwise κ Q1–Q4 on 3 categories is 0.89 here against 0.90.
- The validator's first S-noQ3 run gave 85 bursts. That was the validator's own bug (calibration counted over 4 raters). Fixed, it gives 86 bursts and 0.745, as the analyst reports.

## 1. Integrity

### 1.1 Frozen files, time order, key custody (`v_*` commands in `run_all.sh`; `sha256sum -c`)
- The pass-A and pass-B `SHA256SUMS` check OK. The working files in `park_blind2/` are byte-identical to the frozen copies.
- `key_bursts`, `key_images`, `ASSIGNMENT.csv` and `RATING-INSTRUCTIONS.md` have the §2.2 hashes. `key_passB.csv` is `7e81f510…`. The backups in `park1-blindkey/perched/` are byte-identical.
- Time order (EEST):
  - first rating write 20:40:33;
  - last pass-A write 23:49:52, pass-A freeze 23:50:29;
  - `key_passB.csv` and `build_b.log` 23:50:38;
  - first pass-B write 23:52:35 (transcript), last 23:59:21, pass-B freeze 23:59:42.

  Mtimes alone can be forged, but the transcript times agree with them.
- **§1 was fixed before any rating.**
  - Every edit of the report in every transcript was reconstructed (`v_prereg.py`). §1.7 was inserted at 20:28:17–20:29:12, and the last pre-rating edit (a time correction in the §1.7 heading) was at 20:38:38. The first rater tool call was at 20:39:53.
  - §1–§5 now equal the 23:12 checkpoint copy (`r52-raws/checkpoints/2026-09-24-pause/repo-docs/`) except the new status line.
- **Rules before outcome-by-group.** In the analyst transcript, the order was: `integrity.py` at 00:04:29, `rules.py` at 00:07:07, then `inventory` and `endpoints` (00:09–00:10).
  - Before `rules.py`, the analyst printed every rater note with its ID. The only key joins were covariate cross-checks (distance, species, clutter). No outcome was computed by group before the rules were fixed.
  - The analyst had seen `check_blind.txt`, which holds the calibration IDs with their settings. It's immaterial for a notes-based ambiguity rule.

### 1.2 Leak paths in `park_blind2/` (`v_leaks.py`)
- **Files:** 817 files: 806 JPEGs, 10 CSVs and the instructions. There is nothing else, and no leftover rater temp folder.
- **File times and order:**
  - all JPEG mtimes are one constant;
  - inode vs burst index: Spearman −0.06;
  - within a burst, inode vs frame order +0.01 and image number vs frame order +0.01.
- **File size:** JPEG size vs the image's sharp share is Spearman +0.03, so file size doesn't carry the outcome. The median size is 386 / 413 / 438 kB for head / body / none, but no rater listed file sizes.
- **Pass B:**
  - rescue vs control against b-number: Spearman +0.18 (62 files, not significant);
  - against inode −0.04, against size −0.03 (404 vs 401 kB), against ASSIGNMENT_B order +0.02.
- **Metadata:** exiftool finds only the System / File / JFIF / Composite / ExifTool groups in all 806 JPEGs.

### 1.3 Raters, from the session transcripts (`v_provenance.py`, `v_prov2.py`, `v_session1.py`, `v_q3grad.py`, `v_q3conc.py`)
- **Sessions.**
  - Each Q rater's order 1 was written by a first session: 1da3a827, 20:39:53–20:41:07 EEST, in the tmpfs copy of the folder.
  - Orders 2+ and all of pass B were written by a second session: **6aba280a** (not 69fc2c1d, which holds older batch work), 23:17–23:59.
  - Both sessions ran `claude-opus-5-5`.
  - All 772 frozen rows can be traced to the rater's own appends. 763 match an append heredoc verbatim, and 9 were written with quoting my regex misses, in the same rater's own transcript. No row was written twice, and no other agent wrote to a rating file.
- **No rater touched anything outside `park_blind2/`:**
  - no key, no `park_blind/`, no exiftool, no other rater's CSV or temp folder;
  - the prompts carry no group, setting or rescue/control information;
  - the only other injected messages are the harness's image-downscale notices.
- **Tools.** All four raters zoomed with PIL: 2–4.5× crops of the 1:1 images, some with gamma lift. They wrote temp folders `_Q?tmp/` inside `park_blind2/` and deleted them.
- **Q3's gradient measure is confirmed, and it was used more than "a cross-check in pass A":**
  - `sh.py` measures gradient energy at two scales and a p99 ratio. It ran 31 times: on **22 of Q3's 36 pass-A bursts** (orders 4 and 9–36; 102 of Q3's 159 judged E1 rows) and on 6 pass-B bursts.
  - Within a burst, Q3's calls follow it closely. A sharp-called image has a higher gradient mean than a soft-called one in 0.91 of 65 pairs (p99 0.89, ratio 0.85). The highest-ratio image was called sharp in 19 of 20 sets.
  - Q3 also viewed zoomed crops every time. So the calls are instrument-assisted, and the instrument is relative within a burst while the instructions ask for an absolute criterion. Whether each call was visual can't be decided.
  - Impact: dropping Q3's rows of measured bursts gives E1 0.740; S-noQ3 gives 0.745.
- **Order 1:** the four order-1 bursts are non-calibration bursts with 17 judged E1 images, and S-sess gives 0.725. Confirmed.

### 1.4 §1 rules as declared (`v_rules.py`, `v_passb_rules.py`)

| Rule | Check | Result |
|---|---|---|
| §1.1 sample | stage-1 main rater takeoff = no and judgeable = yes | 124 = the key set; 8 unclear and 5 not judgeable excluded |
| K = 5, j_i = floor(i(n−1)/4 + 0.5) | against bursts rebuilt from frames.csv by timestamp | 124/124 bursts, n equal too |
| §1.2 box state | af_mode single, one non-degenerate box, 2 % square rule | 620/620; 13 "head" boxes are not exactly square |
| A1 crop side | 1024 × 1024 | 620/620 |
| A2 rescue rule | from the frozen pass-A files | 31/31, same zones; shift one cell (half for cut_off) in 31/31; 7 `other_bird` / `which_bird` rows with zone `out` not rescued (as declared) |
| A2 controls | judged pass-A image of the same list, not a rescue, offset ≤ 0.3 side | 31/31 valid, max offset 0.29; 25 of 31 in a rescue burst |
| A2 pass-B rater | Q(k mod 4)+1; calibration to the rater with the fewest | non-calibration all correct; the 6 calibration images went to Q2 |
| Settings | TS / A/D / WAT from the maker notes | 0 mismatches, WAT on in all 620 |
| E1, E2, E3, calibration, C1–C5, Holm | re-implemented | same definitions; §9 choices reproduce |

### 1.5 Deviations and notes the report doesn't list
1. **E3's A2 wording "(the box was on another bird or object)" is false for most judged rescued subject-box frames.** The rule was applied as declared, but its label is wrong (§4).
2. **Raters used zoom tools, and Q3 a numeric measure** (§1.3). The instructions don't forbid tools, but they ask for an absolute visual judgement.
3. **Four blind IDs are in the repo:** in the §6.2 text of FIELD-PARK1-PERCHED.md and in the repo copies of `rules.py` and `common.py`, next to species and rater descriptions. HANDOFF.md holds four more.
   - The report's statement that repo outputs carry no blind ID is true of the outputs, not of the report and the scripts.
   - This doesn't matter now, but it does if the material is ever re-rated.
4. **The calibration κ CI resamples images,** which ignores that the 30 images come from 6 bursts (§3).
5. **Threat §4.5** ("245 of 737 stage-2 images … likely downscaled") has no support in the transcripts (`v_downscale.py`).
   - All 69 harness downscale notices are for images whose long side is above 2000 px. None followed any of the 174 Reads of stage-2 crops above 1.15 MP (long side ≤ 1420).
   - Stage-2 pre-t0 crops above 1.15 MP were called sharp *less* often (0.455, n 33) than the rest.
   - Whether the model resizes internally can't be seen.

## 2. The validator's blind re-rating

**Declaration** (`rerate/DECLARATION.md`, written 00:32:19; the sample was drawn 00:32:28, before any rater file was opened):
- **Seed:** numpy `default_rng(31415926)`.
- **Strata:** 10 of the 29 pass-A `none` images, 22 of the 591 subject-box images, and 6 of the 31 pass-B rescues. That is 38 images in a random order, copied as `r01…r38` with each burst's wide sheet.
- **Procedure:** the mapping went to `map.csv`, which stayed unopened until the ratings were written. The 38 ratings were frozen at 00:38:44 (`MY_RATINGS_SHA256`, `d98da27b…`).

**Limitations:**
- I rated each image with its wide sheet but without the burst's other four crops, which the raters used as a reference.
- I am the same model as the raters, so this isn't an independent human check.
- I knew that 10 of the 38 were `none` images, but not which.

**Agreement** (`v_rerate.py`; against the list rater, the majority for 1 calibration image, the pass-B rater for rescues):

| Set | n | 3-category agreement (κ) | Both judged: agreement (κ) | Sharp share, mine vs theirs |
|---|---|---|---|---|
| All | 38 | 0.71 (0.55) | 29: 0.72 (0.45) | 0.55 vs 0.48 |
| Pass A | 32 | 0.75 (0.60) | 26: 0.73 (0.47) | 0.58 vs 0.46 |
| Pass A, subject box | 22 | 0.68 (0.44) | 19: 0.68 (0.33) | 0.68 vs 0.58 |
| Pass A, `none` | 10 | 0.90 (0.83) | 7: 0.86 (0.59) | 0.29 vs 0.14 |
| Pass-B rescues | 6 | 0.50 | 3: 0.67 | 0.33 vs 0.67 |

- 5 of my 10 `none` items came from the two analyst-located (A3) bursts. I called all 5 soft, as Q3 did.
- On images both called soft, clutter_sharp agreed 9/10.
- **Reading:**
  - Agreement at 1:1 is ~0.7 on sharp vs soft, below what the calibration κ suggests.
  - I was more lenient than the raters, so E1 is not inflated by leniency, and its absolute level carries a criterion uncertainty of about ±10 points.
  - The E3 direction reproduces on my own calls: box off 3/10 sharp, subject box 13/19.

## 3. E1, E2, controls, calibration
- **E1** reproduces to 4 decimals, including the sample flow (2 bursts without a subject box, 8 with < 2 judged images) and the rater means (Q1 0.722, Q2 0.740, Q3 0.675, Q4 0.743).
  - The rater effect is not significant (variance of rater means, permuted within run: p 0.81). After adjusting for each list's distance mix, Q3 is −0.045.
  - There is no position effect within a burst (sharp share 0.73 / 0.71 / 0.75 / 0.70 / 0.70 by sampled position), so the K = 5 rule doesn't bias E1.
- **The A5 "box on the bird" inference:** restricting to Canon head boxes (exactly square) gives **0.772 [0.721, 0.822]** (92 bursts). Body boxes only give **0.642 [0.529, 0.753]** (42 bursts). So E1 main mixes a head-box ceiling of ~0.77 with a body-box level of ~0.64. Any takeoff comparison should match the box kind.
- **E2** holds with a head box on the head: 0.166 [0.126, 0.209] of judged images are soft with clutter crisper, and 0.72 of the soft ones. So "the lens sits off the head while the box is on it" is not an A5 artefact.
  - The body-box figures are 0.269 and 0.65.
  - Q4 marks clutter_sharp less often (0.54 against 0.72–0.76).
- **Controls:** 21 of 24 agree. By pass-B rater, pass A vs pass B sharp share is Q1 0.60 → 0.80 (5), Q2 1.00 → 0.80 (5), Q3 0.56 → 0.56 (9), Q4 0.60 → 0.40 (5). There is no systematic pass-B leniency.
- **Calibration:** without the one hard burst (B247, head tucked), all four raters agree on all 25 other images (κ = 1.00). The hard burst alone gives κ −0.15.
  - A burst-cluster bootstrap gives κ [0.31, 1.00] for 3 categories and [0.20, 1.00] for sharp vs soft.
  - So the 0.76 describes easy bursts plus one split. It doesn't measure agreement on typical hard perched frames; my re-rating (κ ~0.45) is the better guide.

## 4. E3: what the box-off set is made of
The 42 box-off images are three different things:

| Component | Judged images (bursts) | Sharp | Raters |
|---|---|---|---|
| A3: the camera never had a subject box in the whole burst; head located by the analyst | 10 (2) | 0.00 | all Q3 (both bursts landed in Q3's list); 5/5 soft in my re-rating too |
| `none` frames after a box (last / next box position), pass A and rescued | 13 (6) | 0.38 | Q1 2, Q2 5, Q4 3, Q3 3 |
| Rescued subject-box frames where the **box was on the bird's body** (head at or beyond the body-box edge, cut by the 1024 crop) | 11 (5) | 0.64 | Q3 6, Q4 5 |
| Rescued subject-box frames with the box **off** the target | 6 (6) + 2 ambiguous | 0.50 (0.38 with the ambiguous) | mixed |

- **The geometry rule** (`v_rescue_geom.py`, `v_e3_reclass.py`; post hoc, set after seeing the per-rescue table): d is the distance from the AF-box centre to the rescue-crop centre, in box sides.
  - On: a body box with d ≤ 0.8.
  - Off: d > 1.3, or an exactly square head box with d ≥ 1.0.
  - The classification is the same for any on-threshold in [0.8, 1.1) and off-threshold in (1.2, 1.4], because the observed d values cluster at 0.4–0.8, 1.0–1.2 and ≥ 1.4.

**Variants (box off − box on):**

| Box-off set | Pooled [CI] | Within burst, n, sign-flip p |
|---|---|---|
| Declared (all 42) | −0.360 [−0.536, −0.144] | −0.363, 17, 0.004 |
| Box truly off: `none` after a box + off rescues (19 images, 12 bursts) | **−0.296 [−0.510, −0.033]** | **−0.273, 11, 0.10** |
| The same + ambiguous as off (21) | −0.334 [−0.527, −0.092] | −0.347, 12, 0.048 |
| The same, no Q3 row anywhere | −0.337 [−0.587, +0.008] | −0.375, 8, 0.061 |
| Box-on-body rescues vs E1 (a crop / pose effect, not box off) | −0.081 [−0.423, +0.156] | −0.400, 5, 0.13 |
| A3 only (never detected) | −0.717 | – |

- **Verdict: WEAKENED.**
  - The direction holds in every split and in my blind calls.
  - The declared within-burst p 0.005 rests largely on rescues where the box was on the bird's body.
  - With the box really off, the drop is about 30 points with a CI reaching −3, and within burst it is not significant (p 0.10, n 11).
  - Q4's 0.78 box-off sharp share is mostly box-on-body rescues (B54 ×3, B77 ×2).
  - "No subject box at all" (A3) is a detection failure, not "the box left the bird". Report it separately.

## 5. C1, the reading and the leads

### 5.1 C1 and the REF bracket (`v_c1.py`, `v_c1ref.py`, `v_c1c.py`, `v_c1d.py`)
- **Re-derived:** 80 bursts, 151 pre-t0 images, 137 judged in 75 bursts and 14 runs; 0.664 vs 0.717, −0.053 [−0.156, +0.048]. Within run: −0.057, p 0.32. Crops ≤ 1.15 MP: +0.014. Side < 1400: −0.037.
- **Which side of 0.59–0.66?**
  - 49 of the 151 pre-t0 images are REF frames. 30 of them are frames the stage-1 main rater had called sharp at 1:1, and stage 2 called those sharp 0.93 of the time. The other 17 were REF fallbacks, and stage 2 called only 0.50 of them sharp even though the REF was the same frame.
  - So seeing the frame as its own REF doesn't force a sharp call (anchoring is weak), while REF status is selected on an independent sharp call.
  - **Dropping REF copies therefore biases the share down; 0.591 is a lower bound, not an estimate.** The declared 0.664 is the less biased number.
- **For future reads,** report t0−2 and t0−1 separately:
  - t0−2: 0.757 (REF copies dropped: 0.716), equal to the perched level;
  - t0−1: 0.572 (0.440).
  - Or rebuild stage 2 without a REF inside the rated window.

### 5.2 "Located heads after takeoff ≈ perched"; "loss = locating"
- **Distance-matched perched baseline** (`v_extra.py`; E1 per band reweighted to each phase-B arm's primary-burst mix):
  - TS −2: 0.70–0.71 against phase B 0.662;
  - TS +2: 0.70–0.73 against 0.688.

  The gap is 2–5 points, inside the CIs (stage-2 window 0.658 [0.567, 0.738] re-derived; window − perched −0.059 [−0.162, +0.035] is the analyst's `c1.txt`).
- **Within stage 2, by time** (`v_c1time.py`): t0−2 0.757, t0−1 0.572, t0…t0+4 0.599 [0.485, 0.698] (61 bursts), t0+5…9 0.698 (34), t0+10…14 0.705 (27).
  - The pattern is a dip around push-off and the first ~150 ms, then recovery to about the perched level.
  - The later bins lose bursts (survivor selection).
- **Verdict on "≈ perched": WEAKENED.**
  - What the data support: no detectable penalty on located heads outside the first ~5 frames; a penalty of up to ~15 points is not excluded; different raters and protocol.
  - The "no drop from pre-t0 to the window" comparison holds only because pre-t0 contains t0−1.
- **Verdict on "the takeoff loss is in locating / box holding": UNTESTABLE here.**
  - E3 is perched-only.
  - Phase B's "locatable" (a stage-1 rater could find the head in the wide view) also fails when the bird leaves the frame or the panel, which is framing, not AF.
  - The locatable shares (51 % / 36 %) were not re-derived here.
  - It is a plausible reading consistent with F1 and F3, not a finding of this test.

### 5.3 Lead: t0−1 < t0−2 (`v_c1.py`, `v_c1b.py`)
- **Reproduces:** −0.194 [−0.323, −0.065], p 0.007, 62 bursts.
- **Not a REF artefact:** REF copies are more common at t0−1 (30 vs 19) and push t0−1 *up*. In the 27 bursts where neither frame is a REF copy, the difference is −0.259, p 0.064.
- **Not a crop artefact:** the median crop is 0.61 MP at both frames, with 23–25 % above 1.15 MP.
- **Not one rater:** each stage-2 rater is lower at t0−1 (S1 0.92 → 0.58, S2 0.76 → 0.48, S3 0.81 → 0.77, S4 0.63 → 0.31).
- **Blur types** of t0−1 soft rows: defocus 16, unclear 17, motion 5.
- **Caveats:**
  - It is one of about 15 post hoc C1 variants.
  - t0 is the stage-1 rater's "first frame visibly off the perch", so t0−1 is the push-off frame by definition.

  It stays a **lead**, consistent with the t0…t0+4 dip.

### 5.4 Leads: body box, dense clutter
- **Body − head within burst:** −0.212 as built and −0.214 with exact squares (46 and 50 bursts).
  - It is confounded with crop rule: "whole body box" crops were sharp 0.49, predicted-head crops 0.67 and large-body-centre crops 0.92.
  - It is also confounded with pose: FB2 "from behind / turned away" notes are 30 % vs 7 % (analyst's `posthoc.txt`, not re-derived).
  - It agrees with screen finding F7. It stays a lead.
- **Dense clutter:** mean p_b 0.611 against 0.73 for the rest.
  - The post hoc permutation gives p 0.087. The dense bursts are 14, in 7 runs, 8 of them at 8–16 m and 4 at > 40 m.
  - The declared trend test is null (ρ +0.002). "Lead" is generous; call it descriptive.

### 5.5 C2–C5 and Holm (`v_ctests.py`)
- **C2:** −0.057, p 0.584.
- **C3:** ρ +0.002, p 0.982.
- **C4:** ρ −0.125, p 0.184; with DOF, ρ −0.123.
- **C5:** run level −0.0466, exact p 0.5754 (3,003 splits); within block +0.003, within distance band −0.014.
- **Holm:** the smallest adjusted p is 0.74.
- **Time order:** the TS arms mostly alternate run by run (runs 1–7 strictly), so C5 is interleaved at run level.
- The nulls are uninformative below ~16–23 points (MDE).

## 6. Confounds checked and the result

| Confound | Result |
|---|---|
| A5 "box on bird" inferred from the crop | E1 is 0.77 with a head box, 0.64 with a body box; E2 holds with a head box |
| Target identity | S-amb 0.725; 7 `other_bird` / `which_bird` rows with the target out of the panel are in neither E1 nor E3 |
| K = 5 coarse shares | no position bias; affects only the power of the C-tests |
| Rater strictness × list composition | no rater effect on E1 (p 0.81); E3's box-off rows are structurally Q3-heavy (A3 bursts in Q3's list; Q2's rescues go to Q3) |
| Distance ≡ species | C2 as declared; E1 by band 0.81 / 0.71 / 0.74 / 0.67; the phase-B comparison was re-done distance-matched |
| C1 REF-frame bias | 0.591 biased low; use 0.664 or split t0−2 / t0−1 |
| Stage-2 vs pass-A crops / raters | no downscale notices for crops ≤ 1420 px; big crops were rated *less* sharp; different raters and criterion remain |
| Post hoc t0−1 lead | not a REF or crop artefact; post hoc |
| Multiplicity | Holm over the 4 declared tests correct; leads labelled; C1 variants about 15 |

## 7. Most informative next test
**Re-rate the existing park1 takeoff bursts under this material's protocol.** No REF; 1024-px 1:1 crops at the AF box; a pass-B rescue with controls; the box state from the maker notes.

- **Frames:** t0−3, t0−2, t0−1, t0+1, t0+3, t0+6 and t0+10 of the ~80 stage-2 takeoff bursts, about 560 images.
- **Controls and calibration:** ~60 perched images interleaved as within-list anchors, and a calibration set of 8 bursts drawn at random within a stratum of hard bursts (pass-A disagreement or soft-heavy), not only easy ones.
- **Raters:** four fresh sessions, about 155 images each, about 30–45 minutes each at the pass-A pace (34–35 bursts took 25–33 min). No new shooting: it uses CR3s on disk.
- **What it settles:**
  - C1 like for like;
  - the t0−1…t0+4 dip;
  - sharpness after takeoff split by box state (head box / body box / none / box elsewhere), which is the direct test of "loss = box holding, not focus".
- **Power:** paired t0−2 vs t0+1…t0+3 within burst over ~75 bursts, with an assumed paired SD of ~0.45, gives an MDE of about 15 points. That is enough for the dip seen here (−15 to −20), not for small effects.
- **TS:** perched frames can't answer it (C5 MDE 16–23 points). A field TS test needs takeoffs: about 150–175 per arm for a 15-point MDE (phase-B validation).

## 8. Proposed AF-FINDINGS text
- **F32 ✔ (field, 2026-09-24 park; validated). Perched baseline: with the AF box on a perched bird, the head is sharp in about 0.72 of frames, not 1.0.**
  - The mean over bursts is 0.727 [0.676, 0.775] (114 bursts, 18 runs; blind raters, 1:1 crops at the AF box).
  - With a Canon head box it is 0.77 [0.72, 0.82]; with a body box 0.64 [0.53, 0.75].
  - Soft perched frames are almost all defocus, and 0.69 of them have something at another distance crisper (0.72 even with a head box): the lens can sit off the head while the box is on it.
  - No difference by TS (−4.7 points, p 0.58; MDE 16–23), tone, clutter or distance.
  - Raters agree at 1:1 about 0.7–0.9 on sharp vs soft, depending on the burst, so absolute shares carry ±~10 points of criterion.
- **F32a ~ (lead).** When the box is really off the target (no subject box after one, or a box on something else), the head is sharp about 30 points less often: −0.30 [−0.51, −0.03], thin (19 images).
  - When the camera never detects the bird, the head is soft (0/10, 2 bursts).
- **F32b ~ (lead, post hoc).** Around takeoff, sharpness dips from 0.76 (t0−2) to 0.57 (t0−1) and 0.60 (t0…t0+4), then returns to about 0.70.
  - This has to be retested like for like (§7) before it counts.
- **Note on F30 (phase-B TS null):** the perched baseline is the same in both TS arms (C5), so the null isn't a baseline artefact.
- **Note on F31 (box at takeoff):** F32a supports "box off → soft" on perched birds only. That the takeoff loss *is* box holding remains an inference.

## 9. Files
- **Report:** `<repo>/FIELD-PARK1-PERCHED-VALIDATION.md`.
- **Scripts and outputs:** `$MAGPIE_RAWS/park1-work/val-perched/` (`run_all.sh`, `vcommon.py`, `v_*.py` → `v_*.txt`, `rerate/`), copied to `analysis-scripts/val-park1-perched/` without `rerate/blind/` or `rerate/map.csv`.
- **Read only:** the frozen copies in `park1-blindkey/`, `park_blind2/`, `park_blind/`, the `park/` keys, `perched/key_*.csv`, `field/park1/frames.csv`, `analysis-scripts/park1/phaseA/bursts_ge10.csv`, `park/phaseB/{crops_geometry,bursts_primary}.csv` and the session transcripts.
- **Not touched:** af_*.py, field/*.py, the analyst's files, `park_blind/`, `park_blind2/`.
