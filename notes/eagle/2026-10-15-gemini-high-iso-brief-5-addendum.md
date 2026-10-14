# Round 5 addendum: three of the offered captures are in (eagle, 2026-10-15)

Companion to `notes/eagle/2026-10-15-gemini-high-iso-brief-5.md`. The user shot the lossless ISO 25600 comb set, a
controlled Dual Pixel RAW On vs Off set (two passes) and an ISO 51200 lit flat after the brief was written. Physical data, no labels. Full record: section "Session 6" of
`notes/eagle/2026-10-15-aperture-ab.md`. Derived data: `scratch/gemini-data/D10_lossless_25600_dpraw/` (README there);
scripts `E_scripts/2026-10-15-gemini5-shots.py`, `E_scripts/2026-10-15-gemini5-dpraw.py` and
`E_scripts/2026-10-15-gemini5-51200.py`.

## Problem 3 (aperture gain pipeline): the 25600 answer

- Lossless cap-on, f/1.4 vs f/4, 8 frames each, electronic and mechanical.
- Comb fundamental at f/1.4: 0.3329 cycles per code, the same delta as at 6400, 12800 and 51200.
- Image b ratio f/1.4 / f/4: 1.1777 [1.1773, 1.1781] electronic, 1.1820 [1.1816, 1.1825] mechanical.
- With b ratio = g^2, U = delta g / (g - 1) = 4.24 (electronic) and 4.15 (mechanical): not an integer, and different
  by shutter mode. Our "U = 4 or 5 set by ISO" reading fails here.
- A competing reading (ours, inferred): the gain is the same at every ISO, g = 4 / (4 - delta) (1.0909 at f/1.4), and
  a share of the read variance enters after the gain: about 2 % at 12800, 4-6 % at 25600, 21 % at 51200. Both readings
  give the same comb. They differ in the shot-noise slope a at 51200: ratio 1.071 (U = 5) vs 1.091 (fixed gain), less
  after the 0.8-1.0 ln shortfall we see in a everywhere. What would put 21 % of the read variance after a digital gain
  at 51200, and is there a third reading? (Answered for the gain, see the next bullet; the source is still open.)
- Decided since (our measurement): ISO 51200 lit flat, mechanical, lossless, f/1.4 1/6400 (3) vs f/4 1/800 (4).
  - Comb 0.3330 at f/1.4. Strip b ratio 1.161 (session 1 electronic: 1.145-1.153).
  - m-matched a ratio f/1.4 / f/4: 1.091 pooled (G1 1.084, G2 1.099), at m 1140. U = 5 predicts <= 1.071; the fixed
    gain predicts 1.091. U = 5 is refuted; the a ratio is 1.2 % above sqrt(b ratio).
  - So the question is now: what read variance (15 % of b at 51200 mechanical, about 21 % electronic, 4-6 % at 25600,
    2 % at 12800) enters after the aperture gain, and why does its share grow with ISO and with the electronic
    shutter? Please predict how the share should scale with ISO under your model, then check it against these four
    numbers.
- Also new: the f/4 base comb at 25600 has peaks at 0.245, 0.312 and 0.490 cycles per code (periods about 4.08 and
  2.04 codes).

## Problem 4 (Dual Pixel RAW): controlled On vs Off

- ISO 25600, mechanical, lossless, f/4 and f/1.4, the same lamp for the lit cells (it dimmed about 2x between the On
  and Off cells; the On 1/8000 and Off 1/250 cells still overlap at m about 1660 DN). Cap-on frames for both.
- Read variance b: image x 1.959 (cap-on, f/4), strip x 1.90. The image/strip ratio is 0.921 with DPRAW On and 0.894
  Off.
- Shot-noise slope a (frame-pair photon transfer, measured image b subtracted, m-matched tiles):
  - f/4 at m about 1660: 71.38 On vs 68.74 Off, x 1.038 (slope of variance against m: x 1.060).
  - f/1.4 at m 540-580: 73.28 vs 71.18, x 1.03.
- a rises with m: +3.7 % per doubling Off (m 540-1660), +1.3 % On (m 1110-1660).
- The aperture gain acts with DPRAW On (strip b ratio f/1.4 / f/4 1.174). The f/1.4 / f/4 a ratio is 1.078 On (m
  about 1100) and 1.098 Off (m 540), against g = 1.087-1.091: the a step is not a stable fraction of g yet.
- Questions:
  - If the main image is the sum of two sub-pixel reads, b should double and a should stay. b is x 1.96. Why does a
    rise 3-4 %? A digital scale s on the sum would give a x s and b x 2 s^2 (x 2.15 for s 1.038), which we do not see.
    Candidates: a different conversion gain or column-amplifier setting in DPRAW readout, the sub-pixel sum done in
    a nonlinear domain, or crosstalk between the two photodiodes. What predicts both numbers?
  - Why x 1.96 rather than x 2: correlated read noise between the two reads (a shared reset or source follower), or
    a slightly lower gain on the second read?
  - Does DPRAW change the noise shape (ACF, PSD) or the comb? The frames are in D10; ask for spectra.
