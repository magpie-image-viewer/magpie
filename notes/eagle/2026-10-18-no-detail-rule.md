# Empty Target: a no-detail rule for AF boxes and zones on featureless content (eagle, 2026-10-18)

Question (magpie, for the owner): "We need some kind of a robust no-detail rule for when the AF Box or subject finder
fails outright. For example burst 129, we're picking up sharpness from the sky, which should not happen."

Label sources: the pair picks (sets H, C, P) are **human** (the owner's). What a crop shows (sky, a blank label, a
deep-defocus bird) is eagle's visual reading (**agent**). "Owner-softest" = a frame that lost every decided pair it was in
(wins 0, at least 2 judgements), from the owner's picks. Prototype: `notes/eagle/proto/2026-10-18-no-detail-rule.py`.
Code base: main `cbbcf03`, model `merged12n`.

## 1. Answer

- **Rule (proposed name: Empty Target).** In the target (AF box, user box, mask rectangle or subject zone), measure the
  shared G1 x G2 structure in three frequency bands against the frame's own Frame Noise line, and read its modulation
  (RMS structure / mean level) at its 3-sd lower bound. A frame is rated only when some band holds **at least 1.0 %**
  modulation beyond the noise; otherwise it is **unrated** with a reason, like a frame with no target.
- **Sky separates from real targets by modulation, not by significance.** Sky boxes (320, from 13 sky frames and 7
  AF-box frames, ISO 100-25600) reach at most 0.80 %. Real judged crops (869 frames of H, C, P) start at 0.88 %, 1 % =
  3.2 %, median 20 %; real AF boxes (288 frames) start at 1.23 %.
- **Withheld at C_MIN 1.0 %:** sky 320 of 320; burst 129 7 of 7 single-box frames (and the 3 multi-point frames are
  already unrated); real judged crops 1 of 869 (ISO 51200, deep defocus); AF boxes 0 of 288; the stress test (the
  centre 160 px of every judged crop) 4 of 869.
- **Outcome: unrated, not a low score.** I agree with the standing rule. An empty target holds no blur evidence, so any
  score is a prior. A low score would also be wrong: a sharp bird next to an empty AF box would read "very soft".
  The frame leaves the burst statistics (burst centring, Band Ladder and Green Detail references) and the page asks for
  a subject, as with `NO_TARGET_WHY`.

## 2. Burst 129

- Identification: `field/burst.group` on the card metadata (CR3 heads, `fastmeta` with BurstShotNumber and
  PowerOnTime). Card `100EOSR5`. My position numbers are the viewer's minus 9: R52_9641-9670 is my 109 (the viewer's 118)
  and R52_9708 is in my 111 (the viewer's 120). So the viewer's 129 is **R52_9823-9832**, 10 frames, 15:07:19.6-20.4.
  The cause of the constant offset of 9 was not looked for. The AF crops confirm it (below).
- Capture: R5 Mark II, RF70-200 F2.8 Z + RF 2x, 400 mm, f/6.3 (9829 f/5.6), 1/1000 s, ISO 160 / 125 / 100, Flexible
  Zone AF 2, focus distance 145 -> 69 m.
- Content (**agent**, JPEG crops): a crow in flight on blue sky and cloud. In every frame the AF box lies on empty sky,
  60-1000 px from the bird; 9829-9832 also show a wire, outside the box. 9823-9829 are single-box frames, 9830-9832
  multi-point (already unrated: "No target").
- Runtime (af_field on a scratch symlink folder, merged12n): 9823-9827 p 0.652 (u_hat 1.32), 9828 p 0.530, 9829 p 0.774;
  every frame level **likely** (capped: "no measurable edge tile in the box").
- Term contributions (mg_ex): logit 0.627 = intercept 0.417 + the Exposure Noise term +0.232 (Ln clipped at the low
  end) + the missing-reading stand-ins fa_tile75 +0.024 and x_E -0.045. **Not one measured reading.** C = 0 on 9823-9827.
  On 9828 / 9829 Band Ladder registered the pair (cloud texture) and gives -0.24 / +0.61 to C. So the "sharpness from
  the sky" is the stage-B prior of a low-ISO frame (low noise means a small u_hat) plus Band Ladder on cloud. lum_r2post
  reads +0.21..+0.63 on the sky (no weight since merged12).
- Why the existing guards miss it:
  - No-Edge Rule (`merged.no_edge`, `merged.py:388`; Library row `librows.py:431`): it fires (0 of 2 tiles) but has only
    capped at likely since merged12. It cannot become the no-detail rule: **346 of 575 judged H crops have no edge tile**
    (pairval cache `noise-sn-ref/new4`, R 48 of 236, P 8 of 46), and earlier 19 of 24 no-edge Eye-AF faces were sharp or
    mid (**human**, KNOWLEDGE 5d).
  - Pair Rating content gate (`pairs.content_reading`, `pairs.py:484`; NotRatable `pairs.py:1652`): it runs only when a
    Pair Rating burst is prepared, never on the scoring target. It is also the wrong shape for this job. It reads bins
    above GATE_F 0.06 cycles per sensor px, where a deep defocus has nothing left. Its rolled-plane null correlates with
    smooth structure. And it refused real bursts (b373 / b374, "no detail at any part", handoff note 2.1).
  - Frame Noise (`framenoise.py`): it gives the noise line only. Its `contam` is measured **outside** the AF window plus
    64 px, so it says nothing about the box content.
- Subject mode on this burst was not run (the detector was not started). The rule takes any rectangle, so the zone
  case is the same test on the zone rectangle (section 5).

## 3. The reading

Observation model per green plane of the target (DN above black, plane px = 2 sensor px):
P(x) = m + t(x) + s(x) + n_P(x). Here m is the level, t a smooth trend (removed by a least-squares plane), s the scene
(shared by G1 and G2 up to the half-px diagonal shift) and n_P independent noise with variance sigma^2 = a m + b (the
frame's Frame Noise line).

1. Take G1 and G2 of the target and subtract a plane from each.
2. Apply a Tukey window (alpha 0.25) and FFT both. Shift G2 onto the G1 grid by exp(-2 pi i f.off2); the sign was checked:
   fine-band S is +717 aligned and -35 with the opposite sign. Then C(f) = Re(F1 conj F2).
3. Bands in cycles per sensor px: coarse [max(0.008, 1/short side), 0.03), mid [0.03, 0.08), fine [0.08, 0.25]. The fx = 0
   and fy = 0 lines are left out, because row and column pattern noise is shared by G1 and G2.
4. S_B = sum_B C / (N sum w^2) is the variance of the shared structure in the band (DN^2), with no noise bias.
   Under noise alone SD[S_B] = kappa sigma^2 sqrt(N_B) / N, with kappa = sqrt(N sum w^4 / (sum w^2)^2). That is 1.944 for
   2-D Hann (the 1.94 of KNOWLEDGE 5ac) and 1.16 for this Tukey window. **Checked numerically:** on synthetic flat
   fields the null z has an sd of 0.92-1.11 at three noise levels (Poisson-Gaussian).
5. L_B = sqrt(max(S_B - 3 SD, 0)) / m and U_B = sqrt(max(S_B + 3 SD, 0)) / m. L = max over the bands of L_B, and U the same
   for U_B.
6. **Detail** when L >= C_MIN = 1.0 %. Otherwise unrated, with one of two reason texts: *empty* (U < C_MIN, nothing at any
   scale) or *undetermined* (the noise could hide C_MIN, which happens for small targets at ISO >= 6400).

Why per band: a deep defocus keeps only the coarse band. Summed with the noise-only mid and fine bins, its whole-band z
falls under any threshold: ISO 51200 stack crops read z_all 0.6-2.9 against z_coarse 8.8-21.6. The first whole-band
draft withheld 5 of 493 real H crops for this reason.

Why modulation and not z alone: at low ISO cloud is real, significant structure. The 480 px sky boxes at ISO 100-160
read z_coarse up to 468 and z_all up to 27.5, but their modulation stays at 0.80 % or less. A z rule would call low-ISO
sky "detail", and a fixed z threshold also grows with the box area.

Why Tukey and not Hann: Hann gives the outer third of the box almost no weight. With Hann, the AF box of R52_3487 (set P,
mostly sky with a building corner at its left border) read 0.63 % and the blank-label boxes of b0788 / b0803 read
0.57-0.77 %. With Tukey 0.25 the real AF-box minimum rose from 0.57 % to 1.23 %, and the sky maximum only from 0.71 % to
0.80 %.

Where the threshold comes from: the data, not physics. Sky at ISO <= 160 is bounded by the cloud modulation that a 2-3 x
box area holds (0.80 %). At ISO >= 2000 it is bounded by the noise (L 0.07-0.51 %). Real targets start at 0.88 % (crop)
and 1.23 % (AF box). 1.0 % sits between the two, with a margin of only 1.25 x above the sky and 0.88-1.23 x against the
real minimum. **The margin is thin**; section 6 gives the kill rule.

## 4. Evidence

Rows: frames of the pair sets with a decoded target. H 575 frames / 21 bursts (ISO 6400-51200), C 248 / 38 (ISO
100-25600), P 46 / 9. Set V (park1 paths) was not found under my roots: 97 frames, **not measured**. Three targets per
frame: the judged 480 px crop at the frame's registration offset (`crop480`), its centre 160 px (`crop160`, a stress
test for small boxes) and the camera AF box (`af`, only C and P have one; set H is manual focus).

| Targets | n | L min | L 1 % | L 5 % | L median | withheld at 1.0 % | withheld at 1.5 % |
|---|---|---|---|---|---|---|---|
| Sky boxes sampled (13 frames, 160 / 320x144 / 480 px) | 306 | 0 | | | 0 | 306 (all) | 306 |
| AF boxes on sky (b129 7 + 3 points, R52_0001-0004) | 14 | 0 | | | max 0.25 % | 14 (all) | 14 |
| Real judged crops, crop480 | 869 | 0.88 % | 3.16 % | 5.59 % | 20.4 % | **1** | 1 |
| Real AF boxes (C, P) | 288 | 1.23 % | 2.32 % | 4.28 % | 31.4 % | **0** | 2 |
| Real centre 160 px (stress) | 869 | 0.59 % | 1.28 % | 2.67 % | 16.5 % | 4 | 17 |

Sky by ISO (largest L): 100: 0.65 %, 125: 0.80 %, 160: 0.65 %, 2000: 0.07 %, 25600: 0.51 %.

Threshold-edge examples (L below 1.5 %; agent reading of the content):

| Set | Target | Frame (burst) | ISO | Owner | z coarse | L | Content (agent) |
|---|---|---|---|---|---|---|---|
| H | crop160 | R52_6623 (6598+30) | 51200 | 1 of 1 won | 3.5 | 0.59 % | deep defocus, noise-limited |
| P | crop160 | R52_0799 (0788+12) | 3200 | softest | 6.3 | 0.63 % | blank paper of a defocused label |
| H | **crop480** | R52_6387 (6358+30) | 51200 | 1 of 3 won | 3.9 | **0.88 %** | deep defocus, noise-limited (undetermined, not empty) |
| H | crop160 | R52_6620 (6598+30) | 51200 | lost 1 | 4.3 | 0.94 % | deep defocus |
| P | crop160 | R52_0814 (0803+12) | 6400 | softest | 6.8 | 0.97 % | blank label |
| P | **af** | R52_0799 (0788+12) | 3200 | softest | 23.2 | 1.23 % | AF box on blank label paper, defocused |
| P | af | R52_3796 (3785+12) | 100 | softest | 657 | 1.37 % | defocused low-contrast ruler |
| H | crop160 | R52_6562-6566 (6538+30) | 12800 | mixed | 12-14 | 1.25-1.37 % | deep defocus |

How a deep-defocus subject differs from sky: it keeps coarse structure, 1-20 % modulation at periods of 33 px and longer
(the synthetic step blurred by sigma 24 px still reads 7.2 %). Clouds have a significant but faint coarse band
(0.8 % or less). Where the two meet: a blank, low-contrast part of a real object (the label paper, at 1.2-1.4 %) and a
small box at ISO 51200 (noise-limited). The second case reads *undetermined*, not *empty*. A pure-noise reading cannot
be told from sky there, and withholding is the honest answer.

Synthetic checks (prototype `selftest()`, all numbers checked):
- Flat field with a gradient, and faint cloud: empty or undetermined, never detail.
- Steps (3000 -> 600 DN) blurred by sigma 1, 12 and 24 px: detail at both noise levels (L 22.9, 14.7 and 7.7 %).
- A 5 % step blurred by 12 px at the high-ISO noise level: empty or undetermined. This is a predicted loss: a lone,
  faint, very soft edge in a small noisy box.
- Shared row banding of 2 DN: empty (the axis lines are left out).

## 5. Where it sits, and what happens to a frame that fails it

1. **Measure** in the analysis pass, in `field/rawgate.features`. That function already decodes the analysis window
   (`win`) and has the Dark Strip b. Store the band sums and nothing that depends on a: per band S_B (DN^2), N_B, N,
   kappa, plus the level m. These are new row columns, so CACHE_V and GATE_V bump.
2. **Decide** in `rawgate.score_frames` with the resolved Frame Noise slope (`A[i]` after `framenoise.resolve`, b =
   `raw_bg`). Put it after the `nodata` check and before the frame joins `groups`, so an empty frame never enters
   `burst_explain`: no burst centring, no burst medians, no level against the burst's best. Set `mg_p` NaN, `mg_level` ''
   and `mg_why` to the reason text. merged `MODEL_V` bumps because levels change.
3. Burst terms: exclude the frame from Green Detail and Band Ladder references (`regdetail.apply`), so that a sky frame is
   never a burst's reference.
4. Subject mode: the zone rows (`af_viewer.zone_rows` -> `score_frames`) get the same columns from the zone rectangle,
   measured on the zone's own window. For a mask, use the mask's bounding rectangle at first. A mask-weighted window is
   a follow-up.
5. UI: the frame shows as unrated with the reason and the existing subject prompt (T / AutoSubject), the same path as
   `NO_TARGET_WHY`.
6. Cost: one FFT pair on the box planes (a 160 x 80 plane box, well under the decode time). numpy, or C++ in sharplib
   later.

## 6. Test and kill rule

- Before merge: the validation set `validation-2026-10-18` (owner's held-out pairs) and set V on its real paths.
  Count the frames withheld per set and ISO band, and list every withheld frame that appears in a decided pair, with its
  crop.
- Kill (or retune C_MIN) if any of these holds:
  - in a set, more than 1 % of the frames with an AF box or judged crop are withheld;
  - a withheld frame was picked sharper by the owner in a decided pair, and its crop is not mostly blank (owner's call);
  - an owner-flagged sky or blank box stays rated.
- Agreement: the rule only removes frames. Report the pairs dropped and the paired agreement change on the rest (should
  be about 0). Burst centring changes for the other frames of an affected burst (b129); check that C of the remaining
  frames moves the right way on the bursts that contain such frames.
- Wins expected: AF-lost bursts on sky, water or a smooth wall at any ISO; boxes that land on a sky gap between twigs.
- Losses expected: a blank part of a real low-contrast object (label paper, a smooth bird back in shadow) in a small box
  at ISO >= 6400, and a lone faint very-soft edge. Those read *undetermined*: unrated with "detail not measurable above
  the noise" rather than "no detail".

## 7. Open

- Find the cause of the viewer / burst.group offset of 9 (likely a different file list in the viewer's folder; not
  checked).
- The modulation floor of 1.0 % is a data threshold with a thin margin. More AF-lost sky frames at ISO 100-400 with a
  bright cloud edge in the box are the most useful extra test rows. Sky L rises with box area (0.48 / 0.65 / 0.80 % for
  160 / 320x144 / 480 px), so a 1000 px user box on cloud could pass. If one appears, make C_MIN area-aware or cap the
  coarse band's lowest frequency at a fixed period instead of 1 / short side.
- For mask targets: weight the window by the mask, so that a mask with a sky gap is not judged on its rectangle.
