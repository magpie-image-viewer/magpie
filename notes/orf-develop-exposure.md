# ORF develop exposure

Problem: the viewer shows the embedded preview first, then the developed RAW replaced it and the frame darkened
(8-bit mean L about half: P1013269 57.8 vs 28.5). The E-M5 Mark II RAW is low (raw max 1991 of 4095); the camera JPEG applies gain and a tone curve.

Rule (field/orf.py, DEV_V orfdev2, CACHE_V f16): develop in 16-bit linear, apply one linear gain, then the LibRaw gamma (2.222, 4.5) through a 65536-entry LUT.
Gain = preview p95 of linear luminance / develop p95, capped so the develop clips at most the preview's clipped fraction + 0.1 %. No preview: gain 1.

Statistic: the preview's tone curve is not linear, so the ratio depends on the quantile (P1013269: p50 1.5, p75 1.9, p90 2.15, p95 2.4, p99 2.7). The median leaves the frame far too dark;
p99 is noisy and drives highlights. p95 gave mean L within 1 to 7 % of the preview on the five test frames (p90 left it 10 to 15 % low).

Measured (mean L, p99 L, clipped % of pixels; preview | old | new):
- P1013269: 57.8, 120.8, 0.0 | 28.5, 58.9, 0.0 | 53.8, 98.5, 0.002
- P1013260: 54.0, 159.8, 0.012 | 27.0, 80.3, 0.002 | 53.0, 139.6, 0.047
- coffee 0722: 38.7, 149.1, 0.0 | 18.3, 74.2, 0.0 | 37.5, 129.4, 0.0
- coffee 0740: 38.7, 162.1, 0.0 | 18.2, 82.1, 0.0 | 37.0, 143.3, 0.0
- coffee 0750: 37.6, 151.9, 0.0 | 17.6, 75.8, 0.0 | 35.0, 130.5, 0.0

Time (develop + JPEG encode, P1013269): about 0.60 s before, 0.67 s after (+12 %): 16-bit output +0.05 s, LUT 0.04 s, statistics 0.03 s.
A LibRaw exp_shift pass with the 8-bit output would avoid the LUT but needs the gain first; a half-size develop for the statistic costs 0.28 s and an estimate from the Bayer data did not match LibRaw's scaling, so both were dropped.
