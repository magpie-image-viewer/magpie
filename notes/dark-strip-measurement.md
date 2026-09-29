# Dark strip and black level measured on the frame

`rawfeat.measure_frame` (used by `rawcrop.info`, `rawgate.features` and both `raw_features` adapters) measures the
left dark strip and the black level on the pixels of 256 middle rows (top rows drift high; middle rows agree with the R5 Mark II tag to 0.4 DN rms).

Results on the local sample of 8 bodies (rawpy and crxfast agree on strip and edge):
- R1: strip (8,118), edge 128. R3: (8,150), 160. R6: (8,62), 72. R6 Mark III: (8,150), 158. R7: (8,134), 144. RP: (8,110), 118 to 120. R8: (8,144), 154. R5 II: (8,248), 256.
- Black stays within about 1.6 DN of the tag on R3, R6, R7, RP, R8; within 4.6 DN (crxfast) or 8.6 DN (rawpy) on R1 at ISO 65535 (noise).
- R6 Mark III: the LibRaw tag black (about 0 to 140) is wrong; the measured black is about 512 at ISO 100 and about 2048 at ISO 500 and above.
- R6 Mark III margin is 172 but the lit area starts at column 158; the fixed margin-minus-10 rule put lit pixels in the strip.
- R1 ISO 65535: the old fixed 6 DN edge test fired inside the noise (columns 44, 72). The edge is 128. The threshold is now max(6 DN, 6 sd).

Minimum strip width: 46 columns (`OB_MIN_W`), from a 5 % relative error on the read-noise variance of the smallest analysis window (800 pixels per plane). Measured scatter at 48 columns over 72 rows is 6 to 12 %, no worse than the R5 Mark II at 64. The old fixed 64 rejected the R6 (54 columns).

Other sides: top rows are dark (optical black) on all bodies but drift high in the first rows, so they do not beat the left strip; right and bottom sides are lit on every body (R8 has one dark last column, R6 Mark III 13 extra columns that are not dark). No other useful strip.

Cost: the middle-row band makes a crxfast windowed decode reach half the frame; raw_ms per frame in af_field roughly doubled on the 52-frame set (R5 II mean 100 to 182 ms).
