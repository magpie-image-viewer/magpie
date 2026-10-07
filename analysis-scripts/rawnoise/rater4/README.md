# Round-4 phone rater (research tool, throwaway)

An aperture set for the diffraction study. Same page, picks and cards as round 3 (`../rater3/README.md`): readings RAW v1,
RAW v2, JPEG, v3 n1, v3 n4, ranked against the SAME round-3 reference tiles (not rebuilt). The user's picks on frames of the
R5 Mark II with the RF100-500 at f/10 and narrower, shot with the RF1.4x and the RF2x, tell blur that rises with the
f-number (diffraction) from blur that jumps with the extender at the same f-number.

What differs from round 3:

- Candidates come from the aperture survey (`../fsurvey`), not from the analysed base: strata 1.4x f/10, 1.4x f/11, 2x f/11,
  2x f/13, 2x f/14, 2x f/16, about 20 frames each (fewer where the survey has fewer bursts), spread over the ISO bands.
  Frames may lie on external drives; they are read in place, read only. AF box, burst and `es` come from an `af_field.py`
  run on symlinks (`work/links`), so a copy of the base `frames.csv` with the new rows is what the Measurer reads.
- Excluded: every frame of rounds 1, 2 and 3 and of the 854 graded set. One random frame per burst.
- Per frame the content tile of largest |d| (as in round 3) with no |d| threshold; d is recorded in `strata.csv`.
- Items are shuffled over the strata (seeded). The page shows only the position: no file name, f-number, extender, ISO or d.
  `strata.csv` (item id, path, stratum, f-number, extender, ISO, burst, d) is for the analysis.
- `registry4.py` leaves a slot (`EXTRA`) for a sixth reading `es` (Edge Spread); not built.
- `tilejob4.py`: workers read a frame from the `path` of its item.

Run: `build_rater4.py select | af | cand | v2 | tiles | items` (env as round 3, plus `MAGPIE_CANON_CRXFAST` if
`../crxfast/build` lacks `crxfast_read_meta_buf`), then `rater_server.py --host <ip> --port 8122`.
Output: `$MAGPIE_SCRATCH/rawnoise/rater4` (`items.json`, `img/`, `picks.csv`, `picks.log.csv`, `strata.csv`).
