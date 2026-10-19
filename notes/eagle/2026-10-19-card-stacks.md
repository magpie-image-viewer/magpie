# Through-focus stacks on the owner's card (eagle, 2026-10-19)

Script: `analysis-scripts/stacks/find_stacks.py` (research only). Run over `<card>/DCIM/100EOSR5`, `101EOSR5` and
`102EOSR5` (9,900 CR3: 5,839 in 101, 1,512 in 100, 2,549 in 102), read only. Output in `<data>/stacks-card/`:
`stacks.csv` (the stacks), `runs.csv` (every candidate run), `frames.csv` (metadata of every frame), `bursts_<scope>.csv`
(burst numbers per grouping scope), `sheets/` (a contact sheet per stack). Cost: metadata 20 s for 9,900 files from the
card, image checks 40 s for 276 candidate runs, two cores.

Labels: the stack detection, kinds and confidences are **agent** (automatic, plus contact sheets looked at by eagle).
Pick counts come from the owner's Pair Rating picks (**human**). Scene words are from the card set README (agent).

## 1. Answer

- **The signal is Canon maker-note tag 0x4058, word 1 as float32 (mm)**, the lens focus distance that `field/meta.py`
  already reads as `fd_mm`. It moves every second frame in steps of 1-20 mm at 6-50 m, steadily through a sweep.
  FocusDistanceUpper/Lower are 20 % bins (8.4 / 10.03 / 12.37 m on R52_0298-0312) and cannot show a stack. On the
  focus-bracket stacks the camera also writes `FocusBracketing On`.
- Written as a blur coordinate c = K / d (K = f^2 / (N pitch), all from the frame's EXIF), a step of the signal is the
  change of the defocus blur disc in sensor px. In-camera brackets step 4.3-5.6 px per frame (median of a run) at f/5.6 and
  4.6-4.7 px at f/16 (card 2026-10-16), 5.2-7.6 px on the 2026-10-14 brackets: Canon scales the step with N, so the step in blur is
  nearly constant (measured; stack0929 inferred the same from the coarse bins).
- The card's deliberate stacks **were found before**: the 2026-10-17 card set (`card-2026-10-17.json`) was built from
  the same tag. What was missing is the rating: each card stack was shown as a 12-frame window with about 11 picks rows
  (6 decided frame pairs), too few for the 2026-10-18 geometric fit. Only 6 card stacks (b118-b122, b223) and 20 of the
  2026-10-14 brackets have enough picks; those are the 26.

## 2. "b302 to 310"

The viewer numbers bursts with `field/burst.group` over the frames of the opened root (`Burst {b.burst}` in
`viewer/index.html` `burstLabel`); a new folder always starts a burst, so the number depends on the root.

| scope | bursts 302-310 |
|---|---|
| `101EOSR5` opened alone | R52_2429-2828, nine stacks of 30-71 frames (below) |
| `100EOSR5` + `101EOSR5` (card set numbers b118-b620; the stack refit's B0187-B0193) | R52_0954-0983, nine bursts of 2-6 frames, ISO 3200-4000, no sweep |
| files R52_0302-0310 | inside the bracket R52_0295-0321 (101-alone burst 34, card burst 192, ISO 12800), a walking crow |

The owner's description fits the first: **b302-b310 are viewer bursts of `101EOSR5` opened alone = card-set bursts
b460-b468** ("crow in tree", 2026-10-16 17:01-17:03, 400 mm). In the signal:

| viewer b | card b | files (sweep) | n | ISO | f/ | fd start -> end (m) | sweep px | px / frame | bracket | sharpest preview |
|---|---|---|---|---|---|---|---|---|---|---|
| 302 | 460 | 2429-2455 | 27 | 800 | 5.6 | 44.7 -> 452 | 131 | 5.1 | On | 2441 |
| 303 | 461 | 2459-2485 | 27 | 2000 | 5.6 | 43.3 -> 452 | 136 | 5.3 | On | 2470 |
| 304 | 462 | 2489-2515 | 27 | 100 | 5.6 | 46.1 -> 617 | 130 | 4.3 | On | 2498 |
| 305 | 463 | 2519-2545 | 27 | 2000 | 5.6 | 35.1 -> 154 | 143 | 5.3 | On | 2536 |
| 306 | 464 | 2554-2604 | 51 | 2000 | 5.6 | 43.8 -> 683 | 139 | 2.8 | Off | 2571 |
| 307 | 465 | 2610-2652 | 43 | 8000 | 5.6 | 38.9 -> 242 | 140 | 3.6 | Off | 2631 |
| 308 | 466 | 2660-2715 | 56 | 25600 | 11 | 39.1 -> 683 | 80 | 1.8 | Off | 2686 |
| 309 | 467 | 2728-2778 | 51 | 100 | 5.6 | 38.0 -> 726 | 162 | 3.6 | Off | 2752 |
| 310 | 468 | 2786-2825 | 40 | 800 | 5.6 | 40.1 -> 214 | 131 | 3.6 | Off | 2804 |

All nine move away from the camera, static framing (largest step shift 0-1.05 % of the width), and pass through focus
in the middle (the preview sharpness peaks 9-26 frames in, falling 13-140 x towards the ends). Each was rated only as a
12-frame window around the peak (11-19 picks rows each).

## 3. Method (summary; the script's docstring has the details)

1. Metadata pass (crxfast, header only). Bursts by `field/burst.group`. fd_img = the tag 2.5 stills later
   (`burst.FD_LAG`), so the last 3 frames of a burst have no value (`tail_nofd` in the CSV; a bracket's 30 frames show
   as 27).
2. Monotone runs of c with hysteresis: a run ends when c falls back from its extreme by more than max(0.6 px, 0.35 x
   the median step) or stalls (< 0.3 px over 4 frames). A fixed 0.6 px tolerance split two brackets at a 1.2 px tag
   jitter. Candidates: >= 4 frames, >= 3 px, one focal length and f-number, steps <= 1 s.
3. Kind: **sweep** (>= 10 frames and >= 30 px: a bracket or a focus pull), **short** (>= 12 px: an AF hop through
   focus), minor (below; AF trim, not a stack).
4. Image checks on the PRVW preview only: framing shift by phase correlation (static <= 1.5 % step and 3 % drift; jitter
   <= 3 % / 8 %; else moving), scene change on 96 x 64 thumbnails, sharpness profile (top-2 % squared Laplacian in the
   AF box). Confidence high = sweep, static, scene < 0.10, max/min sharpness >= 2; medium = sweep or short, static or
   jitter, max/min >= 1.5.
5. Status from the pair data: **fit** = an item with >= 30 picks rows (this reproduces the 26 fit stacks exactly; fit
   items have 40-189 rows, the others 1-23), **rated** = fewer, **new** = in no pair set or picks file.

No image fallback was needed: the tag moves on every stack seen.

## 4. Counts per ISO band

Bands by the run's lowest ISO. The brief's bands leave gaps (500-640, 2000-2500, 8000-10000), so the edges are
<= 400 / 500-1600 / 2000-6400 / >= 8000. Counts are runs; a focus wiggle gives 2-3 runs in one burst.

`101EOSR5` alone (50 sweeps in 44 bursts; 11 shorts):

| kind | status | 100-400 | 500-1600 | 2000-6400 | 8000+ | all |
|---|---|---|---|---|---|---|
| sweep | fit | 0 | 0 | 1 | 0 | 1 |
| sweep | rated | 14 | 10 | 11 | 4 | 39 |
| sweep | new | 2 | 1 | 5 | 2 | 10 |
| sweep, high confidence | | 12 | 9 | 9 | 4 | 34 |
| short (AF hops) | | 3 | 2 | 5 | 1 | 11 |

Whole card (80 sweeps, 31 shorts): sweeps fit 26 / rated 41 / new 13; by band 16 / 11 / 25 / 28. `100EOSR5` holds the
2026-10-14 brackets (23, ISO 6400-51200, H) and b118-b122; `102EOSR5` (2026-10-17, 500 mm f/7.1) holds 2 sweeps and 20
shorts, all ISO >= 2000.

At ISO 1600 and below the card has **27 sweeps (21 high confidence, 25 with static framing; 24 rated, 3 new), none in
the fit**: ISO 100 x 6, 125 x 3, 160 x 3,
200 x 2, 400 x 2, 500, 640 x 2, 800 x 3, 1250, 1600 x 4. Scene groups (card set README): bird on antenna / rook
(b224-b227), street lamp and far targets (b329-b333), leaves (b354, b355, b357), pigeons (b371, b372), crow in tree
(b460, b462, b467, b468), sparrow in bush (b557, b560), crow in willow (b595, b618, b619): about 7 scenes.

## 5. New stacks (in no pair set)

| card b | files | n | ISO | f/ | sweep px | dir | framing | conf | note |
|---|---|---|---|---|---|---|---|---|---|
| 187 | 101 0174-0200 | 27 | 4000 | 5.6 | 146 | away | jitter | medium | bracket; walking crow, late pan |
| 189 | 101 0205-0231 | 27 | 4000 | 5.6 | 132 | away | static | high | bracket; crow on the ground, moves |
| 190 | 101 0235-0261 | 27 | 4000 | 5.6 | 135 | away | static | medium | bracket |
| 191 | 101 0265-0291 | 27 | 12800 | 5.6 | 144 | away | static | medium | bracket |
| 192 | 101 0295-0321 | 27 | 12800 | 5.6 | 155 | away | jitter | medium | bracket; crow walks (magpie's 0300-0307) |
| 558 | 101 4001-4054 | 54 | 2000 | 5.6 | 179 | away | jitter | medium | pull, sparrow in bush; continues in the rated run 4059-4077 |
| 560 | 101 4133-4153 | 21 | 125 | 5.6 | 364 | away | static | medium | third leg of a wiggle (4086-4153) |
| 576 | 101 4228-4253 | 26 | 1600-2000 | 5.6 | 178 | away | static | high | pull, bird in bush |
| 576 | 101 4262-4280 | 19 | 2000 | 5.6 | 361 | toward | static | medium | fast pull back |
| 619 | 101 4834-4851 | 18 | 160 | 5.6 | 48 | toward | static | high | crow in willow |
| - | 102 1444-1458 | 15 | 5000-6400 | 7.1 | 339 | toward | jitter | medium | 500 mm |
| - | 102 2314-2332 | 19 | 12800 | 7.1 | 72 | toward | jitter | medium | 500 mm |
| 19 | 100 6718-6744 | 27 | 51200 | 5.6 | 184 | away | static | high | H bracket with no picks |

B0187-B0193 of the stack refit are card bursts 187-193; 193 (101 0325-0351) is a pan with a zoom change (moving, low).
The H brackets 6598 (15 rows) and 6838 (4 rows) are rated but not in the fit.

## 6. What this means for the absolute stage

- Low-ISO through-focus stacks exist: 27 sweeps at ISO 1600 and below in about 7 outdoor scenes, all 400 mm f/5.6, 6-50 m.
  They need **full-sweep pairs** (all frames within about 1 log2 of focus, plus anchors), not the 12-frame gap windows,
  before the geometric fit (5ai) can use them.
- Caveats: one lens and one f-number below ISO 1600; b187-b192 have a walking subject; b557, b558 and b595 have
  jitter framing (wind or hand-held). The 2.5-still tag lag was measured at 30 fps on the screen raws; at 8-12 fps it
  is not checked (it does not change the detection, it moves the run ends by about one frame).
- Retired RAW Detail at normal ISO: the 14 rated sweeps at ISO 100-400 of `101EOSR5` (11 high confidence) are the
  natural set.
