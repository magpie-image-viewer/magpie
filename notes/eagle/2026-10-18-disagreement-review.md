# Disagreement review, 2026-10-18 (eagle)

Input: `<magpie-data>/_scratch/disagree-2026-10-18/` (`analysis-scripts/pairval/disagreements.py`, scores
`ps2|t21|merged11z|g15|rgd7`). 244 cases: some algorithm (Fusion on the crop, Band Ladder, Green Detail) is confident (top quartile of
|gap| per set) and the owner picked the other frame, or all three are against him.

Labels: the pick in every case is the **owner's own pair pick (human)**. Every verdict in this note is an **agent verdict** (eagle,
by eye, on the 960x480 render the owner saw, with 2x zooms where noted). These verdicts are not ground truth. Use them to choose
what to re-ask, never to fit on.

Output: `disagreements-eagle.csv` in the same folder. It is a copy with `verdict`, `pattern`, `why`, `case_png`, plus two computed
columns:

- `m12_agrees`: 1 when merged12 stage A (spec `notes/eagle/2026-10-18-merged12-spec.md`, weights `merged12_coef.json`) orders
  the pair as the owner did.
- `lum_push_owner`: the shipped RAW Detail contribution (lum_r2post + lum_z2_log10) to the Fusion logit difference. A positive
  value pushes toward the owner's pick.

The script is `<scratchpad>/m12.py` (it only reads scores.json). merged12 was fitted on these pairs, so its numbers here are
**in-sample**.

Reviewed: 201 of 244 cases. That is all 116 all-against cases, all of H (75), C (11), P (1) and V (1), and 31 of the 74 R cases
that are not all-against (the R sample). The 43 unreviewed R cases have the why text `not reviewed (R sample)`.

## 1. Tallies (agent verdicts)

| Group | slip | close | blindspot | content | n |
|---|---|---|---|---|---|
| all reviewed | 9 | 119 | 49 | 24 | 201 |
| all-against | 9 | 89 | 11 | 7 | 116 |
| all-against, no algorithm confident | 6 | 65 | 6 | 5 | 82 |
| other (one algorithm confident) | 0 | 30 | 38 | 17 | 85 |
| set H | 4 | 36 | 35 | 0 | 75 |
| set C | 0 | 8 | 3 | 0 | 11 |
| set P | 0 | 0 | 1 | 0 | 1 |
| set R (reviewed) | 5 | 74 | 10 | 24 | 113 |
| set V | 0 | 1 | 0 | 0 | 1 |
| ISO < 1600 | 0 | 14 | 1 | 6 | 21 |
| ISO 1600-5000 | 0 | 29 | 9 | 8 | 46 |
| ISO >= 6400 | 9 | 76 | 39 | 10 | 134 |
| Fusion confident and against | 2 | 23 | 27 | 4 | 56 |
| Band Ladder confident and against | 0 | 14 | 9 | 13 | 36 |
| Green Detail confident and against | 2 | 23 | 12 | 7 | 44 |
| merged12 agrees with the owner | 0 | 22 | 26 | 7 | 55 |

Per algorithm and set:

- **Fusion**: every one of its H cases is a blind spot or close (H 25 blindspot / 18 close / 2 slip; R 2 / 5 / 4 content).
- **Band Ladder**: R only (9 blindspot / 13 close / 13 content). It has no confident miss on H or C.
- **Green Detail**: H 11 blindspot / 4 close / 2 slip; C 1 / 3; R 16 close / 7 content (no R blind spot).

How to read this:

1. **Most disagreements are near-ties.** 119 of 201 (59 %) are too close to call by eye at this crop. Among the all-against cases,
   82 of 116 have no algorithm in its confident band: a near-tie that every reading leans the other way on is a coin flip, not a
   blind spot. This matches the owner's R repeat agreement of 77.8 %. R gives 74 close out of 113.
2. **The confident misses are where the blind spots are.** 38 of the 85 single-algorithm cases are blind spots. Most of them are
   Fusion on H.
3. **Real slips are rare.** There are 9, all at ISO >= 6400. Three of them may be a preference rather than a slip (section 3).
4. **The content cases are all R** (24): the bird turned, left or entered the crop, or the crop shows no subject. Band Ladder is
   confident on 13 of them.
5. **merged12 already orders 55 of the 201 reviewed cases the owner's way** (69 of 244). That includes 17 of the 19 Fusion RAW
   Detail cases (pattern A). This number is in-sample.

## 2. Blind-spot patterns

Each pattern lists its counts, example cases (`case_png` numbers), the reading it fools, the fix, the test and the kill criterion.
The tests use `analysis-scripts/pairval/validate.py`: leave one scene out, scene bootstrap, paired against merged12 on the same
pairs, per set and ISO band.

### A. RAW Detail drags Fusion at high ISO (19 blindspot, H; many of the 29 close-noise cases too)

- **Examples:** 0151, 0212, 0219 (letters and stems clearly sharper in the owner's frame), 0150, 0182, 0186 (towel), 0180, 0183,
  0244 (print).
- **What fools it:** Fusion is the only confident reading in every case. Band Ladder and Green Detail side with the owner.
  - The lum terms push against the owner in all 19 cases.
  - Removing them alone flips Fusion in 9 of the 19.
  - merged12 (RAW Detail removed, burst-centred) agrees in 17 of the 19.
- **Fix:** merged12, already specced. Nothing new.
- **Test:** rerun `disagreements.py` with a `logit_merged12` column once merged12 lands. The expected result: Fusion's H
  confident-and-against count falls from 45 of 277.
- **Kill / alarm:** merged12 still confident-and-against on 5 or more of the 19 cases. If that happens, look at the les and Ln x les
  terms at ISO >= 25600.

### B. Moving clutter inside the crop: Band Ladder reads frame-varying background (7 blindspot plus 10 close content-change, R)

- **Examples:** 0001, 0003, 0012, 0132, 0140 (burst `100EOSR5/R52_9045+12`, trunk zone: straws and a pale feather move through the
  background and are sharp or specular in one frame), 0050, 0129.
- **What fools it:** Band Ladder in 6 of the 7 (Fusion too in 0132). merged12 agrees in **0 of 7**. bl carries the largest weight
  in stage A, so the refit inherits this blind spot.
- **Cause:** BL and GD are burst-relative. They treat any extra fine-band power in a frame as sharpness, including power from
  content that is not in the other frames.
- **Fix (proposed, untested): a Content Stability mask on the burst terms.**
  - After registration, take the low band of each tile (below 0.05 cycles per sensor px, where a few px of defocus barely moves the
    power).
  - Compare it with the burst-median tile, in noise units from Frame Noise.
  - A tile whose low-band residual is above k sigma is content that changed. Drop it from BL and GD for the frames where it changed,
    with one burst-level stable-tile mask, so the cost stays per frame.
- **Predicted:** wins on perches with moving grass or feathers (9045, the wagtail grass bursts). For flight frames nothing is
  stable, so there is no burst term, which is right for content cases. Possible loss: a large defocus step also changes the low
  band. Check k on the C stacks, where content is static by construction.
- **Test:** R agreement paired against merged12, plus the 9045 burst on its own.
- **Kill:** the R gain has a 95 % CI lower bound below 0, or H or C drops by more than 0.5 points.

### C. Another depth layer or an occluder in the crop (8 + 3 blindspot, 2 + 3 close; R and H)

- **Examples:**
  - Depth layer: 0032, 0083, 0103 (the crow's head is the subject; twigs and moss on sky beside it are at another depth, and the
    readings count the twigs); 0040, 0243 (web threads in front of the letters); 0173, 0211, 0233 (one leaf and stem in focus in a
    corner).
  - Occluder: 0018, 0166, 0178 (an out-of-focus leaf covers half the crop).
- **What fools it:** all three readings, by area. They integrate the crop and the owner judges the subject. merged12 agrees in 3
  of 8 and 0 of 3.
- **Fix:** the project rule already names it: the algorithm runs on the user's box or mask. The pair crops are 480 px squares, so
  the readings see whatever shares the square.
  - Short term: when a subject mask exists for the burst (AutoSubject), weight tiles by mask coverage for BL, GD and the box terms.
  - Without a mask: use the Sharpest Region tiles (`notes/2026-10-12-sharpest-region.md`), chosen on the registered pair, not per
    frame.
- **Test:** R pairs whose judged crop has a mask, masked against box, paired.
- **Kill:** less than +1 point on R, or any set loses with a CI below 0.

### D. Axial colour: Green Detail and Fusion favour the green-sharp side of focus (6 blindspot; H screen-letters scenes)

- **Examples:** 0118, 0120, 0122 (near focus: the owner's frame has crisp letters with a blue fringe; the other frame has a yellow
  fringe and a halo, and is softer to the eye), 0124, 0127, 0141.
- **What fools it:** Green Detail is confident in all six, and Fusion in four. merged12 agrees in 2 of 6.
- **Cause (inferred, not measured):** GD (G1 x G2) and BL see the green planes only. On one side of focus green is sharpest while
  red and blue are smeared. The owner sees all three channels.
- **Fix (proposed, untested): per-plane detail.**
  - Measure the R and B planes as well, with the same band and noise model.
  - Option 1: an R x B cross spectrum (different pixels, independent noise), after the half-pixel shift rule of section 0 of the
    knowledge base.
  - Option 2: R and B auto spectra minus the Frame Noise model.
  - Combine the planes with luminance weights, or add an RB Detail term.
- **Predicted:** wins on near-focus pairs with strong axial CA (screen, wires, backlit edges). Loses at very high ISO, where R
  and B carry a quarter of the samples each and are noisier, and on warm scenes where B is nearly empty.
- **Test:** H and C pair agreement, plus the six cases.
- **Kill:** H gain below +0.5 points, or any set loses with a CI below 0.
- **First step, before any build:** settle the three slips in section 3 (0002, 0024, 0058). They are the same scene, and the owner
  picked the other side of focus there.

### E. Periodic structure survives defocus: Green Detail (4 blindspot, H screen scene)

- **Examples:** 0126, 0128, 0135, 0193. The defocused frame still shows the display pixel grid as a narrow-band line in the glow,
  and GD is confident for it.
- **Status:** merged12 agrees in 4 of 4 (BL outweighs GD). No new term.
- **Option:** reject narrow spectral lines (a peak more than X times the local median of the annulus) from GD's band.
- **Kill:** no change in H agreement.

### F. Noise-blind near-ties at ISO >= 25600 (2 blindspot, 29 close-noise)

- **Examples:** 0105 (P, fur and digits sharper in the owner's frame, no reading confident), 0107. The close-noise cases (0051,
  0069, 0075, 0113, 0115, 0202, 0205, 0207, 0239) are far-defocused frames under heavy noise where I see nothing to call.
- **What fools it:** nothing; the readings are blind here, not fooled. Fusion is confident on many of these for the pattern A
  reason.
- **Fit change (proposed): a lapse-rate pair likelihood.**
  - P(owner picks a) = eps / 2 + (1 - eps) sigmoid(d), with eps per set taken from test-retest. The flip rate is about 2 x eps / 2
    for small eps, so eps is about 0.02 for H and C and about 0.2 for R.
  - Confident pairs the owner flips then stop dragging the weights.
- **Test:** leave one scene out, eps fixed against eps fitted.
- **Kill:** the paired gain has a CI that includes 0 on every set.

### Not blind spots, but data fixes

- **Content (24, all R):** 0008, 0016, 0037, 0039, 0062, 0066, 0097, 0130, 0131, 0136, 0137, 0144, 0145, 0149, 0152, 0153, 0161,
  0164, 0165, 0181, 0188, 0192, 0196, 0200. These need the skip feature.
- **One crop with no subject in any frame:** burst `101EOSR5/R52_0337+12` "head" crop at 3892,1772 (0130, 0131, 0153, 0200).
  Every crop is out-of-focus foliage, so the head box is misplaced for this burst, by registration or by the box. Mark that
  part unratable.
- **Same problem, smaller:** `park30sep/R52_0854+2` af (0137) and `park30sep/R52_1697+10` af (0196).
- **Focus plane across the crop (4 close, the towel scene):** 0021, 0026, 0044, 0237. Each frame is sharp on a different band of
  the crop. These pairs are inherently ambiguous at a 480 px crop.

## 3. Slips: for the owner to re-judge (agent call, his pick looks wrong to me)

| case | set | burst | frame a | frame b | owner picked | ISO | why |
|---|---|---|---|---|---|---|---|
| 0013 | H | 2026-October-14-highiso/R52_6478+30 | R52_6495 | R52_6496 | R52_6496 | 51200 | a: seed and stem edges crisp; b visibly softer (2x) |
| 0080 | R | 101EOSR5/R52_1652+12 (af) | R52_1653 | R52_1658 | R52_1658 | 8000 | lichen tufts crisper in a (2x) |
| 0102 | R | same | R52_1653 | R52_1657 | R52_1657 | 8000 | same, a crisper |
| 0110 | R | same | R52_1657 | R52_1661 | R52_1661 | 8000 | same, a crisper |
| 0112 | R | same | R52_1658 | R52_1659 | R52_1659 | 8000 | a crisper (2x); he gave the same answer twice |
| 0114 | R | same | R52_1652 | R52_1662 | R52_1662 | 8000 | a crisper |
| 0002 | H | 2026-October-14-highiso/R52_6628+30 | R52_6647 | R52_6632 | R52_6647 | 6400 | b resolves the display pixel columns, a is a wide glow (2x) |
| 0024 | H | 2026-October-14-highiso/R52_6658+30 | R52_6679 | R52_6661 | R52_6679 | 12800 | same split as 0002 |
| 0058 | H | 2026-October-14-highiso/R52_6628+30 | R52_6628 | R52_6649 | R52_6649 | 6400 | same split; he picks the soft purple glow over the resolved yellow-rimmed letters |

- **The mossy bark burst `101EOSR5/R52_1652+12`:** in all five pairs he picked the later frame, and in all five every reading leans
  the other way (none is confident) and so does my eye. Re-ask the whole burst. If he holds, ask what he looks at there: the crop
  may not be what he judged.
- **0002, 0024, 0058:** both frames are defocused, on opposite sides of focus. If he holds these on re-judge, they are not slips but
  a preference for the blue-fringed side. That preference would support pattern D and would need a CA-aware reading.

## 4. Derived, checked, guessed

- **Checked numerically** (scores.json, read only): the merged12 agreement counts, the lum push in pattern A (19 of 19 against the
  owner, 9 flips without lum), the per-group tallies.
- **Agent judgement by eye:** every verdict. The 2x zooms were 0002, 0013, 0032, 0040, 0080, 0083, 0090, 0091, 0112.
- **Inferred, not measured:** the pattern D mechanism (green-only readings under axial CA); the low-band stability of pattern B
  under defocus.
- **Guessed:** k, X and eps beyond the test-retest estimate.
