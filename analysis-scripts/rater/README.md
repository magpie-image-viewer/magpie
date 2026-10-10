# raterkit: a phone rater in five steps

Research tool, not runtime: nothing in `af_viewer.py`, `af_field.py`, `field/` or `viewer/` imports it. A rating round is a
config file plus a selection function. The kit builds the crops, keeps a registry of frames already shown, serves a
phone page on the Wi-Fi address, logs the picks and analyses them.

Run everything from this folder (`analysis-scripts/rater/`) with the project Python. Folders come from environment
variables: `MAGPIE_SCRATCH` (registry, round folders, links; default the system temp folder) and `MAGPIE_RAWS` (the CR3
raws, read only). The kit never writes under a raws folder.

## Recipe

1. Write `round.toml` (copy `examples/round7/round.toml` for blind mode or `examples/demo/cards.toml` for cards mode).
   Set `name`, `mode` (`blind` or `cards`), the `[[buttons]]` or `[[cards]]`, the crop policy, and optionally
   `instruction` and the `[highlight]` block.
2. Write the selection function: a few lines that return one row dict per frame (`source`, `file`, `datetime`, `box`,
   `orientation`, `burst`, hidden `strata`, and for cards `cards` and `info`; the full list is the docstring of
   `raterkit/items.py`). `raterkit/pool.py` has helpers to read a run, find a single usable zone, group bursts, link
   sources, find pulse windows and cap frames per burst.
3. Build: `items.build(rows, cfg)` with `cfg = config.load('round.toml')`. It checks the rows against the exclusion registry,
   shuffles with the seed (no two frames of a burst next to each other), cuts the crops and writes `items.json`,
   `config.json`, `server.json`, `strata.csv` and `img/` into the round folder, then registers the round. It refuses to
   rebuild a folder that already has `picks.csv` unless forced.
4. Serve: `python -m raterkit serve --detach <round folder>`. It binds to the Wi-Fi address of the config (`host = "auto"`)
   or the host you give, and refuses `0.0.0.0`. It prints the `ufw` command that opens the port to the local network, and
   writes `server.pid` (`pid host port`). `python -m raterkit status|stop <round folder>`; stop sends SIGINT, then SIGTERM,
   with bounded waits.
5. Analyse: `python -m raterkit analyse <round folder>` replays `picks.csv` (the last row of an item wins, an undo row
   clears it) and joins the hidden `strata.csv`: counts per pick, ISO bands (`lt1600`, `1600-5000`, `ge6400`), and in
   cards mode the per-card credit with a burst-level bootstrap 95 % CI and paired differences (seed 20261014).

## Registry

`python -m raterkit registry backfill` rebuilds `$MAGPIE_SCRATCH/raterkit/registry.csv` from the scratch files of the
earlier rounds. `registry count` prints the rows per round, `registry check <file> [<time stamp>]` says new or seen.
Frame identity is (file name, time stamp); a row with a blank time stamp is a wildcard for that file name. The config key
`exclusion` is `error` (a frame already shown stops the build), `drop` (it is left out) or `allow`.

Counts after the back-fill used for this change (4332 rows, 197 wildcard file names): 854 set 854, graded frames 2438,
rounds 1-2 336 shown plus 24 excluded, round 3 119, round 4 104, round 5 183, round 6 166, round 7 108.

## Page

- Default view fits the whole AF zone plus `fit_margin` px of context; the scale is shown (`Fit 30 %`, `200 %`). Upscaling
  is pixelated, downscaling is smooth. `view = "100"` keeps the fixed 100 % policy.
- Pinch zooms, double-tap cycles fit, then the config `levels` (default 100 % and 200 %), then fit. One finger pans when
  zoomed; swipes step items only at fit. The Fit button (hotkey `f`) returns to fit. The stage has `touch-action: none`.
- Optional per-item highlight PNG aligned to the crop (a measured edge mask, a subject mask), with a toggle button
  (hotkey `h`, default on or off from the config) and an optional instruction line.
- Blind mode shows the crop and the buttons only. Cards mode shows one card per reading (value, verdict, a visual) and the
  `info` fields. Picking a card advances; Undo takes back the last answer.
- In cards mode a pick labels the zone with the verdict of the picked card; every card that agrees is credited; the strict
  variant credits only cards whose rank is within 0.15 of the picked one.

## Security

Only `page.html`, `config.json`, `items.json`, `img/` (fixed name patterns), `/api/picks` and the two POST endpoints are
served. `strata.csv` and `server.json` return 404. A blind item carries only idx, id and the crop; the builder checks that.
Picks are validated against the buttons or cards of `config.json`.

## Worked example: round 7

`examples/round7/round.toml` is round 7 as a config; `rows.py` turns a built round's `strata.csv` and `work/links` into
rows. `python examples/round7/repro.py <round-7 folder> <output folder>` rebuilds it with the kit (rows in their order, no
shuffle, exclusion `allow`, a temporary registry) and compares, read only. Result: 108 items in 4.0 s; 108 of 108 crops
`img/<n>_x.jpg` byte-equal; `items.json` idx, id and `x` equal. Differences: round 7's items carry an extra key `e` that
the kit does not write, and `strata.csv` has another column order, `source` (the link path) instead of `tag`, and extra
columns. Values are equal per column.

## Demos

`python examples/demo/make_demo.py <built round folder> both` builds `demo-blind` and `demo-cards` (10 frames, synthetic
card visuals and a synthetic highlight band; nothing in them is a result) under `$MAGPIE_SCRATCH/raterkit/`; serve them
on 127.0.0.1:8104 with the commands above.
