# Runbook: the next TS and A/D tests

This runbook takes a TS (tracking sensitivity) or A/D (acceleration/deceleration tracking) screen test from plan to result. It needs only this repository, the Python packages in `requirements-research.txt` and exiftool (see `../INSTALL.md`). It does not need the viewer, `field/` or `af_field.py`.

Section 5 lists every command that was actually run to prove this. They ran in a fresh virtual environment on 2026-09-25, and their outputs were compared with the reports.

## 1. Choose the test and write down the primary

Before shooting, write down one primary test: metric, test, α and N. Everything else is secondary (`../../notes/AF-TESTS.md`, "Shooting protocol from batch 15 on").

Tests with a ready analysis tool:

| Question | Page | Primary as used before | Tool |
|---|---|---|---|
| TS: does the box stay on the bird through a same-plane twig? (F25 replication) | `bird-sim.html?twigs=1&flip=1` (batch 15 also used the second bird, slow and medium takeoffs) | First eligible crossing held; exact test stratified by type | `af_twig.py` |
| A/D: does −2 stall more on darts? (F24) | `bird-sim2.html?test=dart&flip=1` (darts, A/B blocks of 5) | Stall rule P; Fisher exact test plus block permutation | `af_stall.py --block 5` |
| A/D: lag after near-side reversals (F24) | `bird-sim2.html` erratic types with depth reversals (darts, zigzags) | Focus − head at 100–400 ms after near-side turns | `af_reversal.py` (strip or lens) |
| A/D or TS: general depth tracking on erratic flight (F23) | `bird-sim2.html` erratic | Stratified per-takeoff contrasts | `af_depth.py`, `af_sim2.py` |

The next tests proposed in `../../notes/AF-FINDINGS.md` ("Tests that would firm this up"):

1. **TS with a real obstacle at another distance.**
   - Setup: a twig or dowel on a clamp 20–30 cm in front of the monitor, clear of the markers, strip and barcode. Page: `bird-sim.html?seq=1&flip=1&twigs=0` (slow takeoffs). C1 = TS −2, C2 = TS +2, alternating every flight.
   - Primary: focus pulled to the obstacle, i.e. the lens distance (`lens_fd.py`) nearer than the bird by more than 3 DOF from the crossing to +150 ms.
   - **No tool computes this primary yet.** The barcode knows nothing about a physical twig, so the crossing time must come from the bird's screen position against the twig's position. That needs new code, which could build on `af_reversal.py`'s lens-lag fit and `lens_fd.py`.
2. **A/D on sharp reversals.**
   - Setup: zigzags at dart speed with about 6 waypoints, near-side turns kept clear of the strip's near end.
   - `bird-sim2.html` has **no `test=rev` preset yet** (only `test=dart`), so the page needs that change first.
   - Analyse with `af_reversal.py --metric lens`, paired over consecutive flights. The pairing is also new code.

**Sizing.**
- Batch 15's 38 + 42 analysed takeoffs could detect a hold difference of ±28–29 points with 80 % power (MDE80, `../../notes/AF-BATCH15-VALIDATION.md` §1). Smaller effects need more takeoffs.
- `../../notes/AF-FINDINGS.md` plans the obstacle test as a 10-flight pilot, then about 60 flights per TS over 2 sessions. It plans the reversal test as about 80 flights alternating every flight.
- A stall-rate difference like batch 14's (32 % vs 16 %) needs about 120 pairs for 79 % power (`../../notes/AF-BATCH14-VALIDATION.md` §1).

## 2. Shoot

The protocol from batch 15 on (`../../notes/AF-TESTS.md`):

- **Rig:** RF 50 mm f/1.4, monitor turned 30–40°, camera ~0.8–1 m so that all four corner squares are in the frame. Don't move the camera or the monitor during a session, and don't press `r`.
- **Camera:**
  - Electronic shutter, H+, pre-continuous shooting on.
  - M exposure with fixed shutter and ISO (1/1250 s, ISO 1600 in batches 14 and 15).
  - Image quality M JPEG 6000×4000 Fine, no RAW. The JPEGs carry every maker note the tools need, including tag 0x4058.
- **Settings:**
  - Register the two arms in C1 and C2, identical otherwise, with Auto update set disabled.
  - Flip the mode dial after every flight when the page has one flight type. Flip after every second flight when the page alternates two types (`seq=12`).
  - A missed flip does no harm, because the tools read the setting from EXIF.
  - Don't use long single-setting blocks.
- **Session:**
  - The first 4 flights are warm-up.
  - Counterbalance which setting starts across sessions.
- **Per flight:** half-press or AF-ON while the bird perches, full press at takeoff, hold until the bird is gone.

## 3. Copy and decode

1. Copy the card to the second SSD as a new batch folder, `$MAGPIE_BATCHES/batchN/` (batches up to 15 are on the first SSD, `$MAGPIE_DATA/`). Verify the copy by checksum (for example `sha256sum` on the card and the copy).
2. Never write into the raw folder.
3. Decode (run from the repository root):

```
python3 core/af_bird.py $MAGPIE_BATCHES/batchN --out cr3/batchN/bird -j 16
```

This writes `cr3/batchN/bird_frames.csv`, `bird_summary.txt`, `bird_timeline.png` and `bird_cache.json`. Read `bird_summary.txt` first. Check that the series (settings) are the ones you shot, that the takeoff counts per series are plausible, and that the screen turn and depth of field look right.

## 4. Analyse

Run from the repository root. `CSV` is `cr3/batchN/bird_frames.csv`.

**TS twig hold (batch 15 style):**
```
python3 core/af_twig.py CSV --by AFTrackingSensitivity --arms -2,2 --power --list --csv twig_takeoffs.csv
python3 core/af_twig.py CSV --arms -2,2 --on loose          # robustness: af_compare's box rule
python3 core/af_twig.py CSV --arms -2,2 --thr 0.1           # robustness: a still joins a crossing only above 0.1 occlusion
python3 core/af_compare.py CSV                              # secondary: loss, lag, freezing per series
```

**A/D stalls on darts (batch 14 style):**
```
python3 core/af_stall.py CSV --by AFAccelDecelTracking --arms -2,2 --block 5 --csv stall_takeoffs.csv
```
Use `--merge FROM:TO` when one flight was split into two takeoff ids by a stray still. Use `--exclude ID` for a quality-control exclusion that you decided on before looking at the arms; the tool then prints a sensitivity run with it included. Without `--block` only the takeoff-level tests are printed.

**A/D lag after near-side reversals:**
```
python3 core/af_reversal.py CSV                                        # strip metric
python3 core/lens_fd.py $MAGPIE_BATCHES/batchN --out cr3/batchN/lens.csv
python3 core/af_reversal.py CSV --metric lens --lens cr3/batchN/lens.csv
```
Batches decoded with the current `af_bird.py` have the strip near-end fix. There, add `--accept-edge` to also use strip readings at the strip's end, as the edge-fixed re-analysis did.

**General depth tracking (batch 13 style):**
```
python3 core/af_depth.py CSV --by AFAccelDecelTracking --csv depth_takeoffs.csv
python3 core/af_sim2.py CSV
```

Every analysis tool takes `--by COLUMN` to choose the settings column (`AFTrackingSensitivity`, `AFAccelDecelTracking` or any other `bird_frames.csv` column) and `--seed` for the random stream. Report the seed with the result.

## 5. Proof of independence: commands actually run

On 2026-09-25 a fresh virtual environment was created on the SSD. It held only `requirements-research.txt`, so there was no `field/`, viewer or scipy.
- Every command below ran from the repository root with that environment's Python.
- Outputs were compared with the stored batch CSVs and with the text outputs of the reports.
- The environment and the scratch output were deleted afterwards.

Variables used below:
```
PY=$MAGPIE_DATA/_venv_research_test/bin/python
SSD=$MAGPIE_DATA
S=$SSD/_scratch_research_test
C=<repo>/cr3
LV=<repo>/analysis-scripts/field/val
```

**Environment (Python 3.14.7, exiftool 13.55):**

| Command | Time | Result |
|---|---|---|
| `python3 -m venv $SSD/_venv_research_test` | 1.7 s | – |
| `$PY -m pip install -q -r requirements-research.txt` | 8.9 s | Installed pandas 3.0.6. The other installed versions were not recorded |

**Decoding raws:**

| Command | Time | Result |
|---|---|---|
| `$PY core/af_bird.py $SSD/batch14 --from R52_8345 --to R52_8478 --out $S/b14 -j 16` | 7.3 s | 134 CR3s (two whole takeoffs). Every column identical to the stored `cr3/batch14/bird_frames.csv` for those files, except the takeoff ids, which are numbered within the subset (see DATA.md) |
| `$PY core/af_bird.py $SSD/batch15 --from R52_4163 --to R52_4219 --out $S/b15 -j 16` | 2.9 s | 57 M JPEGs (two whole takeoffs). Identical to the stored `cr3/batch15/bird_frames.csv` in the same sense |
| `$PY core/lens_fd.py $SSD/batch15 --from R52_4163 --to R52_4219 --out $S/lens15.csv -j 8` | 0.8 s | 57 of 57 files with tag 0x4058. No stored reference for batch 15; the batch 14 check is in TOOLS.md |

**Analysis of stored CSVs:**

| Command | Time | Result |
|---|---|---|
| `$PY core/af_sim2.py $C/batch14/bird_frames.csv` | 0.5 s | Identical to `analysis-scripts/opus14/sim2_14.txt` |
| `$PY core/af_compare.py $C/batch15/bird_frames.csv`, then `… --from R52_4107`, then `$PY core/af_compare.py $C/batch7/bird_frames.csv --from R52_2339` | – | Identical to `analysis-scripts/an15/afcompare15.txt` (without its `###` header lines) |
| `$PY core/af_depth.py $C/batch13/bird_frames.csv --epochs 00:56:45,00:59:30 --fnum 1.4` | 26.4 s | Same numbers as `analysis-scripts/opus13/a13.txt` |
| `$PY core/af_stall.py $C/batch14/bird_frames.csv --block 5 --merge 47:45 --exclude 11` | 31.6 s | Same numbers as `analysis-scripts/opus14/primary14.txt`: P 14/44 vs 7/45, Fisher p 0.085, block permutation p 0.197 |
| `$PY core/af_stall.py $C/batch13/bird_frames.csv --arms -2,2` | 2.9 s | P 4/26 vs 0/18, Fisher p 0.133 |
| `$PY core/af_stall.py $C/batch13/bird_edgefix_frames.csv --arms -2,2` | 3.0 s | P 2/26 vs 0/18, Fisher p 0.505 |
| `$PY core/af_twig.py $C/batch15/bird_frames.csv --arms -2,2 --power --list` | 3.3 s | Same numbers as `analysis-scripts/an15/primary15.txt`: 27/38 vs 26/42, exact p 0.599, MH RD +7.0 [−11.5, +25.5] |
| `$PY core/af_reversal.py $C/batch14/bird_frames.csv` | 0.9 s | fh_100_400 +18.5 [+2.5, +33.6] |
| `$PY core/af_reversal.py $C/batch13/bird_edgefix_frames.csv $C/batch11/bird_edgefix_frames.csv --accept-edge` | 1.1 s | +15.9 [−3.7, +38.8] and +9.7 [−4.7, +23.0] |
| `$PY core/af_reversal.py $C/batch14/bird_frames.csv $C/batch13/bird_edgefix_frames.csv $C/batch11/bird_edgefix_frames.csv --metric lens --lens $LV/batch14/frames.csv $LV/batch13/frames.csv $LV/batch11/frames.csv` | 1.2 s | +16.6 [+2.2, +30.0], +10.9 [−6.3, +32.5], +4.3 [−15.4, +21.2] |

**Notes on the run**
- The environment got pandas 3.0.6, a major version above the 2.3.3 the tools were written with. `af_twig.py` and `af_reversal.py` gave the same numbers under both versions.
- The af_depth and af_stall outputs were byte-identical to runs with the system Python (pandas 2.3.3, numpy 2.5.2).
