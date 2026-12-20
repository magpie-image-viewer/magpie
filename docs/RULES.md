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

### Ground Truth Edge Cases

Validated diagnostic edge cases and their expected ratings / order:

| Case ID | Frame / Pair | Scenario / Optical Phenomenon | Expected Rating / Order | Acceptance Criterion |
| :--- | :--- | :--- | :--- | :--- |
| ~~Case 1~~ | ~~`R52_0055.CR3` (Burst 34)~~ | **RETIRED 2026-10-25**: file missing, removed from the evidence by the owner. Case numbers are not reused. | - | - |
| Case 2 | `R52_0608.CR3` vs `R52_0609.CR3` (Burst 391) | Micro-frequency detail on pinned edge floor ($s = 0.40$ px, $x_E = 1.32$) | **R52_0609 > R52_0608** (Both Sharp) | Frequency resolution must arbitrate 0609 > 0608; tile quantile must not invert |
| Case 3 | `R52_0805.CR3` (Burst 501) | Defocused transition ($s = 1.372$ px, no valid edge tiles, Stage B $\hat{u} = 2.43$) | **Soft** ($S < 28\%$) | Defocused edge without sharp tiles must not clamp blur; must be rated Soft / Very soft |
| Case 4 | `R52_1262.CR3` vs `R52_1261.CR3` (Burst 683) | Contrast/glint inflates mid-band Detail SNR ($tdm$) on defocused edge ($s = 2.46$ px), inverting order over in-focus texture ($s = 1.75$ px) | **R52_1262 > R52_1261** (1262 Quite sharp, 1261 Softer) | Mid-band Detail SNR must not invert in-burst order when edge & frequency metrics favor 1262; in-focus texture must not be dragged to Soft |
| Case 5 | `R52_1343.CR3` (Burst 709) | Sharp frame ($s = 1.158$ px, standalone $S = 81.2\%$) dragged down by in-burst spread ($\Delta u = +1.188$ octaves) | **Sharp** ($S \ge 74\%$) | In-burst spread must not drag an in-focus frame from Sharp down to Very Soft ($S = 26.6\%$) |
| Case 6 | `R52_1966.CR3` vs `R52_1969.CR3` (Burst 878) | Sharp frame ($s = 1.047$ px knife edge) dragged down by burst spread and false defocused disc multiplier | **R52_1969 >= R52_1966** (Both Sharp, $S \ge 74\%$; a tie at the limit is OK, owner 2026-10-26) | Must not collapse into "very soft"; in-focus edge transition must scale cleanly without triggering false disc blur |
| Case 7 | `R52_2193.CR3` (Burst 976) vs `R52_2191.CR3` (Burst 975) | Narrow head/eye box at ISO 16000 & f/5 ($s = 1.248$ px, $d_{\text{Airy}} = 1.089$ px) dragged down to "Very Soft" by false defocused disc multiplier | **Both Sharp** ($S \ge 74\%$) | In-focus eye transition under dynamic diffraction and noise scaling must scale cleanly without triggering false disc blur |
| Case 8 | `R52_0031.CR3` (Burst 22) vs `R52_0032.CR3` (Burst 23) | In-focus eye feature pooled with softer hair/cheek in 212 px box ($s = 1.450$ px, $\text{se} = 0.210$) | **Both Sharp** ($S \ge 74\%$) | Block heterogeneity ($\text{se}$) must isolate in-focus component; must not collapse into Very Soft ($S = 16.7\%$) |
| Case 9 | `R52_0004.CR3` (Burst 1) | Stationary vertical straight line in Zone AF box ($1/732\text{ s}$, ISO 2500, f/2.8) creating false 23.6 px motion blur | **No False Motion Blur** (`blur_px = 0.0` / none, uncapped) | Straight 1D lines / knife edges must not trigger false motion smear |

Case 1 is retired (owner, 2026-10-25): `R52_0055.CR3` is missing, so it cannot be run. The other cases keep their numbers.


## UI

- Name the hotkey in the hover tip of every button that has one; a tip never says "No hotkey".
- Page text (tips, toasts, notes, dialogs) follows the plain-prose rules (LPS-100): short, no reassurance, no
  development context (module or library names, port status, "native", internal codes). `node web/tests/ui_text_check.mjs`
  checks the banned phrases; `web/release.sh` runs it.
- Put the loading indicator and loading bar next to the Help button in the top bar, with active jobs and throughput shown in the tasks popup.
- Make rating pages fit the window with no scroll bars.
- Hide scores in blind mode.
- Show a concept view to the owner before building a new UI.
- Vendor no JavaScript or CSS.

## Docs

- Keep the algorithm map current: a change that adds, removes, renames, rewires, enables or disables an algorithm updates `docs/viewer/ALGORITHMS.md` in the same change (glossary row, diagrams, switches). Give a new algorithm a two-word name, marked *(proposed)* until the owner approves it.
- Keep [STATUS.md](STATUS.md) current: update it in the same change that ships, retires or re-weights an algorithm or moves a version constant. `python tools/check_status.py` checks its version table against the code.
- Update the matching part of `docs/viewer/USER-GUIDE.md` or `docs/viewer/KEYS.md` for a user-visible change.
- Put agent notes, reports and handoffs in `notes/`, never in `docs/`.

## Before you commit

- Run `python -m py_compile` on changed Python files and `python tools/check_imports.py`.
- For runtime changes, run a headless viewer check on a spare port with a scratch state, as `CLAUDE.md` ("Testing") and `docs/viewer/DEVELOPMENT.md` describe.
