---
name: magpie-change
description: Use when magpie (the lead) writes a Magpie code change itself - a runtime fix, a model or level change, a viewer page change, a sharplib/crxfast change, or a research spike script - from the branch and worktree through the checks, the self-review and the merge. Replaces the retired sparrow agent. Covers version bumps, docs that must move with the code, the validation commands (pair agreement, level checks, diagnostic cases, smoke start) and the mistakes that past changes made.
---

# Magpie change (lead writes the code)

The lead writes the change, so nobody else reviews the diff before it ships. This skill makes up for that: it lists what to check and puts a second agent on the risky parts. Paths are relative to the magpie checkout. `<data>` is the bulk data folder beside it (`../magpie-data`).

## 0. Before writing any code

1. Read `docs/RULES.md` and the parts of `docs/STATUS.md` the change touches. Read `docs/viewer/DEVELOPMENT.md` for version constants and checks. Read `docs/viewer/ALGORITHMS.md` before algorithm work, `docs/viewer/FOCUS-MODEL.md` before model or level work, and `docs/viewer/ARCHITECTURE.md` before touching the request flow or caches.
2. Write down the scope in one line: what changes, and what must not change (for example "S and the level unchanged, display only"). Anything you notice outside that line goes in the report as a follow-up. Do not add it to the diff.
3. When the change implements an owner decision, quote the owner's words. They go in the commit message and the STATUS row.
4. Model and level changes: design first. Ask eagle for a design or a review when the physics or the statistics are new. eagle's prototypes live in `notes/eagle/proto/`. Port the prototype; do not re-derive it.

## 1. Branch and worktree

```sh
cd <magpie checkout>                        # create worktrees from here, not from magpie-data
git worktree add .claude/worktrees/<topic> -b <topic> main
source ../magpie-data/agent-env.sh          # MAGPIE_RAWS, MAGPIE_SHARPLIB, MAGPIE_MODELS, MAGPIE_PY, MAGPIE_ROOTS_*
```

- Python is `$MAGPIE_PY`, the main checkout's `.venv`. A worktree has no `.venv`, no `models/` and no library builds of its own. Without `MAGPIE_MODELS`, a worktree viewer silently loses the subject and part models.
- A sharplib or crxfast change goes in that repository's own worktree. Build it in `<data>/<topic>/build-<lib>`, point `MAGPIE_SHARPLIB` at that build for the tests, and rebuild the in-place `build/` only after the merge.
- Never edit the main checkout directly. Other sessions (Gemini, the owner) commit straight to main, so `git log` main before you merge.

## 2. Writing the code

- Match the surrounding code: long one-paragraph docstrings that state inputs and returns; module constants with a trailing comment that gives the unit; no type hints; numpy over loops; no new dependencies (no scipy, no scikit-learn).
- Each quantity has a named unit in a comment: Gaussian edge sigma, equal-disc diameter, log2 px, octaves, DN. Check every conversion numerically; for example, a disc of diameter D has edge sigma D/4.
- Constants in px scale with the body (pixel pitch). Camera and lens parameters come from EXIF, maker notes or the image, never from tables.
- One-shot rule: no term of S, the level or the rank may read other frames of the burst. Burst measures are advisories only.
- No fixed credits or bonuses. Lens, diffraction (past the DLA, from pitch and f-number) and noise are separate terms. Noise sets the 100 % ceiling; it is not a penalty.
- Every algorithm runs on the user's box or mask. A frame with no target stays unrated.
- Newer library exports are probed with `hasattr` and fall back cleanly, so an older ABI-4 build still starts. Never raise when an optional export is missing.
- Viewer page: every button's tip names its hotkey; loading text goes to the one activity area; blind mode hides scores; no vendored JS or CSS; rating pages fit the window. A new UI needs a concept view the owner picked before you build it.
- Analysis code goes in a script file run by path. Mark it as throwaway in its header when it is. Read data where it lives; never copy owner data.

## 3. Things that went wrong before (check each one)

| Past mistake | Check |
|---|---|
| A new stored column was missing from the `score_frames` whitelist, so the score read NaN and capped every frame (merged32 draft) | grep every new column name across `field/` and `af_field.py`; look at one frame's row in a scratch viewer |
| A new export raised `RuntimeError` when missing (cppbox `sharp_measure_tile`) | `hasattr` probe plus fallback |
| An absolute local path in a tracked doc | `git diff main... \| grep -n '/home/\|/run/media'` before every commit |
| `str.replace` in an edit script hit two lines (Case 6 loosened Case 2 as well) | after a scripted edit, `git diff` the file and count the hunks |
| Values moved without a version bump, so the owner saw stale caches | see section 4 |
| Leaked forkserver children after a scratch viewer | after stopping a viewer, `ps --ppid <pid>`; kill leftovers by PID |
| A relative `../../../.venv/bin/python` from a worktree (sys.prefix warnings) | always `$MAGPIE_PY` after sourcing agent-env.sh |
| A check read a frozen score file and saw no change | section 5: recompute from the RAWs, and show one frame whose value moved |

## 4. Version constants and docs (same commit)

- A change to values, bands, coefficients or features bumps the matching constant, and the commit message names the bump: `CACHE_V` (`af_field.py`), `MODEL_V` (`field/merged.py`, `field/cppmodel.py`, `field/focus_abs.py`, `field/subject.py`), `GATE_V` (`field/rawgate.py`), `SM_V`, `CAL_V`, track `VERSION`, `RGD_V`, `BL_V`, pairscore `SCORE_V`. A display-only change bumps nothing; say so in the message.
- An algorithm change updates `docs/viewer/ALGORITHMS.md`: the glossary row (two-word name), the diagram, the switches. A new algorithm is *(proposed)* until the owner approves it.
- Shipping, retiring or re-weighting anything, or moving a version constant, updates `docs/STATUS.md` in the same commit: the chain, the version table, the numbers, the open items (owner, 2026-10-26: "it should be updated regularly"). `$MAGPIE_PY tools/check_status.py` must print OK; a WARN that runtime commits landed after STATUS.md changed means: read it and update what moved.
- A user-visible change updates `docs/viewer/USER-GUIDE.md` or `KEYS.md`. Agent notes go in `notes/`, never in `docs/`.

## 5. Checks

Run them in this order and stop at the first FAIL.

0. Format first: `<checkout>/.venv/bin/ruff format <changed .py>`, clang-format for C/C++, `tools/htmlfmt` for the page. The pre-commit hook blocks an unformatted commit; never `--no-verify`.
1. `$MAGPIE_PY -m py_compile <changed .py>`, `$MAGPIE_PY tools/check_imports.py` and `$MAGPIE_PY tools/check_status.py`, which must print OK.
2. Viewer page changes: extract the page script and run `node --check` on it, after the last edit.
3. Runtime changes (`af_viewer.py`, `af_field.py`, `field/`, `viewer/`): `taskset -c 0-3 $MAGPIE_PY tools/smoke_start.py --port <8101-8109> <testsets folder> [...]` must PASS. For a look at the page, use `mh_viewer.py start / wait / shot / stop` (magpie-harness). Use two folders: `$MAGPIE_RAWS/groundtruth/diag-2026-10` and one bird-in-flight folder.
4. Changes to the first pass, the pool, `field/tjdec.py` or `field/cr3compat.py`: `tools/check_bad_files.py` (see DEVELOPMENT.md).
5. **Model or level changes** (S, the limit, the bands, a reading the level uses). Use the `magpie-harness` skill (`$H` = `.claude/skills/magpie-harness/scripts`), in background Bash:
   - `$MAGPIE_PY $H/mh_truth.py gate --base <main checkout> --tree <worktree> --out <data>/<topic>/gate --shares` runs every owner-label check for both trees and writes `summary.md`. It contains the Ground Truth Order Stability table (recomputed from the RAWs), the rows with a paired CI entirely below 0, the top-5 flip count, the eye / card / diag / N level checks, the diagnostic cases and the level shares (accepted reference about 44 / 15 / 20 / 21). Paste the table into the report, laid out as in docs/RULES.md.
   - `$MAGPIE_PY $H/mh_score.py compare preset:diag preset:eye <frames the change targets> --base <main> --tree <worktree>` lists the frames that moved, with their readings. Name one of them and say why it moved. If nothing moved, the test may be blind to the change.
   - `$MAGPIE_PY $H/mh_truth.py flips --base .../pairs-base/scores.json --new .../pairs-new/scores.json` lists every top-5 flip with both frames' readings and your pick; render them with `mh_view.py compare --src shared --score`.
   - Eyes need PASS (>= 80 % within one level, no owner-sharp eye at Very soft). Every diagnostic case passes except the known Case 8. The cases are acceptance checks: never set or sweep a constant against them.
   - Rank = the shown S (competition rank, ties share). There is no separate rank formula.
6. Speed, when the first pass changes: time the bif folder (116 frames, 22.5 s at merged32) before and after.
7. **Browser version** (`web/`), and every change to `field/` that the browser ports (the score, the level, `field/librows.py`, the first pass). The commands are in `web/README.md`, "Checks". Rebuild the site (`web/build.sh`) first. Run them all:
   - `score_check.py`: the constants (also the ones `librows.js` reads from the module), level_of, the breakdown and score_frames, with the `+mut` tables.
   - `score_js_check.mjs`.
   - `librows_check.mjs` with `--gen` (`ref_librows.py --gen 3000`) and `--regions`, on the real tables and their `--mutate` copies. The real frames almost never reach an unrated main frame or a weighted RAW Detail row (eagle, web-evidence-5); the generated readings do. Read the coverage line.
   - `focusmap_check.mjs` against `ref_focusmap.py` rows (a change to `field/focusmap.py`, `field/stackmap.py`, `field/optics.py` or `sharp_measure`): the per-chunk maps on a folder of several bodies, and `--gen` (`ref_focusmap.py --gen 3000`) for the Stack Map. `--chunk-off 16` must fail.
   - `page_check.mjs` with `--geom`.
   - `web/FEATURES.md`, the native vs browser feature table (owner, 2026-12-19: "keep that updated as you work through features"): move the feature's row in the same branch, with its status and the check or QA run that shows it. A cell nothing has checked says *Not checked*.
   - A change to a `field/` module the browser ports with no matching `web/` change: these checks show where the browser now differs. Port it in the same branch, or name the difference in `web/README.md`.

## 6. Second eyes (required because nobody reviews the diff)

- UI or API behaviour changed: brief woodpecker (ports 8110-8119) with the worktree, the flows, the expected behaviour (quote the owner) and the CR3 folder. Its FAILs come back to you to fix.
- Model, level or measurement maths changed: send eagle the diff range and the numbers, and ask for a review. It checks units, the one-shot rule, hidden credits, constants tuned to a named frame, and whether the test could see the change. eagle reviews the code; it does not rewrite it.
- Pure refactors, docs and tooling need neither.

## 7. Self-review, then merge

1. `git diff main...<topic>`, read in full. Delegate a READ to code-io when it is over 350 lines, then read the parts a verdict rests on yourself. Check it against the scope line from section 0.
2. Check the diff for absolute paths, personal data and ratings content; for files you did not mean to touch; and for another session's work folded in.
3. Commit with `git add <files>` (never `-A`), a plain-English message (subject, then what and why, the owner's words, the bumps), and the trailer the harness gives.
4. `git log main` again. Rebase onto main if it moved, then `git merge --no-ff <topic>` with a plain-English message.
5. Remove the worktree, delete the branch, and stop every viewer and background job you started, by PID.
6. A merged sharplib or crxfast change: rebuild the in-place `build/` of that library and check its ABI number.

## 8. Research spikes (no merge)

- Start from the `magpie-harness` scripts (EXIF, bursts, stacks, scoring, ground truth, sheets, viewers). Add a subcommand there instead of a new throwaway script when a job repeats.

- Write a pre-registered plan first, in the script header or `notes/`: hypothesis, the decision it feeds, the data and label source (owner pairs or grades; anything else is an agent label and says so), the fit (numpy logistic, leave-one-scene-out), the bootstrap unit (scene or stack), the ISO bands (<1600, 1600-5000, >=6400), the baseline on the same rows, and the kill criterion.
- Check that the test can see the idea's real benefit. Burst ideas are judged on within-burst ranking, level ideas on the level checks.
- Bulk outputs go to `<data>/<topic>/`, never to `/tmp` (it is RAM) and never into the repository.
- Long runs go in background Bash with a timeout and a PID file. Only the numbers come back into context.
- End with a short note in `notes/` (numbers with CIs and row counts, the commands, what is left) and commit it.

## 9. Report to the owner

Lead with what now works or what the numbers say. Then: the commit, the numbers and the protocol behind them, what is unverified, what is still running (with PIDs), and the one decision that is the owner's.
