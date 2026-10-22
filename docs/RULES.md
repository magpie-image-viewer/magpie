# Rules

The one rule set for people and agents working in this repository. These are hard rules: do not break them to make a task easier. Current state of the project: [STATUS.md](STATUS.md).

## Data safety

- Raw folders, camera cards, the camera, external drives and any browsed root are read only: never write, touch, rename, copy into, move or delete there. Work on a copy in scratch storage when a test needs a changed file.
- Never read or write the viewer state (`field/_viewer/`) or the ratings file of a checkout. Tests use a scratch `--state-dir` and `--ratings`.
- Never commit a ratings file or any ratings content.
- Put bulk data, caches, models, builds and virtual environments in the data or scratch area (`$MAGPIE_DATA`, `$MAGPIE_SCRATCH`), never in the repository.
- Put temporary files outside the repository, in the scratch area.
- Leave untracked files you did not create alone.

## Processes and ports

- Never use or connect to the owner's viewer ports 8052-8054 or the pair-viewer ports 8060-8061.
- A coder agent uses ports 8101-8109, a QA agent 8110-8119, always with `--host 127.0.0.1` and `--owner agent` (or `agent:<session>`).
- Stop a test viewer with `python tools/viewers.py stop --owner agent` or by its PID.
- Kill by PID only: SIGINT first, then SIGTERM. Never `pkill -f`.
- Give every wait a timeout.

## Git

- Never push.
- Never touch the git identity or configuration.
- Never use a bare `git stash`.
- Add files explicitly with `git add <file>`; never `git add -A` or `git add .`.
- Make one logical change per commit, with a plain-English message: a short subject line, then what changed and why.
- Work on a branch or in a worktree, never directly on the main checkout.
- Use the commit trailer the brief gives.

## Code

- Keep the code cross-platform: Linux and Windows, macOS where possible. Use `pathlib` or `os.path`, not hard-coded separators.
- Depend on no GPU vendor: every GPU path has a CPU fallback.
- C code builds with GCC, Clang and MSVC and keeps `-ffp-contract=off` (GCC, Clang) and `/fp:precise` (MSVC); the C kernels stay bit-identical to numpy.
- Use numpy only: no scipy, no scikit-learn. A new dependency needs a good reason and a license compatible with GPL-3.0-or-later.
- Keep runtime and research apart: `af_viewer.py`, `af_field.py`, `field/` and `viewer/` never import from `core/`, `analysis-scripts/` or `tools/`. `python tools/check_imports.py` must print `OK`.
- Put no absolute paths in tracked files: use `field/paths.py` and the `MAGPIE_*` variables, repository-relative paths, or placeholders such as `<repo>` and `<scratch>`.
- Commit no personal data: serial numbers, owner names, GPS positions, e-mail addresses.
- Name environment variables with the `MAGPIE_*` prefix; a rename needs no fallback to the old name.
- Take camera and lens parameters from EXIF, maker notes or the opened image, never from hard-coded tables.
- The project is universal: it works for any subject, not only birds.
- Format code as `CONTRIBUTING.md` says; run `python -m py_compile` on every changed Python file.

## Numbers and models

- A change that alters values, bands, coefficients or features bumps the matching version constant and names it in the commit message. A display-only change bumps nothing.

| Constant | Module |
|---|---|
| `CACHE_V` | `af_field.py` |
| `MODEL_V` | `field/focus_abs.py`, `field/cppmodel.py`, `field/merged.py`, `field/subject.py` |
| `SM_V` | `field/subject_cpu.py` |
| `GATE_V` | `field/rawgate.py` |
| `VERSION` | `field/track.py`, `field/pairs.py` |
| `RGD_V`, `BL_V` | `field/regdetail.py`, `field/bandladder.py` |

- Every algorithm runs on the box or mask the user provides. Add no branch that guesses a zone; a frame with no target stays unrated.
- Keep ratings strict, anchored to what the sensor can resolve.

## Evaluation

- The only human ground truth is the owner's ratings, now the pair ratings. The retired 854-frame graded set is never fitted on or reported.
- Label agent-made labels as agent labels, in every table and note. Never present them as human ratings.
- Measure pair agreement per set and per ISO band (below 1600, 1600 to 5000, 6400 and above), with a scene-level bootstrap, paired on the same pairs.
- Fit with numpy logistic models and leave-one-scene-out; report a 95 % confidence interval and the row count.
- Use and extend `analysis-scripts/pairval/validate.py` instead of writing a new harness.
- **Ground Truth Order Stability Table**: Whenever evaluating or reporting ranking changes, model adjustments, or fusion order stability with any LLM or agent, ALWAYS measure and present results across the validated ground truth pairs (Sets H, C, P) using the exact Ground Truth Fusion Order Stability table checking All Pairs Agreement, All Pairs Flips vs Baseline, Top-5 Pairs Agreement, and Top-5 Flips vs Baseline. Top-5 order flips must be closely monitored and minimized:

### Ground Truth Fusion Order Stability (1,478 Validated Pairs)

Testing the adjustment steps across all 1,478 pairs in Sets H, C, P:

| Adjustment Step | All Pairs Agreement | All Pairs Flips vs Baseline | Top-5 Pairs Agreement | Top-5 Flips vs Baseline |
| :--- | :--- | :--- | :--- | :--- |
| Baseline Fusion | 1089/1478 (73.68%) | 0 (0.00%) | 225/258 (87.21%) | 0 (0.00%) |
| <Step Name> | <count>/1478 (<pct>%) | <n> (<pct>%) (+<better>, -<worse>) | <count>/258 (<pct>%) | <n> (<pct>%) |


## UI

- Name the hotkey in the hover tip of every button that has one.
- Put the loading indicator and loading bar in the bottom bar, with active jobs and throughput shown in the tasks popup.
- Make rating pages fit the window with no scroll bars.
- Hide scores in blind mode.
- Show a concept view to the owner before building a new UI.
- Vendor no JavaScript or CSS.

## Docs

- Keep the algorithm map current: a change that adds, removes, renames, rewires, enables or disables an algorithm updates `docs/viewer/ALGORITHMS.md` in the same change (glossary row, diagrams, switches). Give a new algorithm a two-word name, marked *(proposed)* until the owner approves it.
- Keep [STATUS.md](STATUS.md) current: update it in the same change that ships, retires or re-weights an algorithm.
- Update the matching part of `docs/viewer/USER-GUIDE.md` or `docs/viewer/KEYS.md` for a user-visible change.
- Put agent notes, reports and handoffs in `notes/`, never in `docs/`.

## Before you commit

- Run `python -m py_compile` on changed Python files and `python tools/check_imports.py`.
- For runtime changes, run a headless viewer check on a spare port with a scratch state, as `CLAUDE.md` ("Testing") and `docs/viewer/DEVELOPMENT.md` describe.
