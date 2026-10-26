---
name: checkpoint
description: Use at a Magpie checkpoint (a release, a milestone, after a run of merges, or when the owner asks "is everything coherent") to check that the page, the server, the algorithms, the caches, the checks and the docs still agree. Traces each control, gating, algorithm, value and docs chain end to end and writes a findings note with path:line evidence and severities. Replaces the retired jay agent; run by magpie, with code-io and Explore doing the bulk reads and woodpecker confirming runtime behaviour.
---

# Checkpoint (coherence audit)

The audit is the lead's judgement. Subagents only fetch: code-io answers one question over large files with `path:line` bullets, Explore sweeps a whole area, and woodpecker presses buttons in a scratch viewer. A finding counts only after you have read every link it rests on yourself, with a windowed Read.

## 1. Scope

1. Name the checkpoint and its base commit (main at a given hash, unless the owner names a branch).
2. Find the previous checkpoint: the newest `notes/*-checkpoint*.md`. List its findings and check which ones were fixed.
3. Run `git log --oneline <previous>..<base>`, `git status` and `git worktree list`. Commits from other sessions (Gemini, the owner) are part of the scope.
4. Read `docs/RULES.md`, `docs/STATUS.md`, `docs/viewer/ARCHITECTURE.md`, `ALGORITHMS.md`, `DEVELOPMENT.md`, `FOCUS-MODEL.md` and `KEYS.md`. For the long ones, send code-io a focused question.

## 2. The chains

Trace each chain one link at a time and write down where it breaks. To save context, give each chain to code-io or Explore as a single question, then verify the links that matter yourself.

- **Control**: hotkey or button → handler in `viewer/index.html` → page state → render → API call → `af_viewer.py` endpoint → `field/` function → cache key → back on screen. For every control, check:
  - it is bound to a handler;
  - its tip names its hotkey and says what it does;
  - its state shows everywhere it appears;
  - it persists only where it should (image layers are session-only).
- **Gating**: every setting, `MAGPIE_*` variable and library `hasattr` probe → what it turns on or off → what the page shows when it is off or missing → what the docs say. An optional export that raises instead of falling back is a break.
- **Algorithm**: the ALGORITHMS.md glossary, diagrams and switches against the real call graph.
  - Every named algorithm exists and is wired as drawn.
  - No unnamed algorithm runs.
  - Retired algorithms leave no live code paths.
  - *(proposed)* items are not on by default.
- **Value**: the version constants against the commits since the last checkpoint that changed values, bands, coefficients or features. Cache keys carry every input that changes the result. The STATUS.md version table matches the code.
- **Owner rules**: the shipped model still obeys them:
  - one-shot: no term of S, the level or the rank reads other frames;
  - rank = shown S;
  - no fixed credits;
  - noise only sets the ceiling;
  - motion smear caps the level;
  - the Target ROI is the user's box or mask, and no-target frames stay unrated.

  A departure from any of these is drift. Cite the owner's words (memory, notes or STATUS).
- **Docs**: `docs/` (USER-GUIDE, KEYS, CONFIGURATION, INSTALL), `launch.py`, the page's help text and `docs/STATUS.md`, each checked against the behaviour. STATUS.md must describe the current model, not an old one: run `tools/check_status.py` (version table vs code, runtime commits since STATUS.md changed, the ALGORITHMS.md Fusion Score row), and refresh STATUS.md's numbers from the gate run as part of every checkpoint.
- **Mode coherence**: Box, Subject and Auto modes; level names; blind mode; Browse vs Image view; the Library View. A value shown in two places must be equal in both.
- **Checks of the checks**: for `tools/check_*.py`, `smoke_start.py`, `analysis-scripts/pairval/validate.py`, `levelcheck` and the Order Stability table, find out what data each one reads.
  - A check that reads a frozen cache is a **break**.
  - So is one that resolves frames by bare name, or that passes when an input is missing.
- **Hard rules**:
  - `tools/check_imports.py` prints OK;
  - no absolute paths or personal data in tracked files;
  - every GPU path has a CPU fallback;
  - the ABI checks match `CLAUDE.md`.

Runtime evidence comes from the `magpie-harness` scripts: `mh_truth.py gate --base <previous checkpoint tree> --tree <main>` for the numbers, `mh_score.py` for single frames, and `mh_viewer.py` for a quick look at the page. Static reading comes first. When a link cannot be settled from the code (timing, an event that may not fire, state after a reload), brief woodpecker with the exact steps to reproduce and the expected result. Its result is evidence; the verdict is yours.

## 3. Severity and evidence

- **break**: a control or chain that does not work, or gives a wrong value.
- **mismatch**: two parts disagree (docs vs code, tip vs key, panel vs top bar).
- **drift**: it works, but departs from a recorded owner decision. Name the decision.
- **debt**: dead code, an orphaned setting, a naming inconsistency.

Each finding has:
- `path:line` for every link it relies on;
- whether it is **verified** (read by you, or observed by woodpecker) or **inferred**;
- a one-line smallest fix.

## 4. Output

1. Write `notes/<date>-checkpoint-<name>.md`. It contains:
   - the scope and base commit;
   - a short chain map (mermaid when it helps);
   - the findings grouped by severity;
   - the woodpecker runs and their results;
   - the items you did not check;
   - which findings from the previous checkpoint were fixed.
2. Commit the note on its own.
3. Fix the breaks you own with the `magpie-change` skill, one branch each. Findings that need an owner decision go to the owner as one short list. Debt goes in the note as follow-ups.
