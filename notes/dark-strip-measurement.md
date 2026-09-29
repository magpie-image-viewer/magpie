# Dark strip and black level measured on the frame

`rawfeat.measure_frame` (used by `rawcrop.info`, `rawgate.features` and both `raw_features` adapters) measures the
left dark strip and the black level on about 512 rows. Rows near the top of the sensor drift high (R5 II first 300 rows by 1 to 5 DN, R6 first 200 by about 1 DN, R7 first block by about 560 DN), so the leading rows are dropped by a rule on the frame's own profile: 16-row block means over the black columns, dropped until two consecutive blocks lie within 4 standard errors of the median of the later half; no per-camera table.

Results on the local sample of 8 bodies (rawpy and crxfast agree on strip and edge):
- R1: strip (8,118), edge 128. R3: (8,150), 160. R6: (8,62), 72. R6 Mark III: (8,150), 158. R7: (8,134), 144. RP: (8,110), 118 to 120. R8: (8,144), 154. R5 II: (8,248), 256.
- Black stays within about 1.6 DN of the tag on R3, R6, R7, RP, R8; within 4.6 DN (crxfast) or 8.6 DN (rawpy) on R1 at ISO 65535 (noise).
- R6 Mark III: the LibRaw tag black (about 0 to 140) is wrong; the measured black is about 512 at ISO 100 and about 2048 at ISO 500 and above.
- R6 Mark III margin is 172 but the lit area starts at column 158; the fixed margin-minus-10 rule put lit pixels in the strip.
- R1 ISO 65535: the old fixed 6 DN edge test fired inside the noise (columns 44, 72). The edge is 128. The threshold is now max(6 DN, 6 sd).

Minimum strip width: 46 columns (`OB_MIN_W`), from a 5 % relative error on the read-noise variance of the smallest analysis window (800 pixels per plane). Measured scatter at 48 columns over 72 rows is 6 to 12 %, no worse than the R5 Mark II at 64. The old fixed 64 rejected the R6 (54 columns).

Other sides: top rows are dark (optical black) on all bodies but drift high in the first rows, so they do not beat the left strip; right and bottom sides are lit on every body (R8 has one dark last column, R6 Mark III 13 extra columns that are not dark). No other useful strip.

Where the rows come from (cost): the first design measured 256 middle rows with a separate decode, which made crxfast reach half the frame and doubled raw_ms (R5 II mean 100 to 182 ms). The second measured the first 512 rows below the top margin in a separate call: still about +50 %, since every call pays the open and the row depth. The final design measures on the read `rawgate.features` makes anyway: `rawfeat.band_rows` widens the window's row range upward to 640 rows (crxfast decodes rows from the top down to the window bottom regardless, so the rows above are already decoded; only a copy is added) and `rawfeat.measure_rows` measures on it. Black is per frame and ISO dependent (R6 Mark III 512 against 2048), so nothing is cached per body. `rawcrop.info` and `luma` (viewer, denoise) still measure lazily with `measure_frame`, one extra top-row decode of about 22 ms on the first open of a frame; that path is display only.

Agreement of the window-band black with the earlier measurements (R5 II, 15 frames of the regression set): 1.29 DN rms against the 256-middle-row result (max 3.8), 1.44 against the whole-frame black; the middle band was 1.95 from the whole frame, so the window band is not worse. The estimate noise at 256 rows is about 1.0 DN per plane on R5 II at high ISO (pixel sd 87), so a 1 DN target sits at the noise floor. R1 at ISO 65535 drifts down the frame from -16 to +9.6 DN (pixel sd about 187), so the black there depends on the rows used by about 10 DN; immaterial to the noise features, but real.

ORF (E-M5 II, rawpy probe): left_margin is 0, so there is no strip to measure and the tags stand in; the ORF path is unchanged (`rawgate.features` refuses non-CR3 anyway).

Cost of the final design (52-frame regression, af_field -j 4, baseline rerun of 0b63805 in the same window): raw_ms R5 II mean 100.9 ms against 103.3 baseline (median 97.5 against 96.3); R8 47.0 against 42.6 (one frame). An interleaved microbenchmark of rawgate.features on 8 R5 II frames gave 26.7, 29.3 and 27.9 ms against 24.1, 24.2 and 25.7 ms (about +10 %). Feature movement against baseline on R5 II: fa_p and mg_p at most 3.5e-4 absolute, lum_r2post 1.1e-3, lum_z2_log10 1.9e-3.
