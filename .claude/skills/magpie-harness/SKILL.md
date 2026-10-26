---
name: magpie-harness
description: Use for any Magpie measurement, debugging or validation chore - scoring frames and seeing why (image score validator), comparing two code trees frame by frame, the owner ground-truth checks (pair agreement with the Order Stability table, top-5 flips, eye / card / N level checks, diagnostic cases, level shares), EXIF and maker-note extraction, burst and focus-stack finding, crop and comparison sheets through the runtime decode, blind owner picksheets, scratch viewers with headless-Chrome screenshots. Five scripts that replace the thousands of one-off debug scripts; used by the magpie-change, checkpoint and image-debug skills.
---

# Magpie harness

Use these five scripts instead of writing a new throwaway script. They generalise about 4,200 one-off scripts, surveyed on 2026-10-26 (`<data>/harness-inventory/`). Each one imports the runtime from the tree you name with `--tree`: main, a worktree or an old commit. So a number is always measured with the code under test. Nothing is reimplemented. Decoding, metadata, scoring and validation all call `field/`, `analysis-scripts/pairval/validate.py` and `analysis-scripts/levelcheck`.

Scripts: `.claude/skills/magpie-harness/scripts/` (below: `$H`). Run them with `$MAGPIE_PY` after `source ../magpie-data/agent-env.sh`. The scripts also load that file themselves when variables are missing. `<data>` is the magpie-data folder. Outputs go to `<data>/...`, never to `/tmp` (it is RAM) and never into the repository.

## Targets (all scripts)

| Target | Meaning |
|---|---|
| `FILE.CR3` / `FILE.CR3@x0,y0,x1,y1` | one frame, on the camera AF box or a box in JPEG px |
| `FOLDER` | every CR3 in it |
| `preset:diag` `preset:eye` `preset:card` `preset:n` | the owner-graded sets with the owner's boxes (levelcheck manifests) |
| `preset:diag-all` `bif` `card2` `card2-70200` `card3` `nplain` `eyebursts` `eyes-all` `f100` `f300` | whole test folders under `$MAGPIE_RAWS/testsets` |
| `list:FILE.json` | a saved target list |

A missing file is an error, never a skip. Never resolve `R52_xxxx` by bare name across cards; the names repeat. Use `mh_frames.py find NAME --root DIR`.

## The five scripts

| Script | Use it for | Example |
|---|---|---|
| `mh_score.py` | **Image score validator.** S, level, state, u, u_lim, u2, ue and the readings per frame (`read_frame` + `merged.explain`), plus level shares. `compare` scores with two trees and lists the frames that moved, sorted by \|dS\|. | `$MAGPIE_PY $H/mh_score.py compare preset:diag preset:eye --base <main> --tree <worktree>` |
| `mh_truth.py` | **Ground truth.** `pairs` (validate.py, H/C/P, Order Stability table, rows with a paired CI below 0), `flips`, `levels` (eye/card/diag/n), `diag` (the diagnostic cases), `shares` (six rated shoots), and `gate`, which runs all of them for base vs new into one `summary.md`. | `$MAGPIE_PY $H/mh_truth.py gate --base <main> --tree <worktree> --out <data>/<topic>/gate [--shares]` |
| `mh_frames.py` | **EXIF and frames.** `exif` (time, ISO, shutter, f-number, focal length, lens, body, focus distance, AF mode, AF box in JPEG and sensor px); `tags FILE --grep` (every maker-note field); `bursts` (`burst.group`); `stacks` (find_stacks.py); `find`; `preset`. | `$MAGPIE_PY $H/mh_frames.py exif preset:diag` |
| `mh_view.py` | **Image comparisons.** `crops` (scoring / display / jpeg arms at 100 % plus a zoom); `compare` (same image coordinates in every panel, best-energy window, optional shared gain, S labels); `strip` (burst); `blind` (owner picksheet, names only, seeded shuffle, `key.json` kept apart); `index` (HTML page). | `$MAGPIE_PY $H/mh_view.py compare A.CR3 B.CR3 --src shared --score --out <data>/x/ab.png` |
| `mh_viewer.py` | **Scratch viewers.** `start` (taskset 0-3, scratch state, `--owner agent`); `wait` (pass 1, box pass and Burst Registration done; Traceback count); `rows`; `api`; `shot` (headless Chrome, keys, eval, 1920x1080); `stop` (the viewer and its workers, by PID); `list`; `grading` (a folder of symlinks for the owner). | `start <folder> --port 8102` → `wait` → `shot --hash '#d=<folder>&f=<file>' --out x.png` → `stop --port 8102` |

## Rules the scripts enforce, and you still own

- **Recompute, never reuse.** `mh_truth.py pairs` refuses an output folder that already holds a `scores.json`, unless you pass `--reuse` and the run manifest matches. The reason: `pairscore.version()` carries no library tag, so a reused folder would hide a sharplib change. Every result prints its run manifest: tree, git revision, version constants, the library actually loaded, and the level switches.
- **Rank and level are separate tests.** A change to S, the limit or the bands needs `levels` and `diag` as well as `pairs`. `mh_score.py compare` shows one frame whose value moved. If nothing moved, the test may be blind to the change: say so.
- **The diagnostic cases are acceptance checks.** Never set or sweep a constant to make a case pass. Case 8 is the owner's pair 0031/0032; it fails on S today (known).
- **Labels.** Pairs, eye / card / N grades and the diagnostic cases are owner labels. Shares, `blind` sheets and everything else are agent measurements; say which in every report.
- **Ports.** 8052-8054 and 8060-8061 are refused. Agents use 8101-8119. 8120/8121 need `--owner-facing`, and only when the owner asked for a grading viewer. At most two agent viewers at once, and stop them when you are done.
- **Raws are read only.** `grading` makes symbolic links and never copies. N-set frames that were offloaded resolve through `$MAGPIE_OFFLOAD` (levelcheck `--alt-root`) when that drive is mounted.

## Run times (2026-10-26, merged32)

| Run | Time |
|---|---|
| `pairs`, one tree | about 6 min on 8 cores |
| `levels` | under a minute |
| `diag` | a few minutes |
| `shares`, one tree | about 5-7 min (af_field over six shoots, 8 cores) |
| `gate` without `--shares` | about 20 min |
| `mh_score.py`, per frame | about 0.5 s per worker |

Run anything over a minute in background Bash with a timeout; only the numbers come back.

## When something is missing

Add a subcommand to the matching script, built on the runtime function the survey names (`<data>/harness-inventory/{A-images,B-frames,C-scoring,D-viewer}.md`), instead of a new throwaway. Keep the rule that every result carries its run manifest and its label source.
