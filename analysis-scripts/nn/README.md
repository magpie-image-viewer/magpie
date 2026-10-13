# NN sharpness experiment 1 (research, not runtime)

Design: `notes/2026-10-14-nn-sharpness-design.md` (architecture A: a small convolutional net on the green quincunx lattice,
trained on synthetic quincunx blur of sharp source windows, optional auxiliary loss on machine blur readings).

Three scripts, three jobs:

- `prep_sources.py` runs on the development machine (needs the repository and the RAW folder). It writes a **bundle**.
- `train.py` runs on any machine with torch. It needs only the bundle, no repository code and no RAWs.
- `eval.py` runs on the development machine (repository, RAWs, onnxruntime). It scores the human test sets.

Human ratings are never in the bundle and never in training. The auxiliary labels are machine readings (the Registered
Spectral Ratio blur reading of `field/pairs.py`), recorded as such in `manifest.json`.

## 1. Build the bundle (development machine)

```sh
source <magpie-data>/agent-env.sh
python analysis-scripts/nn/prep_sources.py --frames <af_field-out>/frames.csv --out <bundle> \
    --exclude <test-set-csv> [--exclude <another>] [--limit-bursts 20]
```

`--limit-bursts 20` is the quick sample. Bursts that have a frame in any `--exclude` table are left out entirely.
Copy the whole folder to the training machine, for example `tar -cf bundle.tar -C <parent> bundle` and untar there
(or `rsync -a`). It holds `manifest.json` and `src_*.npz` / `aux_*.npz` shards.

## 2. Train (any machine)

```sh
python -m venv nn-venv && . nn-venv/bin/activate          # Windows: nn-venv\Scripts\activate
pip install numpy torch onnx                              # CPU is enough for a smoke; for a GPU use the torch build of your platform
python train.py --smoke --out <out>                       # about 2 min on a CPU, needs no bundle
python train.py --bundle <bundle> --out <out>             # full run, resumes by itself when <out>/ckpt.pt exists
```

Run 2 (real defocus tiles, see `TRAINING-WINDOWS.md` section 6): `prep_run2.py` builds the package (`real_{train,val,test}.npz`,
`split.json`, `manifest.json`) from the focus-ladder labels and the DPRaw disparity; `python train.py --bundle <bundle> --real <package>
--init <run1 best.pt> --out <out>` mixes it with the synthetic pool (`--real-frac`, `--pair-share`, `--rank-weight`).

Useful options: `--device auto|cpu|cuda|mps`, `--threads N`, `--steps N` (default 20000), `--batch N` (tiles per step),
`--aux-weight W` (default 0.3, `0` turns the machine-label loss off), `--seed N`, `--val-every N`, `--save-every N`.
To resume after a stop, run the same command again. If the run is killed, nothing is lost beyond `--save-every` steps.

Copy back from `<out>`: `model.onnx` (what `eval.py` needs), `best.pt`, `ckpt.pt`, `log.csv`, `summary.json`.

## 3. Evaluate (development machine)

```sh
source <magpie-data>/agent-env.sh
python analysis-scripts/nn/eval.py --onnx <out>/model.onnx --out <eval-out> \
    [--g-table <854-table.csv>] [--n-table <near-miss-table.csv>] [--s1-csv <alias-meter frames.csv>]
```

Set P (Pair Rating) is read from the pair set, `frames_u.csv` and the picks file (defaults under `$MAGPIE_DATA`; see `--help`).
Sets G and N need a table with columns `path, burst, iso, grade, p, box_cx, box_cy, box_w, box_h` (`grade` is `sharp`,
`slight`, `soft` or `verysoft`; `p` is the merged11 probability; box in crop px). It prints the metrics, burst-bootstrap CIs and
the go / kill verdict of design section 5.5 and writes `eval.json`. `--limit N` runs the first N frames of each set (plumbing check).

## 4. Test tables, linear control (research aids)

- `build_tables.py` builds `G.csv` (854 set, human grades of the scratch study table) and `N.csv` (near-miss set, human `user_grade`)
  in the format above from an `af_field.py` run (`p` = `mg_p`, the merged11 probability; box = the AF box in embedded-JPEG px).
  `eval.py` reads `$MAGPIE_DATA/_scratch/nn-design/tables/G.csv` and `N.csv` by default and skips a table that does not exist.
- `linear_control.py fit` trains the linear control (8 radial bands of the G1 x G2s cross power and the G1 - G2s difference power per
  32 px tile, plus band coherence, ridge on the generator labels) to `linear.npz`; `eval.py --onnx linear.npz` scores it like the net.
  `linear_control.py gap` is gap check 1: known disc blur of 1.5 / 3 / 6 px on the P pair crops, readings must rise with the blur.
- `ladder.py` is the ladder scoreboard: every sharpness reading (merged11, Green Detail on the registered crop, the AF box
  and the pair crop, the Alias Meter A1, es_rel, the RAW readings of the af_field row, and with `--onnx` a network or the
  linear control read on the registered crop) ranked on how it orders each burst on the user's pair scale (set P, human
  picks), with burst-bootstrap CIs, per ISO band, and the purity / reach of the level cuts. Spec and first run:
  `notes/2026-10-15-registered-green-detail-spec.md` section 5.

