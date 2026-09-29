# ORF develop tone

Problem: the viewer shows the embedded preview first, then the developed RAW replaced it. First the frame was
about half as bright (orfdev1); a single linear gain matched to preview p95 (orfdev2) fixed the mean but the develop stayed flat: the
camera applies a contrast curve, so highlights were dim (grey p5/50/95 on P1013269: preview 29/53/98, develop 29/51/83; P1013260: preview 1/51/120, develop 1/55/108).

Rule (field/orf.py, DEV_V orfdev3, CACHE_V f17): develop in 16-bit linear (gamma 1), box-downscale to the preview's decoded size
(preview decoded at 1/8 by PIL draft, 400x300; the develop is area-averaged to the same size, pixel aligned, same 4:3 crop).
Per colour channel fit a monotone map linear uint16 -> preview uint8: 96 log-spaced bins of develop value, median preview value per bin
(bins with under 3 samples dropped; a histogram bincount, no sort), running max for monotony, linear interpolation in log(1+x) with (0, 0) as the first point,
held above the top populated bin. The 65536-entry uint8 LUT per channel is applied to the full-size develop. Pointwise: nothing blurs or denoises. No preview, or a preview whose aspect (w/h) differs from the develop's by more than 1 % (16:9, 1:1, 3:2 aspect setting): 8-bit LibRaw gamma develop, unchanged (no fit from misaligned pixels; the develop is then darker than the preview).

Choices:
- Per channel, not one luminance LUT plus ratio: means per channel match the preview within 0.5 grey levels on all five test frames, no colour cast, and it reproduces the camera's colour rendering (highlight desaturation).
- Min samples 24 left the top of the curve flat (P1013269 red held at 159 while the preview reaches 239); 3 samples per bin follows the highlights (running max removes the noise).
- Preview scale 1/4 vs 1/8: same result within 0.1 grey; 1/8 is 0.05 s faster.

Measured (grey = 0.299 R + 0.587 G + 0.114 B on a 1/4 box downscale; p5/p50/p95, mean; preview | develop):
- P1013269: 29/53/98, 57.9 | 29/53/97, 58.1 (old gain: 29/51/83, 54.0); RGB means 56.0 58.4 60.4 | 56.1 58.6 60.7
- P1013260: 1/52/120, 54.1 | 2/52/119, 54.3 (old 2/55/108, 53.2); RGB 62.0 52.2 43.4 | 62.2 52.3 43.7
- coffee 0722: 2/36/118, 38.8 | 3/36/118, 39.2 (old 3/38/105, 37.8)
- coffee 0723: 2/39/126, 42.0 | 3/40/126, 42.3 (old 4/43/113, 41.2)
- coffee 0724: 2/38/126, 41.5 | 3/39/126, 41.8 (old 4/42/112, 40.7)
Mean absolute difference to the preview: 1.5 to 2.5 grey levels (old 4.0 to 5.0).

Time (develop, P1013269 / P1013260 / coffee): old 0.70 / 0.62 / 0.57 s; new 0.75 / 0.68 / 0.61 s (single runs, noisy; about +7 %). Extra cost: preview decode 0.03 s, downscale 0.07 s, fit 0.04 s; the old gain statistics (0.06 s) are gone.
