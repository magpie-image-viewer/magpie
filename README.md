# R5 II AF research tools

Tools for measuring Canon EOS R5 Mark II Servo AF behaviour: on-screen bird-simulation tests, field shoots, and a browser CR3 viewer with a Canon AF overlay, focus rating and culling.

## Documentation

- [docs/INSTALL.md](docs/INSTALL.md): installation on Linux and Windows (Python, requirements files, exiftool, libjpeg-turbo), running, troubleshooting.
- [docs/research/README.md](docs/research/README.md): the AF research: overview, method, results, data, tools and the runbook for new TS and A/D tests.
- [docs/viewer/README.md](docs/viewer/README.md): the AF viewer.

## Layout

| Path | What it holds |
|---|---|
| `af_viewer.py` | Browser CR3 viewer server (entry point). UI in `viewer/`. |
| `af_field.py` | Field-shoot analysis CLI (entry point); also used by the viewer for per-frame analysis. |
| `core/` | Screen-test library and CLIs: `af_bird.py` (CR3 decoding and screen ground truth), `af_compare.py`, `af_sim2.py`, the settings tests `af_depth.py`, `af_stall.py`, `af_twig.py`, `af_reversal.py`, `lens_fd.py` and `af_stats.py`, plus `evf_analyze.py` and `anchor_rate.py`. Standalone: no imports from `field/` or the viewer. |
| `field/` | Viewer and af_field runtime package: CR3 reading (`cr3.py`, `cr3compat.py`, `fastmeta.py`, `meta.py`), JPEG decode (`tjdec.py`), per-frame analysis (`frame.py`, `fastframe.py`, `sharp.py`, `fastsharp.py`, `focus_abs.py`, `fastbox.py`), box backends (`boxbackend.py`, `cppbox.py`, `cppmodel.py`, `native/`), subject detector (`subject.py`, `det_backend.py`), bursts (`burst.py`), rating scale (`blurscale.py`), `report.py`. Only code the viewer or af_field runs lives here. |
| `tools/` | Setup and maintenance tools, not imported at runtime: `det_export_ncnn.py` (makes the ncnn detector model files), `check_imports.py` (the separation check below). |
| `viewer/` | Viewer page (`index.html`) and the anchor-rating page (`anchor.html`). |
| `test-pages/` | Pages the camera shoots on the monitor: `bird-sim2.html`, `bird-sim.html`, `evf-clock.html`, `af-target.html`. |
| `docs/` | Findings, validations and handoffs. Start with `docs/HANDOFF.md` (research) and [docs/viewer/README.md](docs/viewer/README.md) (viewer). |
| `analysis-scripts/` | Research, testing and reproducer scripts, kept as a record. `analysis-scripts/fieldlib/` holds the research modules other scripts import (`sharp2.py`, the edge-width measure; `validate_screen.py`, the screen validation of af_field). Outputs (images, CSVs, pickles) are not tracked; text results are. `analysis-scripts/park1-work/` holds copies of the scripts from `$R52_RAWS/park1-work/`, which stays the working copy next to its data. |
| `.claude/` | Project agents and the CR3-analysis skill. |

Library modules are imported as `from core import af_bird` and `from field import ...` with the repo root on `sys.path`. Research scripts add `analysis-scripts/fieldlib` to `sys.path` as well and import `sharp2` or `validate_screen` from there.

### Runtime and research separation

- **Runtime:** `af_viewer.py`, `af_field.py`, `field/` and `viewer/`. This is everything the viewer and the field CLI load, and all of it ships with the viewer install (`requirements-viewer.txt`).
- **Research, testing and reproducers:** `core/` (the standalone screen-test toolchain), `analysis-scripts/` (including `fieldlib/`), `test-pages/`. These may import from `field/`, never the other way round.
- **Tools:** `tools/` holds setup and check scripts. The runtime does not import them.
- `python3 tools/check_imports.py` follows every import of `af_viewer.py` and `af_field.py` and fails when one resolves to `core/`, `analysis-scripts/` or `tools/`. Run it after adding an import to runtime code, or before moving a module into `field/`.

## Running

```
python3 af_viewer.py $R52_RAWS/park1 --port 8052 --host 0.0.0.0
python3 af_field.py DIR --out PREFIX
python3 core/af_bird.py DIR --out cr3/<batch>/bird
python3 analysis-scripts/focus_abs/refit.py
```

`--host 0.0.0.0` makes every file under the viewer roots readable from the LAN; use `127.0.0.1` to keep it local.

`--cull-root DIR` (once; it is saved in `field/_viewer/config.json`) sets the existing folder the viewer's C C copies go into, on a drive with space; see [docs/viewer/USER-GUIDE.md](docs/viewer/USER-GUIDE.md#culling-c-c-copy).

## Data (not tracked)

- Raws are only ever read, never renamed, moved or written.
- `cr3/`, `T*.mp4`, `field/park1/`, `field/gdrive0924/`, `field/validation/` stay in place and are ignored by git.
- Bulk data and backups live on the external SSD under `r52/`, because `/home` is nearly full.
- `field/_viewer/ratings_user.csv` (the user's own frame ratings from the viewer) is tracked; the viewer cache is not.
- Blind-rating keys are CSVs and must never be copied into the repo.
