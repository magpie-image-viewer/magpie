# Multi-point AF frames scored on the Subject Fusion zone (2026-10-15)

Branch `multi-af-score`. Author: sparrow. Versions: `GATE_V` g12, `MODEL_V` merged11x, `CACHE_V` unchanged (c12).

## Design

Where a multi-point frame (`af_mode` `multi`) dropped out: every score path keys on `af_mode == 'single'` and on the one AF box in
`af_boxes` (`rawgate.score_frames`, `rawgate.add_to_row` / `_box`, the Burst Registration pass `_rgd_pass`, `libview`). A multi
frame never gets the RAW readings (the analysis pass stops at `_box`), so it has no `mg_p`, Green Detail or Band Ladder, and the page
showed "camera lost the subject". The one rectangle that exists per multi frame is the tracked selection: `tracked.json` keeps,
per frame, the tracked box and (with a mask) the Subject Fusion zone. The zone's own measured row was not stored, only its p;
`track.measure_zone` now returns it too (`fa_sm_row`). The smallest wiring: after `B.analyse`, `af_viewer.zone_rows` replaces the
columns of each multi row that has a zone (or, with no mask, the tracked box) by that measurement and sets `af_mode` `single`, so
`score_frames`, Burst Registration (crop centred on the zone; the cache key carries the zone), levels and ranks read it as a
single-box frame. Single-AF rows are never touched. No selection, subject absent from the frame, a zone with no Fusion inputs, or a
selection measured before the row was kept: no score, `zone_why` says which, and the page shows it in place of "camera lost the
subject". `rawgate._box` and the RAW readers take a `window`. Saving a selection re-runs the Burst Registration pass for the
folder (`STORE.zones_changed`).

Choice not in the brief: the flower stacks (all 690 frames of the high-ISO folder) have no detectable subject (the detector gives
no candidate on any of the 30 frames sampled per series), so no mask and no zone. A T box (hand-drawn rectangle) then has the
tracked box only. Without the fallback the user's own case would stay unscored, so the tracked box stands in for the zone when the
subject has no mask (`box_row`, kept for multi frames only, so tracked.json stays small for single-AF folders). It is the
"subject rectangle" of the user's argument.

## Single-AF bit-identity

`af_field.py --box-backend cpp` on 24 single-AF frames of `noise_bands.json` (f100, two bursts), HEAD archive vs the branch:
`frames.csv` identical in every column except `raw_gv` (g11 vs g12) and the `*_ms` timings. So `CACHE_V` stays `c12`: the cached
rows of single-AF frames stay valid (`raw_gv` is stored for information, no cache check reads it). `MODEL_V` merged11x moves only
`tracked_stamp`, so saved selections are measured again.

## Recalibration check: zone as the box vs the AF box

Same model, same coefficients, no refit. Frames: the Pair Rating set `rate-2026-10` (human-rated, single AF), 18 bursts (park1,
park30sep, ISO 1250 to 12800), AutoSubject pick and combined tracker, `fa_sm_mg_p` (zone) against `mg_p` (AF box) on the same frame.
202 frames with both p.

| | mean | q05 | q25 | median | q75 | q95 |
|---|---|---|---|---|---|---|
| AF box p | 0.674 | 0.008 | 0.449 | 0.827 | 0.970 | 0.997 |
| zone p | 0.743 | 0.092 | 0.616 | 0.860 | 0.972 | 0.996 |
| zone minus AF box | +0.069 | -0.285 | -0.028 | +0.012 | +0.151 | +0.631 |

Levels (sharp / likely / unsure): AF box 103 / 47 / 52; zone 111 / 50 / 41. Same level on 70.3 % of frames; mean absolute
difference 0.171; correlation 0.66. The zone is larger than the AF box and sits on the sharpest block, so it reads somewhat sharper:
a small positive shift and a level change on 30 % of the frames. This is a moderate shift, not recalibrated: the model was fitted on AF boxes. 37 of 202 frames
gain a level, 23 lose one. The frames with no zone p (a few at the ends of a burst) are not in the table.

The high-ISO flower stacks have no AF-box p to compare (multi AF), so only the pairwise accuracy below applies to them.

## High-ISO stacks (human picks)

Scratch viewer, port 8106, 3 series of the folder (R52_6178, 6328, 6418; 30 frames each), a hand-drawn 600 px box on the bouquet
(T), tracked by the combined tracker. Picks: scratch copy of `picks.csv` (state4, human; last pick of a pair wins; ties and undo
rows dropped). All frames `multi`; before the change none had a p.

- mg_p appears where the frame is not withheld: series 1 (ISO 12800): 14 of 30 (the 16 near the ends are `overnoise`); series 2: 1 of 30 (the rest
  `overnoise`, ISO too high for the fitted range); series 3: 13 of 30 (`noedge` at the ends, `overnoise` for some).
- Series 1 mg_p, frames 6194 to 6207: 0.011, 0.784, 0.048, 0.138, 0.075, 0.075, 0.209, 0.902, 0.959, 0.962, 0.524, 0.299, 0.057, 0.057 (peak 6201
  to 6203). Green Detail gd_z peaks at 6202 (0.22); Band Ladder bl_x is highest at 6202.
- Pairwise accuracy on the human picks (pairs with both values, non-tie):

| score | pairs | correct | accuracy | pairs left out |
|---|---|---|---|---|
| mg_p | 54 | 44 | 0.815 | 164 (frame withheld or equal) |
| Green Detail gd_z | 186 | 149 | 0.801 | 32 |
| Band Ladder bl_x | 186 | 163 | 0.876 | 32 |

  mg_p covers only a quarter of the pairs; no CI is given (3 series, 218 non-tie pairs). Not a result of the bootstrap protocol.

## Unverified

- The library-row screenshot: the SSD with the high-ISO folder was unmounted after the API runs (the viewer then reported "a file
  vanished while listing the folder"), before I could take it.
- The page's new note text ("Several AF points: scored on the Subject Fusion zone ...") was only syntax-checked (`node --check`),
  not seen.
- Series 2 had almost no p at ISO 51200 (overnoise), so the check of Green Detail and Band Ladder on it came from API values.
- AutoSubject on a multi-AF folder was not run (no detectable subject in the stacks); the autoseed path is unchanged.

## Commands

```sh
source <repo>/../magpie-data/agent-env.sh
$MAGPIE_PY af_viewer.py <scratch>/hi --host 127.0.0.1 --port 8106 --state-dir <scratch>/state --ratings <scratch>/ratings.csv --owner agent
curl -s -X POST localhost:8106/api/autoseed -d '{"p": "<scratch>/hi/R52_6178.CR3", "box": [3300, 2820, 3900, 3420]}'
curl -s -X POST localhost:8106/api/track -d '{"p": "<scratch>/hi/R52_6178.CR3", "box": [3300, 2820, 3900, 3420], "auto": true}'
curl -s "localhost:8106/api/folder?d=<scratch>/hi"   # frames: mg_p, gd_z, bl_x, zone_box, zone_why
```
