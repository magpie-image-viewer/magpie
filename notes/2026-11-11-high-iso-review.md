# High-ISO review: where the shown score loses the owner's order (magpie, 2026-11-11)

The owner asked for a review of the sharpness measurements and of the high-ISO wall ("we hit a bit of a wall regarding high ISO
sharpness detection that we just could not breach with single frame techniques"). This note records the pilot that followed, the weak
spots it found and the fixes proposed. Owner, same day, on the proposals: "Do what you think is necessary, it's your code for the most
part. Frame grading - I'll agree with Bust Octaves mostly and they'll genuinely be more correct than me at extreme levels, so use them
as reference."

## Protocol

- Rank test only (in-burst order). No level test and no top-5 table in this pilot. Not reviewed by eagle when written.
- Labels: the owner's 1478 decided pair picks of sets H, C and P (human).
- Every Pair Rating crop was recomputed from the RAWs at main 519f6da (`merged38`) through `field.pairscore.score_burst`, the function
  `analysis-scripts/pairval/validate.py` uses. The shown score reproduces the gate (1141.5/1478), and `levelv3.level_of` on the
  dumped inputs equals the stored S on 792 of 792 frames.
- No fit. A pair with a missing reading counts 0.5, as the shipped rule counts a pair with an unrated frame. Paired differences use a
  bootstrap over bursts, 2000 draws.
- Scripts: `analysis-scripts/hiiso_review/dump.py OUT_DIR` (the recompute; keeps per frame the level inputs, level v3's terms and the
  40-bin G1 x G2 cross spectrum) and `pilot.py OUT_DIR` (the tables). Outputs: `<data>/hiiso-review-2026-11-11/` (`dump.json`,
  `pilot.txt`, `REPORT.md`).

## Result: the order is lost after the posterior, not in the readings

| Order | All pairs | H | C | P | Changed pairs against S |
|---|---|---|---|---|---|
| S, shipped | 1141.5/1478 (77.23 %) | 74.4 | 85.6 | 86.2 | 0 |
| u: the level's u on every frame, before the 100 ceiling and the unrated states | 1208.0 (81.73 %) | 79.2 | 89.9 | 86.2 | 204 (+164, -40) |
| u2: posterior with the cutoff's content term, no RAW Edge Width bound | 1217.0 (82.34 %) | 79.4 | 90.4 | 95.7 | 265 (+200, -65) |
| u1: posterior of Box Edges and the Spectral Cutoff, no content term | 1289.0 (87.21 %) | 85.6 | 91.3 | 97.9 | 342 (+284, -58) |
| Spectral Cutoff alone (`raw_cut`) | 1264.0 (85.52 %) | 86.1 | 83.6 | 86.2 | 395 (+287, -108) |
| Burst Octaves (`bl_rel`, burst advisory; reference only) | 1387.0 (93.84 %) | 93.7 | 94.7 | 91.5 | |

- u1 against S, paired: H +11.1 [+5.6, +17.4], C +5.7 [+2.9, +9.4], P +11.7 [+1.9, +22.8].
- H by ISO stop, S / u1 / `raw_cut`: 6400 74.4 / 83.7 / 85.2; 12800 81.8 / 85.2 / 85.9; 25600 78.9 / 84.3 / 84.3;
  51200 55.1 / 90.8 / 90.6. At ISO 51200, 168 of 196 pairs hold a frame with no S.
- u1's 87.2 % equals the m27-1 order of `merged29` (87.1 %). `docs/STATUS.md` books the drop to 77 % as the cost of "the rank is the
  shown score"; the pilot says the level's own first posterior still holds that order.

The three steps that lose it:

1. **Content term, u1 to u2: -4.9 points (H -6.2).** `CUT2` adds g (c_zc - 2.5), g = -1.91, to the cutoff's line. c_zc is the
   detection z of the band below 0.03 cycles per px, and that band falls with blur inside a burst (c_zc alone orders H 75.2 %). A
   more defocused frame therefore gets a larger low-content credit. For a frame near focus the term is physical (the cutoff sits
   where content sinks into the noise: dx / dc_zc = -log2(10) / gamma, -1.66 at a scene exponent of 2); once blur sets the cutoff
   the dependence should fade, and the additive line does not let it.
2. **RAW Edge Width bound, u2 to u: -0.6 points.** Mixed: -9.5 on P (47 pairs), about +2 on near-focus H pairs. The bound is a hard
   minimum against a reading whose scatter in u is about 1.4 log2 px (`EW` sg / b); alone the reading orders H at chance from ISO
   25600 up.
3. **Ceiling and unrated states, u to S: -4.5 points.** On H this is the noise-limited state at ISO 51200; on C it is ties at 100
   (accepted by the owner: a burst fully in focus reads 100 on every frame).

Other weak spots seen on the way:

- Box Edges fades with noise on H: both frames of a pair carry it in 150 of 270 pairs at ISO 6400, 128 of 305 at 12800, 78 of 337 at
  25600 and 17 of 196 at 51200; where both carry it, it orders H about 72 % (C: 92 %). At low ISO near focus it is the best reading
  (90.7 % against 66.3 % for the cutoff, which sits at its Nyquist pin there).
- The level near focus at high ISO has no owner labels: in 14 of 21 H stacks no frame reaches Sharp (best S 29 to 70 on the pair
  crops). The owner's answer: use the Burst Octaves peak as the in-focus reference on static stacks.
- Docs: `docs/viewer/FOCUS-MODEL.md` opens with `merged12` as the current model; `notes/eagle/KNOWLEDGE.md` section 00 is titled
  `merged33`.

## Pre-registered candidates (statistics of the stored cross spectrum, written into pilot.py before the first run)

Kill rule: dropped when below S on H with the paired CI below 0, or when it loses more than 2 points on C or P.

| Candidate | All | H | C | P | Verdict |
|---|---|---|---|---|---|
| tail: highest bin whose pooled tail z reaches 3 | 78.8 | 78.3 | 78.8 | 88.3 | killed: C -6.8 [-12.4, -0.2] |
| ratio: log2(P_mid / P_coarse), bands [0.03, 0.08) over (< 0.03) cycles per px; exposure-free | 83.0 | 79.9 | 92.6 | 91.5 | passes: H +5.5 [+1.8, +9.0], C +7.0 [+2.1, +11.6], P +5.3 [+0.9, +10.3] |
| ratio2: [0.03, 0.25] over (< 0.03) | 81.6 | 77.8 | 93.8 | 87.2 | passes; the H CI touches 0 |
| lad: sum of ln max(z, 1) over five octave bands; an SNR ladder, not exposure-free | 87.6 | 87.5 | 87.6 | 91.5 | passes: H +13.0 [+8.7, +17.7] |

Near focus (both frames in the top third of their burst by `bl_rel`): ratio reads 87.0 % on H (276 pairs) and 86.0 % on C + P below
ISO 6400 (43 pairs); S 80.1 and 81.4.

## Proposed fixes, in order

1. **Cutoff forward model whose content correction fades as blur takes over** (the two-limit form: the expected cutoff is the lower
   of a content / noise limit and a blur limit). Design and fit with eagle on the u_geo rows `CUT2` was fitted on; gate on the pairs
   and on the eye, card, N and diagnostic checks the content term was added for. In work on 2026-11-11.
2. **Mid / coarse band ratio as a reading of the level.** Passed the rank rule above; its level behaviour across scenes (the content
   slope) is untested. eagle's `tex_r2` (KNOWLEDGE 5bh) had the smallest in-focus floor spread of any reading.
3. **RAW Edge Width as a credible bound** (reading plus its uncertainty) in place of the hard minimum. Low priority.
4. **Sharp end at high ISO.** Finish the edge width whose mask is chosen on R / B and measured on G1 x G2 (KNOWLEDGE 5bx, variant x:
   its pair test was never run), and retest the six plane pairs at ISO 6400 and above (tried only on the retired 854 set).
5. **Long shot.** Mine the 60 Hz camera AF ring fields against the focus-bracket step for a defocus residual.

Not proposed: a rank for noise-limited frames. The owner's rule stands (no score, no rank; Unsure for every can't-rate state).

## Outcome of fix 1 (added the same day)

Two redesigns of the cutoff's content term were run by eagle against kill rules set before each run
(`notes/eagle/2026-11-11-cutoff-two-limit.md`); both failed and nothing shipped.

- **Cause confirmed.** The coarse band falls with blur: -0.133 log10 per log2 px inside a stack at u >= 3 on the u_geo rows; its rank
  correlation with Burst Octaves inside the H bursts is +0.87 (reproduced on `dump.json`). One frame's cutoff and coarse band cannot
  tell a plain target from a target whose content the blur removed.
- **Two-limit form:** killed on rank (H -0.1 points, ISO 12800 -1.6 [-3.2, -0.3]) and on the level (eye 20/26).
- **Joint model** (true content as a nuisance, the coarse band's loss with blur from the disc MTF, not fitted): passes rank
  (all pairs +2.1 [+0.3, +4.1]), fit and the Burst Octaves rule; fails the level rule (eye 20/26, owner-sharp R52_1018 Very soft,
  Case 2 a tie). The coarse band does not predict the fine-band SNR of an eye box.
- **Correction to the table above.** Switching the content term off in the shown score gains 2.4 points (79.67 %), not the 4.9
  measured between the two posteriors: the RAW Edge Width bound, the ceiling and the unrated states sit between them and S. Of the
  ten points between the first posterior and S, about 3.6 are ISO 51200 frames with no score.
- **Left for the owner:** the gate G06 (content term only when the cutoff is at or above 0.06 cycles per px): 1171.5/1478 (79.26 %),
  +48 / -18, top-5 one flip the right way, at the cost of owner-sharp eye R52_1018 falling from 46.6 to 8.1. Card rule and ladders
  not run (the offload SSD was not mounted).
- **Level on the Burst Octaves reference** (owner-endorsed 2026-11-11, not a per-frame owner rating): peaks read Sharp on 21 of 23
  card stacks, 7 of 7 at ISO 6400 and above, and on 0 of 8 H stacks; far frames read Sharp 0 of 199. Six of the eight H peaks are in
  focus by geometry and read u 0.9 to 1.5 log2 px on every reading. Since the card stacks at the same ISO read Sharp, the H
  under-read follows the H scenes (content), not the noise; a larger noise term in the limit is not supported by this reference.
