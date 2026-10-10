# Zone Reach *(proposed)*: AF zone expansion for frames whose AF box holds no measurable edge

eagle, 2026-10-11. Design note for magpie; nothing here is runtime code. Prototype:
`notes/eagle/proto/2026-10-11-zone-expansion.py` (PROTOTYPE, numpy, synthetic data).

Label sources used below: **human** = the user's own grades (spot 9, round 7, the 854 set). **agent** = agent
investigation or visual checks (the noedge-bursts note, sparrow's R52_1504 check), never presented as human.

## 1. Recommendation

- Name: **Zone Reach** *(proposed)*.
- When the AF box has no JPEG edge tile (No-Edge Rule frames), grow the measured zone to the nearest edges that sit on
  the same surface as the point the camera aimed at. Read them with **RAW Edge Width**, and give the frame a p from the
  existing rescue model with the grown zone's x_E.
- Start the growth at the camera's own **AF tracking area** (maker-note AFTrackingArea, the eye on Eye AF) when it is
  valid. Otherwise start at the AF box centre.
- Bound the growth by three limits:
  - a **depth reach**, from FNumber, FocalLength and the focus distance;
  - a box cap of 1.5 box sides from the seed centre;
  - the **subject interior** of the detector mask.
- Never pick the sharpest window. Synthetic checks show the sharpest-window rule (the Subject Tiles and Anchor Zone
  logic) reads a sharp twig around a soft subject as sharp. That is the round-7 failure mode.
- Phase 1 changes only frames that the No-Edge Rule now leaves without a p. On the 854 set it is a no-op by
  construction, because none of those frames is noedge.

## 2. Evidence the design rests on

- Spot 9 (**human**, 24 JPEG-noedge face frames, Eye AF, ISO 3200-25600; `notes/2026-10-11-spot9-results.md`).
  - 19 of 24 were graded sharp or mid. The No-Edge Rule is too pessimistic on these frames.
  - The rescue p, with RAW Edge Width inside the small AF box, ranks them poorly: AUC 0.615 [0.333, 0.879].
  - Of the 6 rescue-soft items, none was graded soft.
  - Cause: the core in a 270-300 px box is a few lash and lid pixels, with se around 0.56. The posterior then shrinks
    x_E toward the prior.
- Card noedge share (**agent** investigation, `notes/2026-10-11-noedge-bursts.md`): 107 of 861 frames are noedge,
  19.5 % of them at ISO >= 12800.
  - The noedge boxes are small (median 270 px) and sit on the forehead, cheek or a closed lid.
  - Subject Tiles with Anchor Zone picks hair at the forehead. Hair is a different depth (section 3).
- R52_1504 (sparrow, **agent**; the parallel check):
  - Not a bug. The rating pass and the Library View measure the same AF box.
  - The box covers forehead skin and an eyebrow, with 0 edge tiles. The library's contrast tiles come from the
    glasses rim along the box's lower edge.
  - The camera's **AF tracking area lies on the eye**, mostly outside the AF box. A face box seeded there gave subject
    p 0.65.
  - So the camera already says where it aimed, and Zone Reach should start there.
- Round 7 (**human**, birds mostly): the noedge strata are mostly soft.
  - Rescue stratum: 35 items, graded soft 28, mid 3, sharp 1, skip 3.
  - noedge_none: 15 of 15 soft.
  - Rescue-sharp level: 0 of 4 graded sharp (the old rescue was killed).
  - So expansion must not make up sharpness from twigs or background around a defocused subject. Specificity is the
    main risk.

## 3. Problem and observation model

- Quantity: the defocus blur sigma at the point the camera aimed at (the AF tracking area or the AF box centre), in
  sensor px. The Fusion Score maps it to P(sharp).
- Observation: G1 and G2 mosaic planes. In each, I = (scene * PSF_optics * PSF_defocus(z(x))) sampled + Poisson-Gaussian
  noise, var = a m + b (Frame Noise a, Dark Strip b).
- Inside the AF box the scene has no edge, so the blur there cannot be observed. We observe the blur of edges at other
  image points x', whose depth z(x') may differ from the aimed depth z0.
- Defocus at depth offset δ (thin lens, focus distance fd; derived):
  - blur disc diameter b = K δ / (fd − δ), with K = f² / (N (fd − f));
  - Gaussian-equivalent sigma about b / 4.
- Two points at depth difference Δz differ in defocus sigma by about K Δz / (4 fd) on the sensor, to first order.
- If the surface between the seed and the edge is continuous with |dz/dx| <= slope:
  - lateral object distance = r_px · pitch · (fd − f) / f;
  - this gives Δsigma_px <= slope · r_px · f / (4 N fd), and the **pitch cancels**.
- Hence the depth reach, in sensor px:

      r_depth = 4 N fd sigma_tol / (slope f)

  - Derived. Checked numerically against the exact thin-lens form in the prototype: 277 px against 275 px for RF50
    f/1.4 at 1.65 m, sigma_tol 0.5, slope 1/3.
- Worked cases (EXIF values; fd from Canon 0x4058, `field/meta.py` `focus_mm`):
  - RF50 f/1.4 at 1.65 m:
    - r_depth 277 px, about 1.0 box side;
    - depth tolerance 12.9 mm;
    - object pixel 0.14 mm, so the reach is about 39 mm on the face.
    - Within reach: the eye, lids, lashes, brow and nose bridge.
    - Out of reach: forehead hair, which lies 40-80 mm behind the eye at 50-80 mm lateral, about 1.5-3 px of sigma
      (derived from typical face geometry, a guess).
  - 500 mm f/7.1 at 20 m: r_depth 1704 px, so the box cap binds. The whole bird lies within 97 mm of depth tolerance.
    A twig a metre behind the bird is not, but lateral distance cannot see that: it is an **occlusion**. The subject
    mask has to catch it (section 5, step 4).
- Glasses rim (1504):
  - Vertex distance is about 12 mm, which gives Δsigma about 0.46 px at f/1.4 and 1.65 m (derived). That is at the
    tolerance.
  - Eye in focus: the rim reads about sqrt(0.75² + 0.46²) = 0.88 px (still sharp, conservative).
  - Focus on the rim instead: the eye is about 0.88 px. The harm is small at this distance and grows at closer range.
  - Handled by the component consistency check (step 7), not by the reach.
- AFPointsInFocus does not help here: single-box Eye AF frames carry no in-focus point list (`field/frame.py`). It
  applies only to multi-box frames.

## 4. Approaches considered

### A. JPEG Grow: run the library box features on a grown box and feed the Fusion Score unchanged

- Pro: one cheap call; the same model; no RAW cost.
- Con:
  - The cause of noedge at ISO >= 12800 is in-camera NR erasing lash and lid edges in the JPEG. A bigger JPEG box
    mainly adds structures that survived NR: high-contrast rims, hair, background.
  - The library's tile statistics (fa_tile75 is a top percentile of tile steepness) are a sharpest-tile pick: rule S
    below.
  - The model was fitted on AF-box sizes.
- Predicted: R52_1504-type frames would read from the glasses rim, and round-7 birds from twigs. High false-sharp risk.

### B. Zone Reach (pick): nearest-first grown zone, RAW Edge Width, depth reach + subject interior

- Pro:
  - Noise-robust: the G1 x G2 cross energy has no noise bias.
  - Local and thin-edge capable.
  - The stopping rule is nearly blur-invariant.
  - It gives an se, so it can abstain honestly.
  - Every camera quantity comes from the frame.
- Con:
  - A bigger RAW window (cost, section 7).
  - The precision limit at C/sigma_n < 3 (KNOWLEDGE 5c): many ISO 25600 frames will still abstain.
  - The rescue model was fitted on box readings.

### C. Subject Fusion on noedge frames (auto Anchor Zone)

- Pro: existing machinery, and the user saw subject p 0.65 on 1504.
- Con:
  - It needs the detector and a T or Auto Seed run.
  - Anchor Zone picks the sharpest 3 x 3 block that overlaps the anchor: rule S, with hair on the 250-253 bursts.
  - The zone has no depth limit.
- C becomes acceptable only if its zone search is restricted by the depth reach and the nearest-first rule, which turns
  it into B on JPEG tiles.

Pick: **B**. Run A as a negative control in the spike, because it is cheap and its failure is informative.

## 5. Algorithm (Zone Reach)

Inputs per frame, all from the file:

- FNumber (it includes the extender factor);
- FocalLength;
- fd_mm (`meta.focus_mm`: 0x4058, else the bracket midpoint);
- the AF box;
- AFTrackingArea and AFDetectedParts (`field/fastmeta.py` keys);
- the detector instance mask and its scale mask_k (`field/subject.py`), when present;
- Frame Noise a, Dark Strip b, black and white levels (as RAW Edge Width uses them now).

Steps:

1. **Trigger.** All of these hold:
   - single AF box;
   - `merged.no_edge(feats)` is true;
   - the Noise Gate is on (the RAW features exist);
   - the box reading is not already an accepted rescue (state edge, se <= 0.35).

   Phase 2 (a variant, off by default) also triggers on frames that have JPEG tiles but a RAW state of none or
   lowsnr. Phase 2 must pass the 854 test.
2. **Seed.** Take the centre c0 and the size of the AF tracking area when all of these hold:
   - the AF tracking record is valid (the `15 00` rule of `notes/r5m2-maker-note-tags.md`);
   - AFDetectedParts holds Eye or Face;
   - the area maps inside the image.

   Otherwise take the AF box. **Open item:** the AFTrackingArea coordinate frame (four u16) must be mapped to image px
   and checked on frames where the screen or EVF shows it. Sparrow drew it for 1504, but the mapping is not in the code
   or the notes. The seed's own zone is measured first. On 1504 it is the eye, so the growth may never be needed.
3. **Reach.**

       R = min(R_CAP · L_box, r_depth)

   - L_box is the long side of the seed box. R_CAP = 1.5.
   - r_depth = 4 N fd SIGMA_TOL / (SLOPE f), with SIGMA_TOL 0.5 sensor px and SLOPE 1/3.
   - fd unknown (NaN, 'bracket-inf' or 'none'): R = R_CAP · L_box, and the result is flagged "depth unchecked". Phase 1
     then requires a subject mask.
   - SLOPE and R_CAP are assumptions to sweep (section 8), not measured values.
4. **Region.** The detector instance under the seed (the Nearest Subject rule, anchor = the seed), eroded by its
   boundary uncertainty: u = max(12 sensor px, one mask cell in sensor px from mask_k).
   - The interior variant is the default. Contour edges are subject-against-background boundaries: on a face they lie
     at the cheek or hair line, at another depth.
   - The "with contour" variant (mask dilated by 6 px) is a spike option for birds, where the silhouette lies within
     the depth tolerance.
   - **No mask: no expansion.** The frame stays noedge with the reason "no subject mask for Zone Reach". Without a mask,
     the lateral reach cannot see an occlusion (the twig behind a bird).
5. **Grow.** Zone_k = seed box ∪ disc(c0, r_k), with r_k = k · 0.25 · L_box and k = 1, 2, ... while r_k <= R.
   - The core is RAW Edge Width's confirmed core, recomputed on the grown window (the same T_GRID and FDR rule).
   - Counted core = core ∩ Zone_k ∩ Region.
   - Stop at the first k where the information in the counted core reaches Q_STOP and the opposed count is
     <= FDR_MAX · core.
     - Information is Σ over the core of z1 · z2 at the coarse scale SC (z1, z2 the per-plane coarse z). It is
       nearly blur-invariant: the coarse gradient peak of a step falls only to 0.93 at s 2.5 against s 0.8 (checked,
       prototype check 2).
     - So the stop does not favour sharp edges.
     - The prototype stops on a core count (N_STOP = 60). Real noedge boxes already hold 340-1157 core px with se 0.56,
       so a count is not the right stop. Q_STOP should be calibrated on synthetic steps so that a straight step gives
       se about 0.30 at the stop. This is the first sparrow task.
6. **Read.** Run RAW Edge Width (energies, p guard, jackknife se) once on band = dilate(core, BAND) ∩ Zone_k ∩ Region.
   - Accept when the state is edge (core share <= 0.5 of the zone, so not texture), not pinned, and se <= 0.35.
   - If not accepted, continue to k + 1. The zone only grows, so a later reading contains the earlier pixels and does
     not hop between windows.
   - If R is reached without an accepted reading, the frame stays noedge.
7. **Component consistency (the depth conflict guard).** Split the accepted core into connected components with at
   least 4 blocks, and read each one.
   - If any two components differ by more than 2 sqrt(se_i² + se_j²) in log2 s, keep only the component nearest to c0
     and flag "depth conflict". A conflict caps the level at likely.
   - This targets the glasses rim, a stray hair strand and a twig that crosses the mask: thin, high-contrast and at
     another depth. Their energy dominates an energy-summed reading.
   - Also flag components whose profile exponent p >= 1.2 (a line, such as a rim or strand). Spike option: leave line
     components out when step components exist.
   - Not prototyped. Derived only.
8. **Score.** p = the rescue model (F1 without fa_tile75; spike D5 coefficients, eagle C4), with x_E from the grown
   zone. The JPEG inputs keep their box values (fa_p, fa_sn), and the RAW Detail pair keeps the box values. The levels
   use the merged cuts 0.78 / 0.31 / 0.14.
   - Variant "sharp-only": the level is sharp only if y_post + 1.64 se <= log2(1.2) holds on the grown reading.

## 6. Reporting, the No-Edge Rule and Subject mode

- Columns:
  - `zr_state` (none, nomask, edge, conflict);
  - `zr_seed` (tracking, box);
  - `zr_rect`, the bounding box of the grown zone in image px;
  - `zr_radius`, in box sides;
  - `zr_s`, `zr_se`, `zr_core`;
  - `zr_x_E`;
  - `zr_flags` (depth unchecked, conflict, line).
- Level source "expanded zone". The frame keeps the noedge reason in its why text: "no edge in the AF box; read at the
  nearest edge of the same subject".
- UI: draw the grown zone (disc ∪ box, or its bounding box) dashed in the AF-box colour. Tint the core pixels in the
  Library View, as the round-7 overlay does. A conflict shows which component was read.
- No-Edge Rule: unchanged as a rule. Zone Reach is a second chance that runs only where the rule fired. With Zone Reach
  off, behaviour is identical.
- Subject mode: unchanged. The Subject Fusion zone has its own reading. Zone Reach is an AF-box-mode reading.
  - Optional later step: replace Anchor Zone's "sharpest block overlapping the anchor" with "nearest qualifying block
    within the depth reach", for the same reason.
- Version bumps: a new column set and a level change need CACHE_V and MODEL_V bumps, and an ALGORITHMS.md row
  (*(proposed)*).

## 7. Cost

- Today the RAW step decodes the rows of the box window from column 0 (`rawgate._noise_read`).
- Zone Reach needs rows c0 ± R plus margin, so about 3 box heights instead of 1.
- The trigger is known before the RAW step (fa_tile75 comes from the JPEG pass). So decode the grown rows once, in the
  same read, only on triggered frames (12 % of the card, about 20 % at ISO >= 12800). No second decode.
- Estimate: +25-45 % RAW time on a high-ISO card. This is a guess, to be measured.
- The filters run on the grown window only. Growth steps reuse the same maps.

## 8. Risks

- R1. Occlusion inside the mask (glasses rim, hair over the eye, a twig across the bird). Mitigation: step 7. Residual
  risk when the occluder is the only edge in reach.
- R2. Mask errors:
  - a person mask that includes hair or a hand;
  - a bird mask that bleeds onto a perch.
  Mitigation: erosion u and the depth reach. A perch touching the feet stays a risk.
- R3. Slope assumption: a face is curved, and the nose bridge is steep. Sweep SLOPE over 1/2, 1/3 and 1/5.
- R4. Mixed-depth energy sum: inside the reach, edges up to SIGMA_TOL apart are summed. The bias is at most 0.5 px of
  sigma in quadrature (by construction).
- R5. Selection bias of the "continue if not accepted" rule: growth continues when se > 0.35, which correlates with
  low contrast, not with sharpness. Watch the sharp share of readings by stop radius in the spike.
- R6. Tracking-area mapping wrong: the seed lands off the eye. Check 20 frames visually (**agent** check) before using
  it.
- R7. The rescue model is calibrated on box readings. Grown readings have a smaller se, so x_E is shrunk less. A refit
  needs labels that do not exist yet (spot 10 below).
- R8. Precision limit: at C/sigma_n about 2, the reading abstains (prototype: Gi at ISO 12800 gives no reading). Coverage
  at ISO 25600 will be partial. That is correct behaviour, not a defect.

## 9. Prototype results (synthetic; derived and checked numerically; not real data)

`notes/eagle/proto/2026-10-11-zone-expansion.py`, R5 Mark II noise model, 8 seeds per cell. The scene:

- a subject (900 DN) on a 500 DN wall;
- a smooth AF box (no edge);
- the subject contour 100 half px above the box centre;
- a twig behind the subject, just above the contour;
- a dark band on the subject, with its top edge 120 half px below the box centre;
- reach 138 half px = 1.01 box sides (RF50 f/1.4 at 1.65 m).

Truth: focus = subject 0.8 px, twig 3.0; backfocus = subject 2.5, twig 0.8; nosubjedge = no subject edge, twig 0.8.

- Self-checks:
  - the width table reads 0.83 / 1.22 / 2.55 / 4.15 for true 0.8 / 1.2 / 2.5 / 4.0;
  - the coarse-scale qualification is blur-invariant (peak 0.93 at s 2.5, 0.78 at s 5, relative to s 0.8), while the
    fine scale would favour sharp edges (0.59).
- Near noise-free (ISO 100): Gc reads 0.86 (focus) and 2.51 (backfocus); Gi reads 0.60 and 2.51. Both abstain on
  nosubjedge.
- ISO 6400:

  | rule | focus (0.8) | backfocus (2.5) | nosubjedge (none) |
  |---|---|---|---|
  | A nearest window, any | 1.42, reads twig+contour | 1.31 (false sharp) | 1.07 (twig) |
  | B nearest window, subject | 1.19 | 2.02 | none |
  | S sharpest in reach | 0.40, pinned 6/8 | 0.40, pinned 5/8 (false sharp) | 0.43 (twig) |
  | Gc grown, subject + contour | 0.99 (3/8 read) | 2.73 (3/8) | none |
  | Gi grown, interior | 1.20 (1/8) | none | none |

- ISO 12800:
  - A reads 1.47 on backfocus (false sharp) and 1.22 on nosubjedge.
  - S is pinned near 0.40 everywhere.
  - B had 1 of 8 backfocus readings at 0.44 (se 0.10, from a window hop: a false sharp).
  - Gc read 1 of 8 in focus (1.32) and abstained otherwise.
  - Gi abstained (C/sigma_n about 2 on a 128 px edge, below the precision limit).
- Reading:
  - Only the subject-gated rules separate focus from backfocus and abstain when no subject edge is in reach.
  - The sharpest-pick rule S (the Anchor Zone and Subject Tiles logic) gives false sharp on every scene.
  - The window-hopping rule B gave one false sharp at ISO 12800. The grown zone did not, in these 48 trials.
  - Coverage is the price: 3 of 8 at ISO 6400. The low coverage of Gi comes from this scene: one 128 px edge in reach
    at C/sigma_n about 2.
  - Rule ranking for the spike: G > B >> A, S.

## 10. Evaluation protocol (for sparrow)

Rules for the spike:

- Freeze the constants of section 5. Tune nothing on outcomes.
- The spike reads the CR3s read-only, and works on scratch copies and scratch state.
- CIs come from a burst bootstrap, 2000 draws, resampling bursts.

Tasks:

- T0. Calibrate Q_STOP on synthetic straight steps (C/sigma_n 2-8, length 64-256 half px): Q at which median se = 0.30.
  Report the curve.
- T1. Map AFTrackingArea to image px. Overlay the area on 20 Eye-AF frames of the 2026-10-10 card (contact sheet,
  **agent** check: on the eye, yes or no).
- T2. Implement Zone Reach as an analysis script: grown window decode plus `rawedge.read_numpy` on the zone mask. It
  needs a mask argument or a zone-masked core. Output per frame: the section 6 columns, and p from the rescue model.
  Also run the rules A (JPEG Grow: library box features on the grown box) and S (sharpest RAW window in reach) as
  negative controls.

Data and metrics:

- D1. Spot 9 (**human**, 24 frames, 23 bursts or fewer):
  - coverage (zr_state edge);
  - AUC of p_ZR vs the grade sharp, and vs sharp-or-mid;
  - the paired difference against the current rescue p (box x_E) on the same rows;
  - sharp-level precision (sharp or mid);
  - the same split by seed (tracking against box).
- D2. Round 7 noedge strata (**human**: rescue 35 + noedge_none 15; 43 graded soft) = specificity:
  - the count of soft-graded frames that Zone Reach puts at sharp, and at sharp or likely;
  - the same for A and S.
- D3. The 854 set (**human**):
  - phase 1: confirm the trigger fires on 0 rows (no change);
  - phase 2 variant: paired AUC (Fusion with x_E from Zone Reach where the box state is none or lowsnr) against the
    current merged9, overall and at ISO >= 6400.
- D4. Card coverage (no labels):
  - the 107 noedge of the 861 subset: coverage, level distribution, stop radius, conflict rate;
  - a contact sheet with the grown zone and the core overlay, judged by an agent (**agent** labels): the core lies on
    the same-depth subject / another depth on the subject (hair, ear, rim) / background.
- D5. New human labels (spot 10, proposed): about 60 noedge Eye-AF frames of the card plus about 20 noedge bird frames
  from the round-6 pool. Blind, with the same question as spot 9 ("Is the highlighted area in focus?"). Highlight the
  AF box only, not the grown zone, so the zone does not steer the grade. Spot 9 alone (24) is too small for any CI
  narrower than about ±0.25.

## 11. Kill criteria

- K1 specificity (D2): Zone Reach puts >= 3 of the 43 soft-graded round-7 frames at the sharp level, or > 15 % at sharp
  or likely. Kill, or tighten (interior only, no "depth unchecked").
- K2 benefit (D1, and D5 when graded):
  - coverage < 50 % of the spot-9 frames, or
  - sharp-level precision (sharp or mid) < 0.8, or
  - the paired AUC difference against the box rescue <= 0 (point estimate).
- K3 depth audit (D4, **agent**): more than 20 % of accepted readings with the core mainly on another depth or on
  background.
- K4 phase 2 (D3): paired AUC against merged9 < 0 (point estimate), or lower CI < -0.02. Phase 2 is dropped; phase 1
  stands on its own.
- K5 cost: more than +25 % total analysis time on the card. Then restrict the trigger to ISO >= 6400, or decode lazily
  in the viewer.

## 12. What is derived, checked, cited, guessed

- Derived and checked numerically:
  - the depth reach and its pitch-free closed form (277 against 275 px);
  - the blur-invariance of the coarse-scale qualification;
  - the rule comparison on synthetic scenes (prototype).
- Derived only:
  - the glasses-rim offset (0.46 px);
  - the component consistency guard (step 7, not prototyped).
- Cited from the record:
  - the spot 9 and round 7 numbers (human);
  - the card noedge shares and the R52_1504 findings (agent);
  - the RAW Edge Width constants (`field/rawedge.py`);
  - the AF tracking record layout (`notes/r5m2-maker-note-tags.md`).
- Guesses or assumptions to sweep:
  - SLOPE 1/3, SIGMA_TOL 0.5, R_CAP 1.5, erosion u;
  - face geometry (hair 40-80 mm behind the eye);
  - the cost estimate;
  - the meaning and coordinate frame of AFTrackingArea.
