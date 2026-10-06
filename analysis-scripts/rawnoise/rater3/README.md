# Round-3 phone rater (research tool, throwaway)

A phone page for rating the top-disagreement tile of NEW frames. Each item is one 256 px tile of one frame. The page
shows one card per reading (RAW v1, RAW v2, JPEG, v3 n1 and v3 n4) with a verdict (SHARP / MID / SOFT) and a
rank, the plain tile crop large below the cards, and one button per reading under the crop. A button means "this
reading is right"; picking auto-advances. Swipe left/right (or the arrow keys) to move; keys 1..N pick in card order.
Coming back to a frame shows the current pick; a new pick overwrites it.

No human or agent ratings are read or shown. The frames are unlabelled; only the readings are displayed.

## Ranks and verdicts

Every reading is ranked against ONE common reference: content tiles (256 px grid tiles where every reading has a
value) drawn from reference frames (not AF boxes, not the frames of the items), ranked within ISO band (`lt1600`,
`1600-5000`, `ge6400`). Rank = share of the reference tiles of the band that read lower (ties averaged). Verdict:
rank >= 0.67 SHARP, <= 0.33 SOFT, else MID. The reference frames and counts are written to `reference.json`.

Item selection: frames not in round 1 or round 2, one random frame per burst; per frame the content tile of largest
|d| where d = rank(JPEG) - rank(RAW reading); items keep |d| >= 0.5, ordered by |d| descending. When a frame has a
tile where JPEG is further than 0.5 from every RAW reading on the same side ("J against both RAWs"), that tile is used.
Selection uses v1, v2 and JPEG only; v3 n1 and n4 are measured on the item tiles and shown, never used to choose.

## What each card shows

- JPEG: the Library View layers of the tile (from `field/libview.py`): the grey crop, the Edges layer (candidate edge
  pixels dim blue, selected ones bright cyan) and the Points layer (outline-blur points coloured by blur sigma). The
  page's client-drawn Tiles layer is left out.
- RAW v1, RAW v2: a 4x4 map of the reading itself. Each 64 px cell is measured with the same function as the whole
  tile and tinted by its rank against the common reference (red soft, yellow mid, green sharp). RAW v2 cells with no
  detail signal are untinted, low-SNR cells half strength. A cell is a smaller window than the reference tiles, so read
  it as "where this window would sit among the reference tiles".
- v3 n1, v3 n4: RAW v3n variants (`analysis-scripts/rawnoise/v3n/v3n.py`; n1 = v1 with the v2 noise model, n4 = pattern
  removal and best-subtile form). The tile score is ranked against the same reference tiles; the 4x4 map takes each cell
  from the nearest 64 px tile of `v3n.cellmap_bundle`.
- n4 subtiles tile the zone itself (`v3n.zone_starts`, from zone px 0, 64, 128 per axis for a 256 px zone). Picks of n4
  made before the time in `n4fix.json` (next to `items.json`) refer to the earlier, misaligned n4 grid (window corner, so
  the right and bottom 16 px of the zone were unmeasured) and are analysed separately.

## Run

All paths come from environment variables (`MAGPIE_SCRATCH`, `MAGPIE_RAWS`, `MAGPIE_SHARPLIB`, ...); output goes to
`<scratch>/rawnoise/rater3`.

    python analysis-scripts/rawnoise/rater3/build_rater3.py cand
    python analysis-scripts/rawnoise/rater3/build_rater3.py v2 --jobs 6
    python analysis-scripts/rawnoise/rater3/build_rater3.py tiles --jobs 10     # resumable
    python analysis-scripts/rawnoise/rater3/build_rater3.py v3 --jobs 10        # n1, n4 on the reference tiles
    python analysis-scripts/rawnoise/rater3/build_rater3.py items
    python analysis-scripts/rawnoise/rater3/build_rater3.py n4ref --jobs 8      # n4 refit on the zone-tiling grid
    python analysis-scripts/rawnoise/rater3/build_rater3.py n4items             # n4 fields of items.json only
    python analysis-scripts/rawnoise/rater3/build_rater3.py cards --ids n4      # n4 card images only
    python analysis-scripts/rawnoise/rater3/rater_server.py --host <lan ip> --port 8121

`picks.csv` (one row per item, re-picks overwrite) and `picks.log.csv` (every pick, appended) are written next to
`items.json`. An existing `picks.csv` is never reset; a header change makes the server back it up first.

## Adding a reading

Add one entry to `READINGS` in `registry.py` (value, ok, cell and image functions; see the module docstring). Readings
that need their own decode (the v3 ones) get a stage like `v3` in `build_rater3.py` that measures them on the reference
content tiles, written to `work/ref_tiles_v3.json`. Then rebuild `items`. The page and the server read the list from
`items.json`.
