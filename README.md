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
| `field/` | Field-analysis package: `frame.py`, `burst.py`, `focus_abs.py`, `sharp.py`, `meta.py`, `tjdec.py`, `report.py`. |
| `viewer/` | Viewer page (`index.html`) and the anchor-rating page (`anchor.html`). |
| `test-pages/` | Pages the camera shoots on the monitor: `bird-sim2.html`, `bird-sim.html`, `evf-clock.html`, `af-target.html`. |
| `docs/` | Findings, validations and handoffs. Start with `docs/HANDOFF.md` (research) and [docs/viewer/README.md](docs/viewer/README.md) (viewer). |
| `analysis-scripts/` | One-off research scripts, kept as a record. Outputs (images, CSVs, pickles) are not tracked; text results are. `analysis-scripts/park1-work/` holds copies of the scripts from `$R52_RAWS/park1-work/`, which stays the working copy next to its data. |
| `.claude/` | Project agents and the CR3-analysis skill. |

Library modules are imported as `from core import af_bird` and `from field import ...` with the repo root on `sys.path`.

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
