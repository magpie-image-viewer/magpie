# Round 6: the phone rater for Edge Gated Cross (THROWAWAY research tooling, RAW noise spike, 2026-10-10)

Goal: human picks on frames where Edge Gated Cross (RAW Detail with the edge mask) matters, to see which reading agrees with what
the user sees in the AF zone: RAW ungated, JPEG or RAW gated. The page is NOT blind: it shows the readings. The picks are the
user's own (human), not agent labels. Reuses `../rater5/` (survey join, identities, exclusions, shuffle) and its server design.

Placeholders: `<repo>` the repository, `<scratch>` the scratch folder (`$MAGPIE_SCRATCH`), `<raws>` (`$MAGPIE_RAWS`),
`<rater6>` = `<scratch>/rater6`, `<lan ip>` the laptop's LAN address.

## Files

- `build_rater6.py`: stages `select`, `af`, `rank`, `items` (the last two are in `items6.py`).
- `items6.py`: pool, strata, shuffle, crops and card images.
- `rater_server.py`, `rater.html`: the page and its stdlib server. Serves `rater.html`, `items.json`, `img/<n>_<c|u|j|g>.jpg` only
  (`strata.csv`, `work/` are not reachable). Refuses `0.0.0.0`.
- `analyse6.py`: analysis skeleton, to run once `picks.csv` exists (not run yet).

## Readings

Three `af_field.py` passes over the same links (detector off, C++ box backend), all with the sharplib main that has the gamma
fix and crxfast main, built into scratch (the user's `sharplib/build` is not touched):

- `ungated`: default pass. Fusion p `mg_u` (RAW term with the plain cross).
- `gated`: `MAGPIE_RAW_GATED_CROSS=1`, gamma floor 0.02 (sharplib main). Fusion p `mg_g`; `raw_gated` false = the library fell back
  to the ungated reading (gamma under the floor, or a mask under 16 support pixels); the library then reports gamma 1.0.
- `gated0`: the same switch with a scratch-only sharplib build whose `kGammaFloor` is 0 (`src/rawcross_impl.inl`, one constant,
  never committed): `mg_z`, and the true gamma `gamma`, `raw_mask_px`. An offline floor f is read from it (`analyse6.floor_value`).
  Recipe: `git -C <sharplib> archive HEAD | tar -x -C <scratch>/rater6/src0`, edit `kGammaFloor = 0.0`, cmake Release with
  `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<imgcore> -DSHARP_BUILD_CLI=OFF`, target `sharp`.
- JPEG: the library p `fa_p` of the embedded JPEG (`cache.json`; `frames.csv` overwrites `fa_p` with the Fusion p on scored frames)
  and the library's own level word (`fa_level`; its cuts differ from the Fusion ones).

Card visuals (libview of the viewer, on the AF box): RAW ungated = detail map over the RAW grey; JPEG = edge tiles and points over
the JPEG grey; RAW gated = the edge mask over the RAW grey. Big number and level word: Fusion p and level for the two RAW cards.
The gated card is the floor-0.02 reading and says so ("fallback: = ungated" when the library fell back). The floor-0 reading is
never shown.

## Selection

Pool: R5 Mark II survey frames of the home folders (the external SSDs were not mounted), only NEW frames: not in rounds 1-5
(items, candidates, strata), the 854 set, nor graded in the ratings copy (never the live file). Identity = (file name, time stamp).
Usable: single AF box of at least 96 px, RAW gate on, finite Fusion p in both passes, finite JPEG p. Ranks = within-ISO-band
percentile ranks (ties averaged) over all usable frames (`work/pool.csv`). Strata (hidden; `strata.csv`):

1. `disagree` (48): gated vs ungated rank gap >= 0.5 or opposite sides of Fusion p 0.31 (the likely / unsure cut); largest gaps first, 3 per burst.
2. `pulse` (40): bursts whose lens focus distance `fd_mm` has >= 1 reversal among steps of >= 1 % of the distance (distances under
   30 m); the 5 consecutive frames spanning the movement (most steps plus reversals), the usable ones.
3. `floor` (20): gamma under 0.05 and the floor-0 gated reading disagrees with the ungated one (same test), so the floors differ.
4. `featureless` (36): at most 2 JPEG edge tiles (`fa_tiles`, median 6); frames with a real mask first.
5. `control` (22): gap under 0.15 and the same side of 0.31.

At most 5 frames per burst; spread over the ISO bands (<1600, 1600-5000, >=6400) round robin where frames exist. Order: seeded
shuffle, no two frames of one burst adjacent. The brief's 150 became 166 items.

## Run

```sh
export MAGPIE_SCRATCH=<scratch> MAGPIE_RAWS=<raws>
export MAGPIE_SHARPLIB_FLOOR002=<rater6>/build_src MAGPIE_SHARPLIB_FLOOR0=<rater6>/build_src0 MAGPIE_CANON_CRXFAST=<rater6>/build_crx
python analysis-scripts/rawnoise/rater6/build_rater6.py select
for m in ungated gated gated0; do python analysis-scripts/rawnoise/rater6/build_rater6.py af --mode $m --jobs 12; done  # about 5 min each
export MAGPIE_SHARPLIB=<rater6>/build_src
python analysis-scripts/rawnoise/rater6/build_rater6.py rank
python analysis-scripts/rawnoise/rater6/build_rater6.py items --jobs 6
python analysis-scripts/rawnoise/rater6/rater_server.py --host <lan ip> --port 8120 --dir <rater6>
sudo ufw allow from 192.168.1.0/24 to any port 8120 proto tcp   # once, by the user; remove after the session
python analysis-scripts/rawnoise/rater6/analyse6.py --dir <rater6>   # after picks exist
```

## The page

Top: three cards (RAW ungated, JPEG, RAW gated), each with its visual, P(sharp) and level word. Info line: gamma, ISO, n / N.
Middle: a wide crop of the embedded JPEG at its native scale, shown at a fixed 100 % (one image pixel per CSS px, no scaling), 900 x 1200 image pixels around the AF box (larger when the zone needs it), clamped at the frame edges, the AF box outlined by a 1 px line outside its pixels. The stage opens with the zone centred and pans by drag; swipe to change item outside the stage. `build_rater6.py xcrops` makes `img/<n>_x.jpg` and the `x` entry of `items.json`.
Under it one button per reading in the card order, then Skip and Undo. Swipe left = next, right = previous; keys 1 / 2 / 3 / 0 / u,
arrows. `#N` opens item N. A pick means "this reading matches what I see". `picks.csv` and `picks.log.csv` are append-only (time,
item, id, pick, undo); an undo row clears the item.

## Analysis plan (`analyse6.py`)

Pick -> zone label (sharp when the picked reading's rank >= 0.5, else soft); every reading scored by side (all agreeing readings
credited; strict: also within 0.15 rank of the picked one); per ISO band, pooled, featureless and pulse subsets and by stratum;
paired difference gated (floors 0.01 / 0.02 / 0.05) minus ungated with a burst-level bootstrap 95 % CI (2000 draws). The disagree
and floor strata are selected for disagreement, so they test the disputed frames, not the population. "Times picked" is never an accuracy.
