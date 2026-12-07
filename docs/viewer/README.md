# Magpie viewer

`af_viewer.py` is a browser-based CR3 viewer in the style of FastStone Image Viewer, built for Canon EOS R5 Mark II bird photography. It shows each frame with the camera's own autofocus data drawn over it and rates focus in the AF box. You start it on the command line and open the printed URL in any browser.

![Library: folder tree, preview, burst headers and the thumbnail grid](img/browse-grid.png)

What it does:

- **Browse and view.** A folder tree and a thumbnail grid (the Library) and a full-window viewer with zoom up to 8x (the Image view). Thumbnails and previews come from the preview JPEG embedded in the CR3, so browsing a folder of 45 MP raws is fast. Raw files are only read, never written.
- **Canon AF overlay.** The AF box the camera used (subject box, head/eye box, or the in-focus points when it had no subject), decoded from the maker notes. A panel lists the AF settings, the box behaviour (frozen, jumps, size, speed), the focus distance at exposure, the exposure, and the burst.
- **Absolute focus rating.** Each frame with a subject box gets `p_sharp`, the probability that the bird in the box is sharp, and a level: *sharp*, *likely*, *soft*, *very soft* (or *unsure* when the frame errored, *lost* or *no data*). The model (`field/focus_abs.py`) was fitted on the user's own blind ratings. It needs no burst reference, so a single frame can be judged.
- **Progressive analysis.** A folder is usable at once. A fast box-only pass streams levels, the AF overlay and bursts in file order (first results after about 3 s), then a background pass runs the subject detector from the frame you are looking at and upgrades levels in place. Two progress bars show both passes.
- **Best of each burst.** Frames are grouped into bursts. The frame with the highest `p_sharp` in each burst gets a ★ (ranks 2 and 3 get a ☆), and the burst header links to it.
- **Feedback ratings.** Keys 1 to 7 record your own verdict for a frame: three blur grades by size at 100 % (Sharp, Slight, Soft; an earlier Very soft grade still shows), shown on a sharp frame of the shoot in the blur-scale panel (R), and three categories (Motion, Wrong part in focus, No subject). The ratings go to a CSV file that `analysis-scripts/focus_abs/refit.py` uses to check and refit the model.
- **Filmstrip.** In the Image view, a strip along the bottom shows every frame with a focus bar (level colour) and a blur bar (level colour), each with a small icon, grouped by burst, with an optional focus-distance trace.
- **C C culling.** Press C to pick a folder, and C again to copy the frame there. It only copies: never a move, never an overwrite.

## Reading order

1. [USER-GUIDE.md](USER-GUIDE.md): how to start the viewer and use it, what every panel row means, the levels, rating and culling.
2. [KEYS.md](KEYS.md): the complete keyboard and mouse reference.
3. [FOCUS-MODEL.md](FOCUS-MODEL.md): how `p_sharp` and the levels are computed, how the model was fitted and refitted, and its known limits.
4. [ARCHITECTURE.md](ARCHITECTURE.md): server and page structure, the per-frame pipeline, the cache, the files the viewer writes, the HTTP API, security and cross-platform notes.
5. [DEVELOPMENT.md](DEVELOPMENT.md): version bumps, adding a column, and how to test without touching real data.
6. [ALGORITHMS.md](ALGORITHMS.md): the algorithm map. Every algorithm under a two-word name, what feeds into what, and the settings, flags and fallbacks that switch each one.

The rules for people and agents are in [../RULES.md](../RULES.md), and where the project stands today (versions, data sets, what is off, what is open) is in [../STATUS.md](../STATUS.md). Per-algorithm strengths and weaknesses by ISO band and content type: [../sharpness_algorithms/README.md](../sharpness_algorithms/README.md).

Installation (Python packages, exiftool, libjpeg-turbo) is in [../INSTALL.md](../INSTALL.md). How the viewer handles CR3 files from Canon bodies other than the R5 Mark II (HDR PQ files, bodies without AF data) is in [../CR3-COMPATIBILITY.md](../CR3-COMPATIBILITY.md). The history of how the viewer was built, with superseded designs, is in [../VIEWER-HANDOFF.md](../../notes/VIEWER-HANDOFF.md). Where that history and these pages disagree, these pages follow the code.

## Quick start

```sh
python3 launch.py /path/to/cr3s
```

`launch.py` picks or creates the Python environment, builds the compiled backends, checks the subject detector and starts the viewer in its best mode. `./viewer.sh start` does the same and keeps the viewer in the background (`./viewer.sh stop`, `./viewer.sh status`, `./viewer.sh log`); options for `af_viewer.py` go after `--`, for example `./viewer.sh start -- --det-mode exact`.

Then open `http://127.0.0.1:8052/`. Without a Python that has the detector (onnxruntime, optionally ncnn), the viewer runs without the detector pass. See [USER-GUIDE.md](USER-GUIDE.md#starting-the-viewer) for every option.

## Related files

| Path | Role |
|---|---|
| `af_viewer.py` | Server: HTTP API, analysis store, ratings, culling. |
| `viewer/index.html` | The whole page: HTML, CSS and JavaScript in one file. |
| `af_field.py` | Field-shoot CLI. The viewer uses its worker functions (`_work`, `_init_box`, `subject_work`), the detector helpers (`det_open`, `det_geometry`, `DET_MODES`) and its `CACHE_V`. |
| `field/subject.py`, `field/det_backend.py` | Subject detector (YOLO11m-seg) and its ncnn GPU backend, including the shared-session server. |
| `field/frame.py` | Per-frame analysis: metadata, AF boxes, sharpness measures in the box. |
| `field/burst.py` | Burst grouping, box behaviour, focus distance, per-frame level. |
| `field/focus_abs.py` | The absolute focus model (`p_sharp`, levels, wrong-part rule). |
| `field/sessionlog.py` | The Session log: one JSON-lines file per viewer process in `<state-dir>/logs/` (server events, the page's records via `POST /api/sessionlog`, `GET /api/sessionlog`, `GET /api/sessionlogs`), shown by `viewer/log.html`. See the user guide, Session log. |
| `field/debugpack.py` | The Debug package of one frame (`GET /api/debug/package`): a zip with the readings, the target and the CR3, to replay the frame offline. |
| `field/submeasure.py` | ctypes binding to the C++ Subject Measure kernels of sharplib (tile values, outline points, mask packing); `MAGPIE_SUBMEASURE=0` runs the numpy path. |
| `field/cpus.py`, `field/fitutil.py` | Usable CPU count for worker pools; least-squares helpers that cannot kill the process. |
| `field/viewer_registry.py` | Registry of running viewers (one JSON file per process), read by `tools/viewers.py`. |
| `field/report.py` | The outputs of `af_field.py`: summary text, timeline plots, contact sheets. |
| `field/sharp.py`, `field/meta.py`, `field/tjdec.py` | Edge steepness, exiftool metadata, libjpeg-turbo decoding. |
| `analysis-scripts/focus_abs/refit.py` | Checks and refits the model on the viewer ratings. |
| `field/_viewer/` | Files the viewer writes: cache, detector journal, ratings, cull log, config. |
| `analysis-scripts/viewer/` | `make_testsel.py` (a small representative frame selection for tests) and `compare_det_modes.py` (level changes and accuracy of detector modes). |

`viewer/anchor.html` is a separate page for the anchor rating rounds. It is served by `core/anchor_rate.py`, not by `af_viewer.py`.
