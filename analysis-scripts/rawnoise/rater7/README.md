# Round 7: blind phone rater for RAW Edge Width and the No-Edge Rescue

Throwaway research tooling (RAW Edge Width spike, 2026-10-10). Not runtime code.

The user grades about 110 new high-ISO frames on a phone, blind: the page shows only the crop at 100 % with the AF zone
outlined and the buttons Soft, Mid, Sharp, No subject, Skip, Undo (hotkeys 1 2 3 4 0 u; swipe left = next, right = previous).
No reading, score, ISO or file name is sent to the page.

## Strata (hidden in `strata.csv`)

- rescue (35): JPEG `noedge` at Ln >= 0.47, RAW Edge Width state edge and se <= 0.35 (the rescue fires). Frames the rescue
  model calls sharp or likely come first, since the rescued-sharp precision is the test.
- noedge_none (15): the same noise, JPEG `noedge`, the rescue does not fire.
- disagree (35): scored frames at ISO >= 6400 (or Ln >= 0.47) where F1 and the runtime merged8 land on different sides of the
  cuts 0.31 / 0.78 or differ by >= 0.25 in p; frames where x_E itself moves the score (F1 against the refit M0) come first.
- pulse: runs of consecutive frames of bursts whose focus distance reverses (`items6.pulse_windows`).
- control (10): F1 and merged8 agree, spread over the levels.

All frames are new (not in rounds 1-6, the 854 set or the ratings copy). At most 3 per burst (pulse runs excepted).

## Run

Through a python with the spike environment (the PYTHONPATH of `edgewidth/`, `rater5/`, `rater6/`, `rater7/`), with
`MAGPIE_SCRATCH` holding `rater6/` (the af_ungated run), `edgewidth/` (`eb.pkl`, `ew_854.csv`) and `rawnoise/`.

    build_rater7.py read     # RAW Edge Width readings of the candidates -> work/ew7.csv, work/pool7.csv
    build_rater7.py pick     # F1 / M0 / rescue fits, strata -> strata.csv, items.json, work/rescue.txt
    build_rater7.py crops    # wide crops -> img/
    build_rater7.py overlays # Edge Width core masks as PNG overlays -> img/<n>_e.png, `e` flag in items.json
    rater_server.py --host <lan ip> --port 8120
    analyse7.py              # after the grading: analyse7.txt

`picks.csv` and `picks.log.csv` are append-only; the current state is the replay of `picks.csv`.

## Page

The stage fits the whole AF zone with a margin (label "fit N %"). Upscaled pixels are crisp, downscaled are smooth.
Double-tap or pinch zooms (fit, 100 %, 200 %, 400 %, up to 800 %), drag pans when zoomed, swipe steps items at fit scale
only, the Fit button (key f) resets. The Edges button (key e, default on) tints the pixels the RAW Edge Width reading
measures (the confirmed core mask, same geometry as the crop). Frames with state none or lowsnr have no overlay and show
"no measured edge". The page shows no score, level or ISO.

## Notes

- F1 and M0 are fitted on all ISO >= 1600 rows of the 854 set (spike D5, no leave-one-out), with the stored inputs.
  The runtime merged8 p (`p_m8`) is rebuilt exactly (`cppmodel.lib_level`, `diffraction.tile75`, `rawgate.stored`; matches
  `mg_p` to 1e-9, asserted).
- The rescue model is F1 without fa_tile75, fitted the same way (eagle design C4).
- The grades are the user's (human rater), not agent labels.
