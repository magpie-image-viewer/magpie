# Tools: what each script does

All screen-test tools live in `core/`. They are standalone:
- none imports `field/`, `af_field.py` or the viewer;
- each runs from any working directory as `python3 core/<tool>.py`;
- each prints its usage with `-h`.

The analysis tools read only `af_bird.py` CSV output, so a re-analysis needs neither the raws nor exiftool. Installation is in `../INSTALL.md`.

`analysis-scripts/` holds the original one-off scripts of every report, kept unchanged as the record. The tools below marked "promoted" are cleaned, parameterised versions of those scripts. They were checked to print the same numbers as the originals (details below and in [RUNBOOK-TS-AD.md](RUNBOOK-TS-AD.md)).

## Overview

| Tool | Input | Output | Needs | Use for |
|---|---|---|---|---|
| `af_bird.py` | CR3 or JPG folders | `*_frames.csv`, summary, timeline, cache | exiftool, numpy, Pillow, matplotlib | Decoding every batch (always the first step) |
| `af_compare.py` | `*_frames.csv` | report on stdout | numpy | `bird-sim.html` takeoffs: loss, lag, freezing, focus, twigs, per setting |
| `af_sim2.py` | `*_frames.csv` | report on stdout | numpy | `bird-sim2.html` erratic and hold pages, per series |
| `af_depth.py` (promoted) | `*_frames.csv` | report, optional per-takeoff CSV | numpy | Per-takeoff depth metrics and stratified contrasts (batch 13 style) |
| `af_stall.py` (promoted) | one `*_frames.csv` | report, optional per-takeoff CSV | numpy | Depth-stall rate between two settings, block-aware (batch 14 style, A/D) |
| `af_twig.py` (promoted) | one `*_frames.csv` | report, optional per-takeoff CSV | numpy, pandas | Twig-crossing hold between two settings (batch 15 style, TS) |
| `af_reversal.py` (promoted) | `*_frames.csv` (+ lens CSVs) | report | numpy, pandas | Focus lag after near-side depth reversals (F24, A/D) |
| `lens_fd.py` (new) | CR3 or JPG | lens CSV | exiftool | Lens focus distance per still (tag 0x4058) for `af_reversal.py --metric lens` |
| `af_stats.py` (library) | – | – | numpy | Shared statistics, no scipy |
| `evf_analyze.py` | phone slow-motion clip | report and plots | ffmpeg, numpy, matplotlib | EVF refresh and exposure study |
| `anchor_rate.py` | crop folder | ratings CSV, web page | `viewer/anchor.html` | The user's own blind anchor ratings |

## `af_bird.py`: decode a batch

```
python3 core/af_bird.py DIR_OR_FILE... [--out PREFIX] [--from R52_1400] [--to R52_1500] [-j N] [--jpg] [--screen-mm 597]
```

**What it does, per still:**
- reads the CR3 header and the embedded full-size JPEG directly;
- reads the maker notes with one persistent `exiftool -stay_open` per worker;
- finds the screen from the corner markers and decodes the barcode;
- measures the focus strip;
- computes the depth geometry.

**Then, per batch:**
- resolves ambiguous decodes from neighbouring stills;
- groups stills into takeoffs;
- refines the flight paths;
- computes box lag and focus lag;
- marks frozen boxes.

The columns are described in [DATA.md](DATA.md).

**Options**
- `--from/--to` select by file stem.
- `-j` sets the worker processes (default: all CPUs; on Windows capped at 61).
- `--jpg` reads the JPGs of a RAW + JPEG folder.
- `--screen-mm` sets the visible screen width.
- The optional `simplejpeg` package makes decoding about 15 % faster with pixel-identical output. `AF_BIRD_DECODER=pil` forces Pillow.

**Speed**
- 200 CR3s took 7.6–8.5 s at `-j 16` with Pillow, against 56.8 s for the old version (`../../notes/AF-SPEEDUP.md`).
- In the independence test for this documentation, 134 batch 14 CR3s took 7.3 s and 57 batch 15 JPGs 2.9 s at `-j 16`.

**Shared cache.** The cache (`PREFIX_cache.json`) makes re-runs incremental. Use a separate `--out` prefix for a subset decode so that it does not touch the batch's stored files.

## `af_compare.py` and `af_sim2.py`: settings reports

```
python3 core/af_compare.py PREFIX_frames.csv [MORE...] [--from R52_4860] [--to R52_6525] [--scene3] [--depth] [--twig-occl 0.4]
python3 core/af_sim2.py DIR/bird_frames.csv [MORE...] [--from R52_0001] [--to R52_9999]
```

- `af_compare.py`: per-takeoff first loss, box lag, freezing, fitted speed, second-bird captures and, on depth pages, first soft still, in-focus share and focus lag. For twigs it reports hold per crossing. Series means balance the five takeoff types.
- `af_sim2.py`: on-bird share, first loss, freezing, box lag, in-focus share, depth lag along travel, reversal recovery and hover focus for erratic pages. For hold pages it gives perched focus and takeoff metrics by hold time.
- Both group stills by the full settings string and print bootstrap CIs.

## `af_depth.py`: depth metrics and stratified contrasts

```
python3 core/af_depth.py CSV... [--by AFAccelDecelTracking] [--arms -2,0,2] [--epochs HH:MM:SS,...] [--fnum 1.4] [--seed 13] [--boot 2000] [--csv OUT] [--no-stops]
```

**Metrics.** One record per takeoff:
- box-on share, first loss, freezing, box lag;
- in-focus shares, mean |error|;
- signed error along travel by speed band and for accelerating and decelerating stretches;
- fitted lag and gain of focus against head and box;
- reversal recovery, hover error, stop events.

**Contrasts.** Differences of per-takeoff means stratified by flight type, with an unconditional bootstrap CI and a within-type permutation p. Optional sections stratify by type × epoch (`--epochs`) or restrict to one f-number (`--fnum`).

- Promoted from `analysis-scripts/opus13/lib.py` and `a13.py` (`../../notes/AF-BATCH13-ANALYSIS.md`).
- Reproduction: `af_depth.py cr3/batch13/bird_frames.csv --epochs 00:56:45,00:59:30 --fnum 1.4` prints all 116 data lines of `analysis-scripts/opus13/a13.txt` with identical numbers. Only some labels differ.

## `af_stall.py`: stall rate (A/D)

```
python3 core/af_stall.py CSV [--by AFAccelDecelTracking] [--arms -2,2] [--block 5] [--merge 47:45] [--exclude 11] [--seed 14] [--csv OUT]
```

**Labels.** Stall labels per takeoff under the pre-registered rule P and seven variants (see `METHOD.md` §4).

**Tests** for each variant:
- Wilson CIs, Newcombe and bootstrap CIs of the risk difference;
- Fisher's exact test;
- with `--block N`: exact and session-stratified block permutations, takeoff permutations within path repeat, block pair and time tercile, an MH risk difference by path, and a sign-flip test over paths.

It also prints the fit of the EXIF bracket against the strip, the quality-control sensitivity run (`S_qc`), splits by session and time half, a per-block table and the list of stalls.

- Promoted from `analysis-scripts/val13/met.py`, `opus14/lib14.py`, `stall14.py`, `primary14.py` (`../../notes/AF-BATCH14-ANALYSIS.md`).
- Reproduction: the batch 14 command prints the numbers of `analysis-scripts/opus14/primary14.txt` exactly. The MDE simulation at the end of that file is not included.

## `af_twig.py`: twig hold (TS)

```
python3 core/af_twig.py CSV [--by AFTrackingSensitivity] [--arms -2,2] [--warmup 4] [--thr 0] [--on strict|loose] [--boot 20000] [--seed 15] [--power] [--list] [--csv OUT]
```

**Primary.** The first eligible twig crossing per takeoff, held or not, after the warm-up flights.

**Tests**
- Exact conditional test stratified by flight type.
- Conditional MLE and exact CI of the common odds ratio.
- MH risk difference with the Sato CI.
- A stratified bootstrap.
- `--power` simulates the power of the test at the observed n.

**Robustness.** `--on loose` uses the `af_compare.py` box rule; `--thr` changes the occlusion threshold.

- Promoted from `analysis-scripts/an15/lib15.py` and `primary15.py` (`../../notes/AF-BATCH15-ANALYSIS.md`).
- Reproduction: identical numbers to `analysis-scripts/an15/primary15.txt`, including power and listing.

## `af_reversal.py`: lag after near-side reversals (A/D, F24)

```
python3 core/af_reversal.py CSV... [--metric strip|lens] [--lens LENS_CSV...] [--accept-edge] [--by AFAccelDecelTracking] [--prom 40] [--win 300] [--seed N]
```

**Events.** Turn events come from local extremes of head depth. Per takeoff the tool averages the focus − head error from 100 to 400 ms after near-side turns: from the strip, or from the lens tag shifted by the best-fitting lag. The difference between arms gets a bootstrap CI.

**Options**
- Pass one lens CSV per input CSV, in the same order.
- Use `--accept-edge` with CSVs decoded after the strip near-end fix.

- Promoted from `analysis-scripts/review-fresh/rev.py`, `fb.py`/`fb_edgefix.py` and `lensrev.py`.
- Reproduction: identical to the originals for the batch 14 strip, the edge-fixed batches 13 and 11, and the lens trace of batches 14, 13 and 11 (numbers in [RESULTS.md](RESULTS.md) §2).

## `lens_fd.py`: lens focus distance per still

```
python3 core/lens_fd.py DIR_OR_FILE... --out lens.csv [--from R52_1000] [--to R52_1999] [-j 8]
```

- Reads tag 0x4058 word 1 as float32 (mm), with the `FocusDistanceLower/Upper` bracket as fallback.
- Runs parallel exiftool processes with `-fast` and a UTF-8 argument file.
- Uses the same decoding as `field/meta.py` without importing it.
- Reproduction: on 404 batch 14 CR3s (R52_8297–8700), `fd_mm`, `fd_src`, `fd_lo` and `fd_hi` are identical to `analysis-scripts/field/val/batch14/frames.csv`, in 4.3 s.

## `af_stats.py`: statistics library

Pure numpy and standard library; no scipy.

**Functions**
- `wilson`, `newcombe`, `fisher_exact`;
- `exact_strat`, `exact_or_ci`, `mh_rd`, `strat_boot_rd`;
- `holm`, `bootm`;
- `strat_diff`, `strat_perm`, `strat_diff_arr`, `perm_strat`.

Every resampler takes an explicit `numpy.random.Generator`. The tools call them in the order of the original scripts, so a report's seed reproduces its intervals and p-values.

## `evf_analyze.py` and `anchor_rate.py`

**`evf_analyze.py CLIP [--n 48] [--fps 240] [--laptop-hz 240] [--af-roi …] [--af-icon …] [--burst-roi …] [--out PREFIX] [--reuse] [--geom-only]`**
- Measures EVF update steps and preview integration from a phone slow-motion clip of `test-pages/evf-clock.html`.
- Needs `ffmpeg` on PATH.
- No per-clip command lines of the 2026-09-23 study were recorded (`../../notes/FINDINGS.md`).

**`anchor_rate.py ITEMS_DIR RATINGS_CSV [--port 8053] [--host 0.0.0.0]`**
- Serves a blind rating page (`viewer/anchor.html`) for the user's own sharpness ratings.
- The default host exposes the page to the LAN. Use `--host 127.0.0.1` to keep it local.

## Cross-platform status

- `af_bird.py` and `lens_fd.py` use only portable calls:
  - `os.pread` and `posix_fadvise` only where they exist;
  - binary file mode;
  - UTF-8 file names passed to exiftool on Windows;
  - CR LF tolerated in exiftool output;
  - worker pool capped at 61 on Windows.
- `af_bird.py`, `af_sim2.py`, `af_compare.py`, `lens_fd.py` and the promoted tools open text files as UTF-8. `evf_analyze.py` and `anchor_rate.py` still use the platform default encoding.
- On Linux the behaviour is byte-identical to before. The `pread` fallback was checked by removing `os.pread` and `os.posix_fadvise` at run time: `read_cr3` gave identical bytes on 3 files.
- **None of this has been tested on Windows yet.** `evf_analyze.py` and `anchor_rate.py` have not been reviewed for Windows at all.
