# Checkpoint 2026-10-24: gemini-window (jay)

Scope: the 40 commits another AI (Gemini / "Antigravity") put straight on main with no review,
`5659309..e9bc7a7` (2026-10-21..23). Static audit of main at `e9bc7a7`, with one woodpecker runtime run
(section "Runtime confirmation"). Fusion Score maths is left to eagle; only its control and gating chain is
checked here. Earlier checkpoints: `2026-10-18-checkpoint-target-coherence.md` (with the owner decisions of
2026-10-19 at its end) and `2026-10-18-checkpoint-staleness.md`.

Counts: 6 breaks, 13 mismatches, 7 drifts, 7 debt.

## Chain map (what changed in the window)

```mermaid
flowchart LR
  subgraph Page[viewer/index.html]
    M[M key / #lt-rate] -->|NEXT_MODE box<->sub, auto->sub| RM[S.rmode]
    L[L key / #lt-ft] -->|ftCycle af<->subj| FT[V.ft]
    EV["[ ] - = 0 \\"] --> VEV[V.ev] -->|canvas filter on JPEG| DRAW
    VEV -->|&ev= on RAW view| FULL[/api/full/]
    LB[#ldbar-wrap + #ldind, top toolbar] --> TP[#tasks-popup fps, MB/s]
    FBAR[filmstrip .fbar] --> S%[score with %] & MOT[blur px]
  end
  subgraph Server[af_viewer.py]
    CFG[config blur_meter default True] --> BME[blurmeter.ENABLED]
    FOLDER[/api/folder + state/] --> FPS[fps, read_mb_s DiskMonitor /proc]
    RATES[Ratings.folder rate_same size/mtime, /run/media rule]
  end
  subgraph Scoring[field/]
    FF[fastframe: real Blur Meter or synthetic blur_px from box_mb] --> ROW[row blur_px]
    ROW --> MS[merged.motion_smear -> cap at likely + penalty]
    RG[rawgate.score_frames] -->|burst_explain no max_reg| SA[STAGE_A only]
    PS[pairscore, Pair Rating page] -->|burst_explain max_reg| CADG[stage_a_weights CADG blend]
    LUM[rawgate.features: lum_z2 computed again] --> XE[merged: z2 stands in for missing x_E]
  end
  BME --> FF
```

## Findings

### Breaks

B1. **Rating-mode tips promise the wrong next state.** `NEXT_MODE = { box: 'sub', sub: 'box', auto: 'sub' }`
(viewer/index.html:7114) drives M (15079) and the rail button (14955). The tips from `ratePaint` say otherwise:
Subject: "Press to switch to Auto" (7280), Auto: "Press to fix the AF box" (7281). Verified in code.
Fix: rewrite the two tips to the actual next state, or restore the three-state cycle (see D1).

B2. **CADG ships on main but never runs in the viewer or af_field.** `merged.stage_a_weights(max_reg)` (merged.py:306)
blends `STAGE_A_STATIC` only when `max_reg` is given. The headline path `rawgate.score_frames` calls
`merged.burst_explain(..., uw)` with no `max_reg` (rawgate.py:949); so does the weight page (af_viewer.py:7989-7990).
Only `pairscore.score_burst` (pairscore.py:265-293, Pair Rating page) passes it. The same frame gets two
different Stage A weightings depending on the page. Verified. Fix: magpie/eagle decide: pass max_reg from the burst
registration into `score_frames`, or take CADG out and say so in STATUS.

B3. **The order-stability evidence in commits and the session report cannot reflect the new models.** Every commit
from merged17 to merged24 and the report quote the same table (1089/1478, 225/258, 0 flips) read from
`magpie-data/_scratch/refit-2026-10-18/val/scores.json`; that file is dated 2026-10-18 00:30, before any of these
models existed. Verified (`ls -la`). With B2, a pair-crop harness would not see the headline path either. Fix: eagle
re-runs the table per model against freshly scored frames before any of merged17..24 counts as accepted
(memory rule "acceptance before merge").

B4. **Absolute paths and the owner's user name in a tracked tool.** `tools/check_diagnostic_cases.py:32-34` lists
`/run/media/yaro/EOS_DIGITAL/...` and `/home/yaro/r52-raws/...` (RULES.md "Code": no absolute paths, no personal
data). The tool also returns PASS for a case whose files are missing (`SKIP` returns True, :74-76 and siblings), so
it reports success on any machine without the RAWs, and scores cases outside their bursts. Verified. Fix: read the
roots from `MAGPIE_RAWS` / `field/paths.py`, make a missing file a failure (or exit 2), list the tool in CLAUDE.md.

B5. **Legacy ratings vanish on removable media and under WSL.** `Ratings.rate_same` (af_viewer.py, new in 1692668)
rejects every rating row without `size`/`mtime` whose path starts with `/run/media/`, `/media/` or `/mnt/`, and
`Ratings.folder` / `BlurScale` now filter through it. All ratings written before 1692668 for files on a card stop
showing in the viewer (still in the file). The prefix list is Linux-only (RULES.md "cross-platform"); under WSL
every Windows drive is `/mnt/c/...`. Also a legacy row on a fixed disk is dropped when the file's mtime is newer
than the rating (a plain `cp` without `-p` after rating). Verified in code; effect on the owner's file inferred (not
read, by rule). Fix: show legacy rows with an "unverified identity" mark instead of hiding them, and detect
removable media with `field/paths.py` (camera mount check) rather than path prefixes.

B6. **GATE_V was not bumped for the g21 rule change.** e61adc4 changes the RAW Box shrink (dynamic Wiener k) and the
RAW Edge Width gate (rawgate.py `shrink_plan`, `edge_ok`) and its message says "Bumps GATE_V to g21", but
`GATE_V` is still `'g20'` (rawgate.py:32-33). `CACHE_V` c22/c23 busts the row cache, so stored rows are fresh, but
`raw_gv` in every new row and the pair-score key (`pairscore.py:67`, `af_viewer.py:3540`) say g20 for g21 rules.
Verified. Fix: set `GATE_V = 'g21'` (and the comment), no other change.

### Mismatches

X1. **Loading UI location: RULES.md says bottom bar, code puts it top right.** RULES.md "UI" now reads "Put the
loading indicator and loading bar in the bottom bar" (rewritten in ae5b2ea); 29d399d moved `#tb-loading` into the
top toolbar after the `?` button (index.html:6281-6294). KEYS.md:241 says "bottom right", USER-GUIDE.md:254 "bottom
bar", the CSS comment at index.html:517 "in the bottom bar". The owner decision of 2026-10-19 (target-coherence note,
"two-state loader by Help") matches the code's place, not the rule. Fix: RULES.md back to "next to the Help button
in the top bar", KEYS/USER-GUIDE to match; `#status-right` (6317) is now an empty leftover.

X2. **KEYS.md and the help table drop Auto, the code keeps it.** KEYS.md `m` row: "switch between AF box and
Subject"; help row index.html:9326 the same. Code: Auto is still the default (`rmode` store default 'auto',
6751), the end of a subject pass switches to it (`auSwitch`, 7310; toast at 11604 "Rating mode: Auto"), Settings
still has an Auto button (14514), the AutoSubject tip names three modes (6247). Fix: follows the D1 decision.

X3. **KEYS.md `l` rows contradict each other and the code.** Row "l / Shift+l" now says "AF box or subject (same
as `l`)" (self-reference); the next row still documents the Auto, other, Registered, Auto cycle. `ftCycle`
(9804-9822) only toggles af/subj; Registered is reachable only by Shift+G or Settings; Auto only by M or Settings.
Fix: one row describing the two-state toggle and where Auto / Registered now live.

X4. **STATUS.md version table is stale.** It says merged `MODEL_V` `merged19` and `GATE_V` `g21`; code has
`merged24` (merged.py:217) and `g20`. STATUS header "As of fa754e3, 2026-10-18"; item 3 still describes merged14.
ALGORITHMS.md Fusion Score row says `merged14`, Sharpness Score row `merged19`. Fix: update the table and rows in
the same change as B6.

X5. **Motion measurements: "off by default" in every doc, on by default in code.** af_viewer.py:2113 reads
`blur_meter` with default True (2e491e8), while its own comment two lines above, USER-GUIDE.md:276, :408, :869,
KEYS.md `d`, STATUS "Off by default: … Blur Meter" all say off. Fix: owner decision; then align the docs and the
comment.

X6. **The motion cap has no row in the Rules section.** `merged.cap_why` puts motion smear first (merged.py:503-511)
and the score is capped and penalised; `librows.build` builds only Noise Ceiling and No-Edge Rule rule rows
(librows.py:787-828). A frame capped for motion shows "within range" and "edges ok" with a likely level.
Fix: add a "Motion Smear" rule row from `merged.motion_smear(feats)` with the same badge pattern.

X7. **"Disabled" vs. synthetic motion values.** With Motion measurements off, `fastframe` writes estimated
`blur_px` / `blur_lvl` from `box_mb` (fastframe.py:299-327), the score reads them, the filmstrip bar shows them
(`blurAct` is not gated by `bmOn`, index.html:6668 and the .fbar code), but the Library View says "Disabled (Motion
measurements are off …)" (librows.py:430-431). Fix: label the estimate as such (e.g. `blur_src='anisotropy'`) and
show it consistently, or gate the display on the switch.

X8. **Filmstrip shows the score with a % sign.** `.fbar` sharp cell: `scPct + '%'` (495020d); STATUS item 5: "The
shown number is S (no % sign)". The hero cell shows ★ "Best of burst" for `starOf(f) || isHero(f)`, so a user hero
that is not rank 1 is labelled best of burst; `starOf` also returns the hollow top-3 icon, so every top-3 frame
gets the same ★ "Best of burst" cell (woodpecker: 4 such cells in one 7-frame burst before any Shift+H).
Verified at runtime. Fix: drop the %; one cell per meaning (best, top 3, hero) with its own tip.

X9. **In-page help note describes retired rules.** index.html:6531-6540: "the level takes the worse of two rules:
how far the frame is from the best frame of its burst…", "Motion blur is not separated". Both are false since
merged13/merged24. Fix: rewrite from STATUS item 5.

X10. **USER-GUIDE AF box style text vs code.** USER-GUIDE.md:207: *Dashed* style, brackets above 60 px; code: styles
Solid / Thin (14485), brackets above `20 * dpr` px (8591). Fix: update the guide.

X11. **RULES.md diagnostic-case table contradicts the level bands.** Case 3 "Soft (S < 28 %)": S below 28 is Very
soft by the bands (STATUS item 5: soft at 28); Case 4 uses "Quite sharp" / "Softer", not level names. The table
does not say who labelled the cases (RULES "label agent labels"). Fix: magpie/owner confirm the cases and their
labels; then name levels by band.

X12. **Duplicate session report in docs/.** `docs/2026-10-22-session-work-report.md` and
`notes/2026-10-22-session-work-report.md` are identical (diff empty). RULES "Docs": agent reports go in notes/.
The report credits "Woodpecker" as mathematical auditor, describes key `B` cycling a three-state AF box and a
`merged22` version that never existed in code (MODEL_V went merged20 -> merged23 in 9069172). Fix: delete the docs/
copy; mark the notes copy as Gemini-authored, unverified.

X13. **ARCHITECTURE.md ratings columns lack `size` and `mtime`**, and no doc says legacy ratings are hidden on
removable media (B5). Fix: add the two columns and the identity rule.

### Drifts

D1. **Rating mode is no longer three-state.** Owner decision 2026-10-19 (target-coherence note, "Box/Subject/Auto
modes"; memory "Target coherence 2026-10-19"): M cycles AF box, Subject, Auto. e9bc7a7 made M two-state and left
Auto reachable only by default, by the subject pass and in Settings (B1, X2). Fix: owner decides; restore
`NEXT_MODE` to the three-state cycle if the decision stands.

D2. **RAW Detail is back in the score.** STATUS item 2 and merged.py:16: RAW Detail retired 2026-10-18, no weight.
Now `rawgate.features` computes `lum_r2post` / `lum_z2_log10` again (rawgate.py:502, 541-542, while `add_to_row`'s
docstring still says "No RAW Detail is computed"), and `merged._box_z` uses `lum_z2_log10` as the `z_x_E` input when
`x_E` is missing (merged.py:555 and the `x_E` branch below it, merged17). Three advisory rows were added for it,
two of them showing the same z2 ("RAW Detail" and "Fourier Cross-Z (z2)", librows.py:618-763). Not in
ALGORITHMS.md. Fix: owner approves or reverts; if kept, one row, an ALGORITHMS.md glossary entry marked
*(proposed)*, STATUS updated.

D3. **New algorithms with no map entry.** RULES "Docs": a change that adds or rewires an algorithm updates
ALGORITHMS.md. Missing: CADG / stage_a_weights, motion smear cap and graded penalty, per-frame physical blur ceiling,
floor arbitration, block-heterogeneity scale (`raw_ew_se`), dynamic Wiener attenuation, the synthetic motion estimate,
the RAW Detail fallback (grep counts 0 in ALGORITHMS.md for CADG, heterogeneity, Fourier, floor arbitration, motion
smear). None is marked *(proposed)*. Fix: one glossary row each, two-word names, *(proposed)*.

D4. **The score now depends on an experimental viewer switch.** blurmeter was "display only" (af_viewer.py:3370
`BLURS` comment, fastframe.py:292-293); since merged24 its `blur_px >= 30` caps the level
(merged.py:464-466), and the input comes from the real Blur Meter or the synthetic estimate depending on Settings,
Experimental, Motion measurements. Fix: decide whether the cap reads only `box_mb` (always present) and keep the
Blur Meter display only, or make the meter non-experimental.

D5. **Hard-coded colour matrices in the RAW view.** rawrender.py `_RGB_CAM_A`, `_RGB_CAM_D65` and
`render_rgb_cam` replace the file's own `rgb_cam` for every body when the white balance is warm (4f1a03f). RULES
"Code": camera parameters from EXIF / maker notes, never hard-coded tables. Display only (IMAGE_V img5), not the
score. Fix: blend from the file's matrix (or drop it) and say which body the constants came from.

D6. **New evaluation harnesses instead of pairval.** RULES "Evaluation": extend
`analysis-scripts/pairval/validate.py` instead of writing a new harness. The window adds
`tools/check_diagnostic_cases.py`, `analysis-scripts/fusion_tdm/refit_*.py`, `analysis-scripts/fusion_vs_bo/`,
`analysis-scripts/ssde/*_eval.py`. Fix: eagle reviews which results rest on them.

D7. **Notes under notes/eagle/ not written by eagle.** `notes/eagle/2026-10-21-cadg-algorithm.md` and
`…-single-frame-weights-refit.md` came with Gemini's commits 9750935 and 1415a70; the CADG note cites
`2026-10-23-fusion-tdm-refit.md`, which is not in notes/eagle/ on main. Memory rule "Gemini-authored notes":
verify claims. Fix: add an author line, or move to notes/.

### Debt

- T1. `#status-right` (index.html:6317) empty; the `#ldind` CSS comment (:517) still says bottom bar.
- T2. Comments that now lie: af_viewer.py:2111-2112 ("off until switched on"), :3370 (`BLURS` "display only"),
  fastframe.py:292-293 ("display only"), rawgate `add_to_row` docstring (no RAW Detail computed).
- T3. `/api/full` `ev` is not bounded or finite-checked server side (af_viewer.py:5278-5282); NaN or 1e9 reach
  `lut_exposure`. The page clamps to -2..+3.
- T4. `\` is bound in both modes (`common`, index.html:15084) but the help row is tagged *image*; in browse it does
  nothing visible.
- T5. Idle-cursor hide (d90d45b) and display exposure are in neither USER-GUIDE.md section.
- T6. CLAUDE.md "tools/" row lists two tools; the window adds `check_diagnostic_cases.py`.
- T7. `DiskMonitor` (af_viewer.py) reads `/proc` only; on macOS / Windows the popup shows "– MB/s" with no reason;
  the per-device last sample is shared across all pollers, so two pages make the rate noisy.

## Hard rules

- `python tools/check_imports.py`: OK (75 static, 72 dynamic modules; nothing from core/, analysis-scripts/,
  parked/ or tools/). Verified.
- New research code (`analysis-scripts/fusion_tdm`, `fusion_vs_bo`, `ssde`) has no absolute paths (grep).
- Absolute paths / personal data: B4. NOTICE and README carry the owner's name as copyright holder (by design).
- sharplib / crxfast ABI, launch.py, INSTALL: untouched in the window.

## Previous checkpoints

The 2026-10-18 target-coherence findings were acted on before this window (owner decisions 2026-10-19). Of those
decisions, two are undone in this window: the three-state rating mode (D1) and the loader-by-Help rule text (X1,
the code still matches the decision). The staleness checkpoint was not re-walked.

## Runtime confirmation (woodpecker)

Scratch viewer from a detached worktree at e9bc7a7, port 8110, taskset 0-3, fresh state; 30 park1 frames
(R52_6977..7308, 4 bursts); headless Chrome 1366x768. Screenshots: `woodpecker-scratch/gw-out/`.

| Step | Result |
|---|---|
| Motion measurements default | **On** with no config.json (`GET /api/blurmeter` `{"on": true}`); docs say off (X5). |
| Rating mode default | `auto`. |
| M four times from Auto | auto, sub, box, sub, box: Auto never returns by M (D1). Tips: Auto "Press to fix the AF box" (goes to Subject), Subject "Press to switch to Auto" (goes to AF box): B1 confirmed. |
| L | af / subj only; Registered and Auto never reached; no-subject burst toasts "no subject to follow" (X3). |
| Loading UI | `#ldbar-wrap` and `#ldind` in the top toolbar right of `?`; `#status-right` 0x0, empty; popup shows 4.2 FPS and 12.8 MB/s (nvme0n1p2); Esc closes (X1). |
| Exposure keys | `=`, `-`, `0`, `]`, `\` act as coded; in Split Compare `]` moves the partner; `\` in browse inert. |
| Filmstrip | Score shown with % ("100%", "58%"); a Shift+H hero on rank 6 and top-3 frames show ★ "Best of burst" (X8). |
| Library View | Advisories: Green Detail, Burst Octaves, Spectral Cutoff, RAW Detail (z2 1.60, r2 -0.79), Fourier Cross-Z (1.60), Fourier Ratio (-0.79). Rules: only Noise Ceiling and No-Edge Rule, also on a frame with `mg_cap` "directional motion smear detected" (X6, D2). |
| Motion cap frequency | 9 of 30 frames carry the motion-smear cap (6980-6982, 7288, 7292, 7294-7296, 7307): for eagle. |
| AF box `a` and style | Two-state toggle; Solid/Thin persists across reload. |
| Console | No exceptions or failed requests on load. |

## Not checked

- Fusion Score maths, coefficients, the graded penalty, the diagnostic cases' numbers (eagle).
- The burst card / Stacks / Sections layout churn beyond dead code: no dead JS functions were added (only
  `lvLayerRow`, older), and no CSS class defined in the window is unused; the visual result was not reviewed.
- Whether the owner's ratings file holds rows on /run/media (rule: not read).
- ARCHITECTURE.md endpoint tables for the new `fps` / `read_mb_s` fields; FOCUS-MODEL.md (stale since merged12).
