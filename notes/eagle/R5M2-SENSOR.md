# Canon EOS R5 Mark II: sensor and RAW findings (eagle, consolidated 2026-10-15)

One-file summary of what the Magpie measurements established about the R5 Mark II sensor and its RAW data. The
detail, row counts and scripts are in `notes/eagle/KNOWLEDGE.md` (sections 4, 4a, 5u-5aa, 7, 7a) and
`notes/eagle/2026-10-15-aperture-ab.md`. Status: **parked** by the user on 2026-10-15; the open questions at the end
are not being pursued.

Label sources: everything here is physical measurement (cap-on dark frames, lit flats, focus-stack ladders with
agent-made blur labels). No human ratings are involved. "Inferred" marks a conclusion that is not measured directly;
"cited" marks an outside source; Gemini statements are listed only where our data checked them.

## 1. Body and format

- 45 MP stacked back-illuminated CMOS, pitch 4.39 um (EXIF FocalPlaneXResolution gives 4.40 um), optical low-pass
  filter fitted (cited, Canon specifications).
- RAW: 14-bit in every local file (9,401 files checked), black 2048 per channel, white 16383. Lossless RAW and lossy
  C-RAW (CRX, LeGall 5/3 wavelet quantisation).
- Masked optical-black columns (the Dark Strip) give the read variance b per frame and plane; remove column means.
  Image b / strip b at ISO 25600: 0.894 mechanical, 0.866 electronic, 0.921 with Dual Pixel RAW.
- Image dark level at ISO 6400 mechanical sits within about 1 DN of the file black (cap-on, 1/40-1/4 s and 1/125 s).
  It rises with ISO: image minus strip mean 3-9 DN (6400-12800), 43 DN (25600), 88 DN (51200).
- Electronic-shutter frames at ISO 25600 are not 12-bit codes stored x 4: no 0.25-cycle histogram comb (inferred from
  the comb; residues not counted).

## 2. Noise model: var(DN) = a m + b

- m = signal above black (DN); a = shot-noise slope (DN per electron); b = read variance (DN^2).
- a / (ISO / 1000) = 2.5-2.7 for ISO >= 500 (median 2.63, 159 frames); 2.8-3.6 at ISO 100-320. Unity gain is near
  ISO 380 (derived).
- Ladder noise lines (lossless, electronic, m about 1060-1190 DN):

  | ISO | a | b (DN^2) | b share of variance |
  |---|---|---|---|
  | 6400 | 18.4 | 2205 | |
  | 12800 | 34.8-35.5 | 8800-8870 | |
  | 25600 | 68.0-68.5 | 34500-34600 | |
  | 51200 | 131.8-132.5 | 115400-115700 | 42 % at m 1191 |

- b_G by ISO (park1, C-RAW strip): 99 (400), 141 (500), 96 (800), 152 (1000), 153 (1600), 554 (3200), 1970 (6400),
  7807 (12800). The drop at ISO 800 points to a dual-gain switch near 800 (inferred).
- Input-referred read noise about 2.6-2.7 e- at 12800-51200 (derived from a and b).
- ISO 51200 vs 25600 (f/4, mechanical, lossless): strip b x 3.68, a about x 1.84-1.89. The total gain step is about
  1.9, not 2; 51200 is not a plain x2 digital push (inferred).
- Per colour: blue shot gain g_B = a_B / a_G 1.18-1.22; strip b_B / b_G 1.25-1.38, fixed in ISO and independent of the
  white balance. Red about equal to green. One a for all planes is wrong on this body.
- G1 vs G2: a differs by 1.5-4 % in lit flats (G1 higher); the green-pair rule still holds (corr(G1, shifted G2)
  0.004-0.026 in noise).

## 3. Shutter modes and drive

- Electronic shutter read variance: x 1.66-1.68 over mechanical and EFC (ISO 12800 and 25600, lossless and C-RAW).
  EFC equals mechanical (x 0.995). a is unchanged.
- Drive mode (Single vs Continuous) does not change b (EFC continuous / single 0.9991).
- Mechanical exposure times: at 1/1600-1/4000 s the frame gets more light than nominal (fit: about 59 us extra). Do not
  treat nominal times below 1/1250 s as exact exposure ratios. Electronic times of 1/16000-1/32000 are not
  proportional to nominal (x 5.1 from 1/32000 to 1/8000).
- Read variance rises 2.6 % from 1/40 to 1/4 s exposure (ISO 6400; dark current or heating, inferred).

## 4. Dual Pixel RAW

- With DPRAW On, read variance b x 1.96 (image; strip x 1.90) and a x 1.03-1.04 (ISO 25600, mechanical, lossless).
  At 12800-25600 EFC, b about x 1.88.
- The main image is the sum of two sub-pixel reads (inferred from b x 2). A+B is track 2, A track 4; the A-track black
  is lower than A+B by 0.2 DN (ISO 100) to 9.9 DN (25600) and differs per CFA phase.
- DPRAW arrived with firmware 1.3.0 (user).
- Project rule: DPRAW must be part of the noise pool key (b and a). Further DPRAW physics was dropped from scope.

## 5. In-camera digital processing visible in the RAW

- **Aperture gain** (peripheral illumination correction OFF in every session): wide apertures get a digital gain
  applied to the RAW.
  - Read variance ratio to f/4 at 12800: f/1.4 1.188, f/1.6 1.167, f/1.8 1.135, f/2 1.105, f/2.2 1.074, f/2.5 1.043,
    f/2.8 1.029, f/3.5 1.021, f/4.5 1.001. Smooth in f-number, lens-independent (EF 50, RF 50, RF 70-200), uniform over
    the frame, instant, no drift; the Dark Strip carries it too. Per colour R > G > B (f/1.4: 1.232 / 1.188 / 1.161).
  - It follows the recorded (effective) f-number, including teleconverters and ring positions inside a stop.
  - Mechanism: the code histogram shows a comb at 1/3 cycle per code for f/1.4 at every ISO from 6400 to 51200. It
    fits a gain g = 4 / (4 - delta_N) applied at sub-code precision and rounded once (delta_N fixed per f-number:
    f/1.4 0.333, f/2 0.197, f/2.2 0.141; f/1.4 g = 12/11 = 1.0909). A plain gain on integer codes is ruled out.
  - Shot noise follows the gain: lit-flat a ratio f/1.4 / f/4 1.091 at 51200, f/2 about 1.04-1.05 at 6400.
  - The read-variance ratio is below g^2 at high ISO: a share s of b enters after the gain, 2 % (12800), 4-6 % (25600),
    15 % (51200 mechanical), about 21 % (51200 electronic). In DN^2 this post-gain variance grows faster than b; its
    source is unknown.
- **Base histogram combs** at f/4: 0.0785 cycles per code (6400-12800), 0.245 / 0.312 / 0.490 (25600), 0.12 (51200),
  and a signal-dependent comb near 0.12 in bright frames. Non-integer digital scaling at sub-code precision exists on
  every recent Canon body checked (R5, R5 Mark II, R1).
- **ISO 51200 low-pass**: green noise lag-1 correlation +0.034 (true, after removing the detrend bias), diagonal
  +0.020, vertical lag-2 +0.007; high-band PSD ratio 0.82-0.83, equal in lossless and C-RAW (so upstream of CRX). At
  6400-25600 the noise is close to white (lag-1 <= 0.017, PSD ratio 0.95-0.98). Consequence: band-pass noise is not
  white at 51200 (octave gain vs white 0.98 / 1.12 / 1.20 / 1.23 / 1.24 for octaves 0-4); noise calibration must be
  per ISO.

## 6. Linearity and the shot-noise slope

- Mean response, ISO 6400, f/4, mechanical, lit flat, up and down sweeps 1/40-1/4 s with lamp drift fitted:
  m proportional to t^gamma, gamma 1.0135 +- 0.0011 (m 160-1650 DN). Slightly superlinear, or the slow mechanical
  times deviate by about 3 % over that range; this design cannot separate the two.
- a rises with m: +1.4 % (short times), +1.6-1.9 % (long times) per doubling of m at ISO 6400; +3.7 % at 25600
  mechanical; the same at a fixed tile. The superlinearity explains about half of it; scene residue, PRNU and row
  flicker are ruled out. Over a 16x range of m, a changes by 6-7 %: compare a only at matched m.

## 7. C-RAW

- CRX L0 quantiser step HL (HH): 20 (40) at ISO 1600-5000, 25 (51) at 6400, about 28.5 (57) at 8000, 40 (80) at
  12800, 64 (128) at 25600, 102 (204) at 51200. Low-activity blocks take finer steps; low-ISO frames mix steps.
- At high ISO the quantiser adds about 0.3 % of the noise variance; C-RAW and lossless agree on a and b within 1-2 %
  at 12800-51200.
- At ISO <= 800 C-RAW suppresses image-area dark variance (ISO 100: image b 2.6 vs strip 21 DN^2); use the strip.
- Dark Strip vertical correlation (lag-1 y 0.013-0.022, lag-2 0.006-0.012) appears in C-RAW strips only; lossless
  strips do not show it.

## 8. Optics floor (derived)

- Pixel aperture sigma 0.29 sensor px; OLPF Gaussian-equivalent sigma about 0.5 sensor px (inferred, not published);
  in-focus floor about 0.7-0.8 sensor px at f/2.8-f/5.6. Diffraction Gaussian sigma 0.42 lambda N.

## 9. Rules for the project

- b per frame from the Dark Strip (it carries the aperture gain and the shutter mode).
- Noise pool key for a: ISO, exact third-stop f-number, Dual Pixel RAW. Shutter mode matters for b only.
- Use a per-ISO noise shape at 51200 for any band-pass noise calibration.
- Compare shot-noise slopes only at matched signal.

## 10. Open (parked)

- Source of the post-gain read variance and why it grows faster than b with ISO.
- The other half of the a(m) rise; superlinear response vs slow-shutter timing.
- The 1.66-1.68x electronic-shutter read variance mechanism; its ISO dependence at 100-800.
- Why the f/1.4 a step varies 0.8-1.1 of g in ln between sessions; R > G > B in the aperture gain.
- The base and signal-dependent histogram combs.
- Whether the 51200 low-pass is a read-chain property or a filter.

## Raw data

- Aperture sessions 1-6: SSD folders `2026-October-15-aperture-ab` to `-ab-6`.
- Linearity series 1-4 and cap-on: SSD folder `2026-October-15-linearity` (R52_8350..8502).
- Ladders: cards 1014 and 1014b. Derived tables: the Gemini data package (`<workspace>/scratch/gemini-data/`).
