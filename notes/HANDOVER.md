# Session handover — 2026-09-25 (evening)

Checkpoint for continuing in a new chat. Git tag `checkpoint-2026-09-25` marks the code state; the backfill status below was updated after the tag. Read this first, then `notes/VIEWER-HANDOFF.md` and `docs/viewer/FOCUS-MODEL.md` for the model details, `docs/INSTALL.md` §6/§6a for the detector, GPU and native-kernel setup.

## Where things stand

Everything is merged into `main`; there are no open branches or agent worktrees.

| Area | State |
|---|---|
| Focus model | `MODEL_V` **fa4b** in `field/focus_abs.py`: bird-outline edge fit (`boundary_fit`, `fa_s_bf25`), ridge-logistic `p_bird` with submodels for missing inputs (`P_COEF`), no-bird cap. Refitted on the user's 249 viewer ratings (park1 + field0925). |
| Accuracy (leave-one-burst-out, 242 frames with a sharpness rating) | fa4b 0.818 accuracy / 0.872 AUC; fa3 0.752 / 0.784; box only 0.694 / 0.757. All ratings were given with the bands shown (`shown` = 1), none blind. |
| Cache | `CACHE_V` **f7**. `field/park1/cache.json` (7389 rows), `field/field0925/cache.json` (3714 rows, seeded from the accuracy agent's run; gitignored) and `field/_viewer/cache.json` were migrated **without** `--csv`, so no row has `fa_s_bf25` yet: park1 rows are box-only (detector "not run"), field0925 rows use the `fa_s_bb` fallback. Pre-migration backups: `$MAGPIE_DATA/cache_backup/*_pre_f7.json`. |
| Detector speed | ncnn + Vulkan on the Radeon 860M (`field/det_backend.py`, auto-selected in `_venv_gpu`), CPU onnxruntime fallback. Speed branch merged: BLAS pinned to 1 thread, 1 ORT thread per worker, optional C kernels (`field/native/focuskern.c`, built locally as `field/native/libfocuskern.so`, bit-exact self-test on load, numpy fallback). Full park1 detector pass: about 30 min on the GPU at `-j 8` (GPU 98 % busy), about 38 min on CPU at `-j 16`. INT8 model is opt-in only (changes 12 bands). |
| Viewer | Running on port 8052 (PID 3111507), roots: `rate_fa4` copy folder, park1, field0925. It rescored with fa4b on start, but shows provisional bands until the backfill below is migrated in. |

## park1 detector backfill: stopped, resume first

The run (fa4 code, ncnn GPU) was stopped at the user's request at **1150 of 6879 frames**, because the SSDs were being disconnected. `park1_subject_f7.csv` was checked afterwards: 1150 complete rows, 0 errors, no truncated last line. With both SSDs mounted again, the same command resumes where it stopped (about 26 min left):

```
cd $MAGPIE_RAWS/park1-work/focus_abs
MAGPIE_REPO=<repo> nohup $MAGPIE_DATA/_venv_gpu/bin/python \
    subject_park1.py -j 8 --out park1_subject_f7.csv > subject_park1_f7.log 2>&1 &
```

The venv, models and cache backups live on the first SSD, so it must be mounted at the same path. Progress: `tail subject_park1_f7.log` (the Vulkan device lines at the top are ncnn start-up noise). Rows are flushed every 50 frames. The resume check does not detect a truncated last line, so after any hard stop verify that every row of the CSV has as many fields as the header before resuming.

## Next steps, in order

1. **When the park1 run ends** (log shows `6879/6879`): check the error count (`python3 -c "import pandas as pd; s=pd.read_csv('park1_subject_f7.csv'); print(len(s), (s.error.fillna('')!='').sum())"`).
2. **field0925 backfill** with the same script (the `--raw` option was added for this; run after park1, the GPU is saturated by one run):
   ```
   cd $MAGPIE_RAWS/park1-work/focus_abs
   MAGPIE_REPO=<repo> nohup $MAGPIE_DATA/_venv_gpu/bin/python \
       subject_park1.py -j 8 --raw $MAGPIE_DATA/field0925 \
       --cache <repo>/field/field0925/cache.json \
       --out field0925_subject_f7.csv > subject_field0925_f7.log 2>&1 &
   ```
   About 3700 frames, roughly 15 min.
3. **Migrate the caches** (stop the viewer first by PID; it rewrites `field/_viewer/cache.json`). `migrate_cache_f7.py` now also updates f7 rows in place:
   ```
   cd <repo>
   python3 analysis-scripts/park1-work/focus_abs/migrate_cache_f7.py --csv $MAGPIE_RAWS/park1-work/focus_abs/park1_subject_f7.csv field/park1/cache.json
   python3 analysis-scripts/park1-work/focus_abs/migrate_cache_f7.py --raw $MAGPIE_DATA/field0925 \
       --csv $MAGPIE_RAWS/park1-work/focus_abs/field0925_subject_f7.csv field/field0925/cache.json
   ```
   The `*_pre_f7.json` backups already exist and are not overwritten; they hold the pre-f7 state.
4. **Restart the viewer**:
   ```
   cd <repo> && nohup python3 af_viewer.py $MAGPIE_BATCHES/rate_fa4 \
       $MAGPIE_RAWS/park1 $MAGPIE_DATA/field0925 \
       --port 8052 --host 0.0.0.0 > field/_viewer/server8052.log 2>&1 &
   ```
   The `rate_fa4` root can be dropped once the user no longer needs the copy folder.
5. **Rerun `refit.py`** with the new subject CSVs instead of recomputing (see "Refit inputs" below), and update the validation tables in `docs/viewer/FOCUS-MODEL.md` if the numbers move.

## Open model questions (analysis done, not acted on)

From `focus_acc/thr.py` on the 242 rated frames (leave-one-burst-out `p_bird`):

- **Pass threshold.** Lowering the pass line below 0.5 does not help: accuracy 0.818 at 0.50, 0.814 at 0.45, 0.806 at 0.40, 0.798 at 0.55. Choosing the threshold inside each fold (nested) gives 0.810 with a median choice of 0.51. Keep 0.5.
- **"Wrong part" label near the line.** Frames with a sharp/likely box and `p_bird` < 0.5 are labelled *wrongpart*. Of those with 0.3 ≤ p < 0.5, the user rated 3 sharp, 3 slightly soft, 1 wrong part; below 0.3: 13 wrong part, 6 slight, 3 sharp, 3 motion, 2 soft. Relabelling 0.3–0.5 as *unsure* would make the label honest without changing pass/fail or accuracy (both bands are non-pass). Not implemented; it is a one-line change in `focus_abs.classify` plus a `MODEL_V` bump.
- **No-bird cap.** In the 31-frame check, 3 capped frames were real no-bird frames and 3 were sharp birds the detector missed (park1 R52_0732, field0925 R52_4757 and R52_6742). Worth checking why the detector missed those three: confidence threshold, search window around the AF box, or the 640 px input size.
- **Known weak spots** (unchanged): dark crows at high ISO read soft; slightly soft vs sharp is not separable with the current measures; a crisp outline with a soft head passes (probably needs a head-region measure); field0925 at ISO 5000–12800 passes only about half, unknown whether real softness or noise.

## The 31-frame check

The user rated 31 frames where fa4 was least certain. They were copied (never moved) to `$MAGPIE_BATCHES/rate_fa4/`; `rate_fa4_map.csv` next to that folder maps each copy to its original. The ratings in `field/_viewer/ratings_user.csv` carry the copy paths; `focus_acc/ratings_mapped.csv` is the same file with those rows remapped to the original paths and their feature snapshots cleared, which is what `refit.py` needs. Result: 18 sharp, 7 slightly soft, 6 no bird; details in `docs/viewer/FOCUS-MODEL.md` ("fa4b refit and the 31-frame check").

## Refit inputs (first SSD, `r52/focus_acc/`)

- `ratings_mapped.csv`: the ratings with the copy paths remapped (regenerate after new ratings: replace copy paths using `rate_fa4_map.csv`, clear `fa_*`/`band`/`iso` on those rows).
- `cache_both.json`: park1 + field0925 caches merged, for `--cache` (refit fills snapshots and bursts from it; it only takes one file).
- `rated_subject.csv`: fa4 subject features for the 249 rated frames (computed with the ncnn backend), for `--subject`.
- `refit.txt` / `refit2.txt`: refit output before and after pasting the fa4b coefficients. `thr.py`: the threshold and wrongpart analysis above.

```
cd <repo>
F=$MAGPIE_DATA/focus_acc
python3 analysis-scripts/focus_abs/refit.py --ratings $F/ratings_mapped.csv --cache $F/cache_both.json --subject $F/rated_subject.csv
```

Frames not in `--subject` are computed from the raws when refit runs under `_venv_gpu` (about 2 s per frame).

## Deferred

- Pillow fallback in `frame.analyse` for machines without libjpeg-turbo (INSTALL §3 says turbojpeg is required for analysis).
- Windows and NVIDIA untested for the ncnn backend and the native kernels (both have fallbacks; the shared GPU session is disabled on Windows because multiprocessing has no AF_UNIX listener there).
- Optional cleanup on the first SSD (needs the user's OK): `subject_ctx/migtest`, `gpu_backend/`, `subject_perf/` scratch folders.

## Standing rules (see also the memory files)

Raws are read-only and never renamed or moved; new raws go to the second SSD (`$MAGPIE_BATCHES`), venvs, models, caches and scratch stay on the first. No CR3s in `/home`. No scipy or sklearn. Kill processes by PID, never `pkill -f`. Agent ratings are never human ground truth; the user's viewer ratings are. Frames are keyed by full path (Canon names repeat across cards). The tools stay cross-platform. `core/` stays standalone.
