# Point Tracker removed (2026-10-06)

User decision, verbatim: "Nevermind, cancel everything, the accuracy is still very poor. Remove the model download, remove the nanotrack as well, disable downloading, leave only YOLO."

## What was removed from the runtime

The Point Tracker came in with b26b8b4 (merge ab67d93) and was sped up in 3d53a08 and 5b74b0d (merge 02c8794). The runtime parts of those commits are undone:

- `field/pointtrack.py` and `tools/xfeat_onnx.py` are deleted.
- `field/track.py`: the `point` tracker, `_add_points`, the `pt`, `prvw` and `chain` parameters and the `pointtrack.available()` filter are gone. `TRACKERS` is `('combined', 'classic', 'crawl')` again. `VERSION` is `t11`, so a stored selection made with the Point Tracker is measured again from its stored boxes (the old point fields are ignored).
- `field/engines.py`: the Point Tracker entry and its note. Automatic picks the Detector Tracker again.
- `af_viewer.py`: the point handling of `/api/track`, the point fields of the rows, the Point Tracker reasons. `/api/track` with `tracker: point` answers 400. A stored selection whose tracker is no longer known is measured again with the default tracker.
- `launch.py`: the XFeat download is gone. The only model that `launch.py` fetches is the YOLO11 export (`export_models`, asked y/N, or `--get-models`).
- `requirements-viewer.txt`: `onnx` is dropped. `NOTICE`: the XFeat section is dropped.
- `viewer/index.html`: the Point Tracker entries, labels, dots, Settings text and help rows. A stored `point` choice falls back to Automatic.
- Docs: `ALGORITHMS.md`, `ARCHITECTURE.md`, `USER-GUIDE.md`, `KEYS.md`, `INSTALL.md`.

The NanoTrack code had already been removed before this change; nothing of it is left.

## What stays

- The sharplib `sharp_ptrack_*` exports stay in the sharplib repository, unused. sharplib was not touched.
- The research record: `analysis-scripts/track/` (`point_eval*.py`, `bt_*.py`, `tapir_*`, `label_points.py`, `bt_f_parity.py`) and the notes `2026-10-05-point-track-spike*.md`.
- The local XFeat model files are not in the repository; the orchestrator deletes them.

## Follow-up (2026-10-06)

- The user: "Delete the model, keep the code but mark it deprecated." The sharplib `sharp_ptrack_*` exports are marked deprecated in `include/sharp/ptrack.h` and `src/api_ptrack.cpp` (comments only, no ABI change). The unused `yolo11s-pose.onnx` was deleted from the local models folder.
