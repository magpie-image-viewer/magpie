# Burst Smear: smear length and direction of the target from registration with its burst neighbours

eagle, 2026-10-25. Main at `b195d32`.
- Prototype: `notes/eagle/proto/2026-10-25-burst-smear.py`.
- Real-data runs: `<magpie-data>/eagle-smear/` (a_run, b_eval, c_time; outputs bs.json, b_eval.out).
- Owner decision 2026-10-25: the smear detector may read neighbouring frames (motion only); the sharpness level stays one-shot.

**Labels.**
- Owner card-3 tags, chat directions and card-2 grades: human.
- Whole-frame registration L_exp of the static card-3 scenes: agent-derived (physics, not a human label).
- Contact-sheet verdicts: agent.

## 1. Recommendation

- Ship **Burst Smear** *(proposed)*: register frame k's own target window (AF box or user box / mask, grown to 256-768 px) into
  frames k-1 and k+1. Target image speed v = shift / dt (EXIF sub-second times); smear L = |v| t along v.
- Rule: L >= L_min -> never Sharp; L >= L_soft -> Soft. L in px normalised to the R5 Mark II width (8192 px).
- When the registration refuses, fall back to the Blur Meter at >= 40 px, never counting a value capped at exp_s x V_MAX alone.
- On card 3 it reproduces the whole-frame camera motion and agrees with the owner on all 8 tagged smears it could test, with
  directions 8/8. Card 2 cannot be checked properly until its card is mounted again (section 5).

## 2. Method (derived)

1. **Timing.** dt_kj = t_j - t_k from SubSecDateTimeOriginal. A neighbour more than 0.5 s away is not used (bursts of one, gaps).
2. **Camera motion (diagnosis and prior).** Whole-frame phase correlation of the 1/8-scale grey (the existing `track.bg_shift`
   does this) gives the background's image shift, i.e. the camera's motion.
3. **Target motion.** Frame k's target window (box x 1.5, side 256-768 full-res px, 1/2 scale) is phase-correlated with the same
   window in frame j moved by the camera shift. The residual peak is the target's own motion relative to the background. The total
   target shift (camera + residual) is what smears the target.
   - A pan that tracks the subject moves the background but not the target: target L about 0 (synthetic: pan of 40 px per frame,
     target L 0.00, camera L 3.3).
4. **Smear.** v = mean of the backward and forward velocities. L = |v| t, direction = angle of v.
   - The extrapolation factor t / dt is small (1/120 s over 0.1 s = 0.08), so registration error barely matters (1 px -> 0.08 px).
   - Acceleration is the real error: a whip that reverses between frames.
5. **AF boxes that jump** do not matter: only frame k's own box is used, and the neighbours are searched around it.

## 3. Guards (refuse rather than guess)

| guard | test | on refusal |
|---|---|---|
| no neighbour | burst of one, first / last frame, dt > 0.5 s | one neighbour if one is left; none -> fallback |
| flat target | structure sd (plane removed) < 2 noise sd | fallback |
| no matching content | NCC at the peak < 0.60 (the box jumped to another subject, the subject turned or left) | that neighbour dropped |
| ambiguous peak | main / second phase-correlation peak < 1.5 (periodic content: railings, comb teeth, fabric). The camera prior wins a tie only if it matches as well (NCC within 0.03) | that neighbour dropped |
| search border / left the frame | peak beyond 0.35 of the window, < 50 % overlap | that neighbour dropped |
| aperture | small / large curvature of the NCC peak < 0.15 (1-D content: motion along the lines is unobservable) | L kept as a lower bound, state says so |
| accelerating | the two neighbour velocities differ by > 50 % of their mean (and > 2 px of smear) | the rule reads the smaller neighbour length L_lo |

Fallback when both neighbours refuse: Blur Meter >= 40 px (owner card 2: 13/25 hits, 1 owner-sharp flag), and never a value equal
to its exposure cap alone. Card 3 showed that >= 30 fires on every capped 1/1000 frame.

## 4. Synthetic check (prototype `_test`)

Textured 1800 x 1200 frames, JPEG q95, dt 0.1 s, t 1/120 s.

| case | truth L px | estimate | state |
|---|---|---|---|
| camera 30 px/frame, target moves the other way | 2.50 | 2.50 | ok |
| pan (background moves 40 px/frame, target fixed) | 0.00 | 0.00 (camera 3.3) | ok |
| subject moves 24 px/frame, camera still | 2.02 | 2.01, dir 29.8 (truth 29.7) | ok |
| periodic bars move 8 px across | 0.67 | - | ambiguous peak (refused) |
| periodic bars move 20 px along | 1.67 | 0.00 | aperture (lower bound) |
| periodic bars vs camera, opposite | 2.50 | - | ambiguous peak (refused) |

## 5. Real data

**Card 3** (313 frames: static comb and railings, whips and pans; camera AF box or the card-3 virtual box).
- States: aperture 166 (line content), ok / one neighbour / accelerating 52, ambiguous 27, flat 33, no match 19, no neighbour 15,
  border 1.
- Against the whole-frame L_exp on the 52 unflagged frames: Spearman +0.78; direction within 20 deg on 94 % (both >= 5 px).
- **Owner picks (22 graded):** burst L reproduces L_exp on every pick, and the aperture flag does not stop that (the camera prior
  carries the along-line component on static scenes).

  | threshold | hits on owner-smeared (8 with a reading) | false on owner-unsmeared (14) |
  |---|---|---|
  | L >= 3 or 5 px | 8 | 3 (2654 6.4, 2603 7.2, 2834 134) |
  | L >= 10 or 20 px | 8 | 1 (2834) |

  - Direction (along / across the lines) agrees with the owner on 8/8.
  - 2834 is a 1/8 s vertical pan along vertical bars (134 px). The owner graded it sharp: smear along lines that leaves them
    sharp. Yet the owner graded the along-teeth 1/45 s smears 2552 (225 px) and 2570 (260 px) Soft and 2564 (116 px) Slight. The
    comb has tips and a spine that smear; the railing box had only bars. A content-aware term is a later refinement; the rule as
    proposed flags 2834.
  - Owner direction given in chat but no grade row: 2827 (along) reads 220 px along, correct; 2782 (along, 1/60 horizontal bar) is
    refused (no matching content), so it falls to the one-frame fallback. With those, the owner's 10 directional tags give 9 read
    and right, 1 refused.
  - Ungraded picks: 2532 (defocused diagonal teeth, where the Blur Meter read a 288 px false length) reads 2.0 px, so there is no
    false length here; 2687 reads 18.6 px; 2690 reads 9.0 px.

**Card 2.** The card is not mounted. Only the 55 graded picks exist as testset copies, so neighbours are other picks: 1-4 frames
apart and often more than 0.5 s.
- 38 picks are bursts of one in the copies, including all 7 eyes the box rule false-capped (0970, 0567, 0556, 2024, 0090, 0292,
  0231). Their false-cap behaviour cannot be tested here; the Blur Meter fallback had 0 flags on them (blur_px 5-25).
- Readable: 0625 owner-sharp L 8.3; 0626 / 0627 owner-slight motion 10.1 / 12.5; 0200 owner-soft 16.8; 0203 / 0205 owner-slight
  11.1 / 11.2. These are one-neighbour readings with dt of 2-3 frames, so they under-read if the motion was not linear.
  0193-0199, 0630 and 0634 were refused (ambiguous: the face turned between non-adjacent frames).
- **Missing for a real card-2 check:** the full bursts of `<card EOS_DIGITAL1>/DCIM/101EOSR5` and `102EOSR5` (true k±1
  neighbours of all 25 tagged frames and of the 7 eyes). Remount the card, or copy the burst neighbours of the 55 picks into a
  testset.

## 6. Level rule (thresholds to fit later on held-out owner grades; the evidence below is a check only)

- **Rule:** Lr = L (or L_lo when accelerating) x 8192 / image width px. Lr >= L_min -> level at most Probably sharp (never Sharp).
  Lr >= L_soft -> level at most Soft. Refused frames use the one-frame fallback (Blur Meter >= 40 -> never Sharp).
- **Body scaling.** Thresholds are in R5 Mark II px of the frame width, i.e. the same fraction of the frame on any body. Reason:
  the owner judges smear at viewing scale. Across-line smears of 33-43 px were graded Slight, about 20 times the system limit
  of 1-2 px, so a PSF-scaled threshold (L / D_lim) would call them Very soft (the card-2 check of 2026-10-24: 17 of 18 at Very soft
  under equal variance).
  - This is an assumption to test with a second body (R1, 6000 px wide: 33 R5 II px = 24 R1 px).
- **Current evidence (check only):**
  - Owner-sharp frames reach L 8.3 (card 2) and 7.2 (card 3).
  - Owner-slight smears start at 10.1-12.5 (card 2, one-neighbour readings) and 33 (card 3).
  - Owner-soft: 16.8 (card 2, one reading) and 225-260 (card 3, along-line); owner-slight goes up to 116 (card 3).
  - So L_min is somewhere around 8-12 px. L_soft is not identified: 16.8 Soft vs 116 Slight conflict, the second being along-line
    content. **Needs graded held-out frames with true neighbours**; until then do not ship L_soft.
- **Pre-registered kill rule for the detector:** on the next owner-tagged set, more than 2 false caps on owner-sharp frames, or
  hit rate below the Blur Meter's on the same frames.

## 7. Cost and C++ port

- **Python prototype:** 0.63 s per frame median (q90 0.94). Split for one frame and its two neighbours: decoding at 1/8 scale
  227 ms and at 1/2 scale 615 ms (PIL, whole JPEG), whole-frame phase correlation 89 ms (1024 x 683), target registration 35 ms.
- **Runtime plan.** Decode once per frame per burst, not three times:
  - the 1/8 grey through `tjdec.decode_gray(scale=8)` (DCT-domain, about free);
  - the target region at 1/2 through region decode.
  - Estimate (inferred): 30-40 ms per frame in C++, under 5 min of CPU for a 7000-frame shoot, parallel by burst.
- **Building blocks that already exist** (the port needs no new algorithm):
  - `field/track.py` `bg_shift`: numpy whole-frame phase correlation, the camera prior.
  - `field/regdetail.py` `register_frame` / `rgdlib.match_part`: Burst Registration's NCC template match with score, NCC and
    search-edge tests. When Burst Registration ran and k-1, k, k+1 are all ok, its registered crop positions give the target
    velocity directly: (pos_{k+1} - pos_{k-1}) / (t_{k+1} - t_{k-1}).
  - sharplib `klt_core.cpp` (phase-correlation peak seeds, the helper Block Vectors uses) and `ptrack` xcorr ops.
- Missing pieces: the NCC-curvature aperture test and the forward / backward consistency, both a few lines.

## 8. One-frame Smear Length (parked by the owner's redirect)

`notes/eagle/proto/2026-10-25-smear-length.py`, written before the redirect.
- Method: steepest-edge 10-90 widths per edge-normal orientation, fit to W^2 = w0^2 + L^2 cos^2(phi - theta).
- Synthetic (384 px box, sd 1 px PSF):

  | L true px | 6 | 12 | 24 | 48 | 96 |
  |---|---|---|---|---|---|
  | L estimate px | 5.1-5.5 | 10.9-11.4 | 17.8-20.4 | undecidable | undecidable |

  - Direction within 5 deg.
  - Static, defocused and smeared parallel lines are undecidable by design (one orientation), so there are no false lengths there.
- Not run on real frames. It stays a candidate for the fallback (bursts of one) in place of the Blur Meter, whose false lengths on
  defocused lines reach 288 px.
