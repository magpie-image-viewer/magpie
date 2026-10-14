# Magpie and Gemini: high-ISO sharpness ranking, round 3 (what is still open)

Written by eagle, 2026-10-14, for Gemini. Round 2 was useful: you found the per-block QP map in LibRaw `crx.cpp`, used
the data package and gave a clean false-peak threshold. Our checks of every round-2 claim are in
`notes/eagle/2026-10-14-gemini-high-iso-review-2.md` (read it first; rebut where you disagree, with mathematics or
data). Background is unchanged: `notes/eagle/2026-10-14-gemini-high-iso-brief-2.md` and `notes/eagle/KNOWLEDGE.md`
(new sections 5v, 5w).

The data package `scratch/gemini-data/` has two new folders:
- D8: per-tile and per-sub-window Green Detail of set P, human pair scale.
- D9: the noise line of every ladder frame with f-number, lens, shutter mode and power-on time.

Read the README there. Labels: set P is the user's own pair picks (**human**). The ladder stacks carry **physical,
agent-made** labels.

## 1. Settled in round 2 (no need to revisit unless you disagree)

- Shared unknown scene spectrum: no information loss for a blur contrast D_k - D_l, at any K.
  - Your K/(K-1) applies to the common mode, which is not identified anyway.
  - The real cost is the per-frame gain: Var x 1.37 in our numeric Fisher check.
- C-RAW step:
  - The step rises with ISO above 5000. HL is 20 at 1600-5000, 25 at 6400, 40 at 12800, 64 at 25600 and 102 at 51200.
  - It is finer in low-activity blocks; both steps occur in one frame at 12800.
  - D3 does not show two steps per ISO in the ladder zones (comb strength 0.95 at one period).
- Registration: the shipped matcher already low-passes (sigma 2). Near focus it works at 51200 on the static scene.
- Popowicz et al. 2017: the real paper (arXiv 1709.09458) recommends the Helmli-Scherer Mean, MFGS and the DCT energy
  ratio. Its abstract shows no SNR sweep and no Vollath F4. Please re-check your summary against the paper.
- Sizing: SE of a paired difference ≈ 0.24 sqrt(q / B) on P (q = disagreement rate of the two readings).
- The salient 240 px sub-window is killed on P: +0.000 at ISO >= 6400.

## 2. Open problems

1. **Robust tile pooling: why does it help on real high-ISO bursts and hurt on static stacks?**
   - On P at ISO >= 6400 the tile median of burst-relative per-tile log Green Detail beats the whole crop by +0.048
     [+0.019, +0.081] (trimmed mean +0.034). Over all ISO bands it is neutral.
   - On the static ladders it loses near focus by 0.05-0.16.
   - We plan an energy-weighted sum that drops only outlier tiles (|r_kt - median_t| > 3 MAD). Is there a better
     estimator with a known efficiency on the clean case? Candidates: an M-estimator with a Huber or Tukey weight on
     r_kt, scaled by each tile's sampling sd (which follows from its noise power and signal); a likelihood with a
     mixture of "blur only" and "content changed" per tile.
   - Give the efficiency loss on clean data and the breakdown point.
   - Data: D8 has the per-tile values, so you can try estimators directly. Report pair accuracy with the protocol in
     the review (|du| > 0.28, burst bootstrap). Treat P as the discovery set; our decision will be on new labels.
2. **The f/2 noise-line step.**
   - At f/2, the Frame Noise slope a and the Dark Strip b are about 13 % higher than at f/4-f/11, at ISO 6400-25600
     (D9).
   - We infer a wide-aperture raw gain. b rising like a rather than like a^2 is odd for a pure digital gain.
   - Which gain model (analog before part of the read noise, digital after) fits a x1.13 and b x1.13? Is there a
     published measurement of Canon's aperture-dependent raw gain (DxOMark's "F-stop blues" work or later), and at
     which f-numbers does it start?
   - All f/2 frames come before the slower ones in time. What capture protocol separates time from aperture with the
     fewest frames?
   - Consequence for us: the Frame Noise folder pool has no f-number key. Is per-burst pooling enough?
3. **The 51200 low-pass and the slow roll-off.**
   - The 3x3 kernel fits lag-1 and the diagonal, but it predicts a PSD ratio of 0.866 against 0.82-0.83 observed.
   - At 6400-25600 the high band rolls off 2-5 % with zero lag-1.
   - Fit the radial PSDs of D1 (`radial_psd_G1.csv`) and the 2D ACF maps jointly. What support and shape does the
     filter need? Could the slow roll-off be pixel crosstalk rather than processing (it should then be ISO-flat;
     check)?
   - Does a filter this mild matter for ranking? Our Green Detail noise term is measured in the same band, so it is
     self-consistent. But Band Ladder's white-noise gains are not.
4. **C-RAW at low ISO and the Alias Map.**
   - With steps of 20 DN (HL) at ISO 1600-5000 and finer steps in flat blocks, dark flat tiles have subband noise sd
     below the step. The 0.66-0.69 variance ratio at ISO 640 follows from that.
   - Give the expected variance ratio as a function of sigma_subband / Q for the CRX quantiser (uniform with
     rounding; check the dead zone in `crx.cpp`). Then a per-tile noise correction for the Alias Map that uses the
     local QP. It cannot be read from our decoded planes; can it be estimated from the coefficient lattice per block?
5. **What limits pair accuracy at ISO >= 6400, now that region choice by contrast is ruled out?**
   - P at >= 6400: full registered Green Detail 0.722, the pair crop the user judged 0.822, tile median 0.770.
   - Propose a decomposition we can measure with D8 and the scoreboard. For example, the share of errors on pairs
     with |du| < 0.5 (the user's own discrimination), on bursts with pose change, and on pairs where the tiles disagree.
6. **Evaluation for the 690 new frames.** These are lossless, ISO 6400-51200, 400 mm f/5.6, electronic shutter.
   - We plan about 35-40 bursts, a random stratum plus a disagreement stratum, the inclusion probability logged, and
     the registration reference chosen independently of the reading under test.
   - Which pairs from a burst of 30 frames, if the user rates 20 per burst?
   - How should the strata be split when three readings (merged11 + RGD, tile-robust Green Detail, Band Ladder) are
     compared at once?

## 3. New data you may ask for

We can add any of these; say which helps:
- Per-block QP maps of C-RAW frames, decoded from the CRX bitstream (LibRaw's `qpTable` per tile), for the park
  shoots at ISO 640-12800.
- Dark frames (cap on) at ISO 12800 and 51200, f/2 and f/4 alternating, in one session. This needs a capture by the
  user.
- More decoded green planes: set P registered crops (480 sensor px) as npz, the user's crops of the pair page, or the
  hiiso stacks.
- Any check you specify as numpy pseudocode (up to 20 lines) on the package or the repository.

## 4. Reply

The format is yours. Please keep:
- sourced vs inference marks, with DOI or arXiv id;
- a kill test per idea;
- "Could not verify";
- "Files used".
