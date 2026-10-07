# Round 5: the blind phone rater (THROWAWAY research tooling, RAW noise spike, 2026-10-07)

Goal: more human grades of R5 Mark II frames, to measure which RAW reading (v1, v2, n1, n4, e1) agrees best with the user.
One frame per screen, no reading, score, ISO or file name shown. The grades are the user's own (human), not agent labels.
JPEG-versus-RAW differences are deliberately not used to choose frames. Plan: `notes/2026-10-07-blind-rater-parked.md`.

Placeholders: `<repo>` the repository, `<scratch>` the scratch folder (`$MAGPIE_SCRATCH`), `<raws>` the raw root
(`$MAGPIE_RAWS`), `<rater5>` = `<scratch>/rawnoise/rater5`.

## Files

- `build_rater5.py`: stages `select`, `af`, `cand`, `v2`, `read`, `items` (the last one is in `items5.py`).
- `items5.py`: strata, shuffle and crops.
- `rater_server.py`, `rater.html`: the blind page and its server (stdlib only). Serves `rater.html`, `items.json` and
  `img/<n>_c.jpg`, `img/<n>_w.jpg` only; `strata.csv` and `work/` are not reachable.
- `analyse5.py`: the analysis, to run once `picks.csv` exists (not run yet).

## Selection

Pool: the R5 Mark II survey rows (`<scratch>/rawnoise/fsurvey/frames.csv`) of the four home folders (`park1`, `park30sep`,
`stack0929`, `cam0929-card1`) and of the field shoots on the mounted external drives. The camera card is never used. All read
only; symlinks live in `<rater5>/work/links`.

Excluded: every frame already graded (the ratings copy `<scratch>/rawnoise/labels/ratings_user_2026-10-07.csv`, never the live
ratings file), every item and candidate of rounds 1-4 and the 854 set. A frame is identified by (file name, time stamp), because
R52 file names wrap. Anchors are the exception.

`select`: per set a quota of bursts (round robin over the three ISO bands), per burst a run of up to 5 consecutive eligible
frames, plus up to 4 frames each side so the burst focus score has a burst. Plus 40 anchor windows (10 per grade).
`af`: `af_field.py` of current main on the links (detector off, C++ box backend). `cand`: runs and anchors that are single-AF-box
frames with a box of at least 96 px (embedded-JPEG px). `v2`: pooled-noise RAW Detail v2 features. `read`: v1, v2, n1, n4 (round-4
tile job code, zone = the AF box), e1 (Edge Width, `edge/edge.py`), the zone SNR m / sqrt(a m + b) (Frame Noise slope a, Dark Strip
read-noise variance b, m the green-plane mean of the box) and the Edge Width point counts. Fusion p (`mg_p`) and the JPEG `fa_p`
come from the `af_field.py` rows (the two are equal on every row of this run).

## Strata (`<rater5>/strata.csv`, hidden)

1. `burst` (65): 13 bursts, 4-5 consecutive frames each, 4 / 5 / 4 bursts in the low / middle / high zone-SNR tertile of the bursts'
   median.
2. `disagree` (60): the frames whose five RAW readings disagree most (spread = max - min of the within-ISO-band percentile ranks
   of v1, v2, n1, n4, e1), 20 per zone-SNR tertile, content classes (edge, texture, flat by the number of kept Edge Width points)
   taken round robin. Not selected on JPEG-vs-RAW.
3. `middle` (40): Fusion p between 0.14 and 0.78, spread over the tertiles and the content classes.
4. `anchor` (18): already graded frames shown blind again (5 sharp, 5 slight, 4 soft, 4 verysoft of the user's four grades).

At most 5 frames per burst outside stratum 1. Zone-SNR tertiles are those of the run frames. Order: seeded shuffle, no two frames of
one burst next to each other. Columns of `strata.csv`: idx, id, stratum, path, burst, run_tag, iso, band, zone_snr, tertile, v1,
v2, n1, n4, e1, mg_p, fa_p, spread, content, anchor_grade, box, scale, orientation, file, datetime.

## Run

```sh
export MAGPIE_SHARPLIB=<sharplib>/build MAGPIE_CANON_CRXFAST=<crxfast>/build MAGPIE_SCRATCH=<scratch> MAGPIE_RAWS=<raws>
python analysis-scripts/rawnoise/rater5/build_rater5.py select --jobs 8
python analysis-scripts/rawnoise/rater5/build_rater5.py af     --jobs 8
python analysis-scripts/rawnoise/rater5/build_rater5.py cand
python analysis-scripts/rawnoise/rater5/build_rater5.py v2     --jobs 8
python analysis-scripts/rawnoise/rater5/build_rater5.py read   --jobs 8     # --limit 20 times a test run
python analysis-scripts/rawnoise/rater5/build_rater5.py items  --jobs 8
python analysis-scripts/rawnoise/rater5/rater_server.py --host <lan ip> --port 8122 --dir <rater5>
```

The server refuses `0.0.0.0`. Open `http://<lan ip>:8122/` on the phone; `#N` opens item N.

## The page

Crop of the AF box at 1:1 (one image pixel per device pixel, centred on the box; a box larger than the crop is shrunk and the
corner tag says "scaled to fit N %"), a small whole-frame view with the box outline in a corner, buttons Soft / Mid / Sharp,
Skip and Undo. Swipe left = next, right = previous. Keys 1 / 2 / 3 / 0 / u on a keyboard. Motion blur counts as unsharp. Picks go
to `<rater5>/picks.csv` (one row per item: idx, id, grade, t) and `picks.log.csv` (every action, undo included).

## Analysis plan (`analyse5.py`)

Per reading (v1, v2, n1, n4, e1; mg_p and fa_p as references), skips left out:

- Spearman rank correlation with the 3-level grade (soft 0, mid 1, sharp 2);
- AUC soft versus sharp (mid left out);
- within-burst pairwise accuracy on stratum 1;
- paired differences to v1;
- anchors' self-agreement: the new grade against the old four-grade rating, equal and within one level.

All with 95 % CIs from a burst bootstrap, 2000 draws, seed 20261006. Split by zone-SNR tertile (main split); ISO band only as a
cross-check. Do not read a verdict into one tertile alone.
