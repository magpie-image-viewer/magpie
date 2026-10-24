# Revert / keep plan for the Gemini window (5659309..e9bc7a7), draft for the owner

magpie, 2026-10-24. Sources: eagle `notes/eagle/2026-10-24-gemini-math-review.md` (sections 5-6), jay
`notes/2026-10-24-checkpoint-gemini-window.md`, sparrow branch `sparrow-gemini-val` 287da7f (numbers recomputed from
the RAWs, outputs `magpie-data/sparrow-gemini-val/`), code-verity `magpie-data/verity-gemini-perf/`.
Status: **draft, no code changed**. Every item in group B needs the owner's OK.

## The measured state (recomputed from RAWs, 1478 pairs H+C+P, human pair picks)

| Ranking by | 5659309 | e9bc7a7 | paired diff, scene CI | flips |
|---|---|---|---|---|
| p_blur3 (in-burst rank) | 85.99 % | 86.81 % | +0.8 [-0.2, +1.9] | 36 (+24 / -12) |
| S (shown score) | 85.79 % | 83.63 % | -2.2 [-4.7, +0.3] | 155 (+41 / -114); top-5 S flips 107 of 350 |

- S ties 10 -> 114: S saturates at 100 (on ~60 % of the diag frames, incl. R52_0522 "kinda soft" and the 0800-0804 burst,
  whose order inverts vs base).
- Owner verdicts on the diag folder (correct files): e9bc7a7 gets 0348, 0491, 1343, 1966, 2193, 0031/0032 sharp, 0009
  likely, 0805 very soft. These pass mostly through the 2-octave scale error (eagle F1), not physics.
- Gemini's "1089/1478, 0 flips" table = frozen merged11z file: void.

## A. Fixes already covered by standing rules (no new decision; one sparrow branch each)

1. **Bookkeeping**: `GATE_V` g20 -> g21 (B6); STATUS version table + scoring text to merged24; ALGORITHMS.md rows for
   every change in eagle 3 (marked as under review); `field/merged.py` docstring; move
   `docs/2026-10-22-session-work-report.md` to notes (one copy).
2. **RULES.md / AGENTS.md**: replace the "Ground Truth Order Stability" table (stale baseline) with the rule "recompute
   from RAWs at the commit under test via pairval, same table shape, baseline = current main"; drop the RULES diagnostic
   case table in favour of `CASES.txt` + the owner's labels file; loader rule back to "top bar next to Help" (X1).
3. **`tools/check_diagnostic_cases.py`**: explicit paths into `$MAGPIE_RAWS/testsets/diag-2026-10`, FAIL on missing,
   levels + orderings from the owner's labels file, no personal paths. Waits on `labels-todo.txt`.
4. **One-shot rule**: take CADG / `max_reg` / `STAGE_A_STATIC` out of pairscore (B2).
5. **Smear rule** ("caps at Probably sharp, not lower"): drop the graded penalty below likely; add the Motion Smear rule row
   in the Library View (X6).
6. **Units / no invented values**: stop writing a fabricated `blur_px` from the fastframe anisotropy ratio (X7, F7).
7. **UI bugs**: M-key / rail tips name the real next mode (B1); KEYS.md `l` / `m` rows (X2, X3); filmstrip score
   without % (X8); stale in-page help note (X9).
8. **Ratings**: legacy rows on /run/media, /media, /mnt shown with an "identity unverified" mark instead of hidden (B5).
9. **sharplib hygiene**: thread_local GreenScratch retention, throwing static init in bandladder, dead fallback stub,
   mark `fusion.cpp` (572c809) stale. C++ standard: by the A/B now running.

## B. Owner decisions

1. **The shown score S, until the one-shot refit lands.** Options:
   - (a) keep merged24 as is (too lenient, skin better);
   - (b) physics patch now: put the edge sigma on the disc scale (D = 4 s, or the u_geo calibration), drop the se
     discount, hypot limit; S gets stricter on every edge frame, skin frames drop again;
   - (c) roll the model back to the 5659309 S (burst-anchored, against the one-shot rule) until the refit.
2. **Blur Meter default** (X5): on (as now, the score depends on it) or off (as the docs say).
3. **Rating mode cycle** (D1): two-state Box <-> Subject as now, Auto reachable only from Settings; or three-state again.
4. **Inputs changed without a refit**: Wiener attenuation, contam 0.85, lum_z2 into x_E, x_E +0.05, the merged20 ramp,
   sharplib grid pooling (a93b1e7, no version bump). Eagle: revert to study switches, re-test inside the refit. Proposed
   default: revert all with B1 unless the owner wants one kept.
5. **Blur Meter line rules** (f987a62, 77ea12c; tuned on Case 9): revert until a static/moving tile test, keep MIN_TILES.

## C. After A and B: the one-shot Fusion refit (spike)

Eagle section 5: one ridge model of u from the frame's own readings, fitted jointly on in-burst pair rows (H, C, P, R
picks; focusdb verdict expansions out) and absolute rows (u_geo stacks, human-derived; N grades as ordinal check);
LOSO by scene; the `raw_cut` cutoff as the candidate absolute reading; limit `log2 hypot(F, airy) + BETA Ln` refitted on
the same scale. Kill rules: any set or ISO band paired CI below 0 vs merged14n; N sharp AUC < 0.74; > 10 % of
D > 6 px stack frames at sharp or likely. Report the order-stability table and the level checks (diag labels, N).

## Owner decisions (2026-10-24)

- B1: **physics patch** (b): edge sigma on the disc scale (D = 4 s), no se discount, hypot limit; new MODEL_V.
- B2: Blur Meter **off** by default.
- B3: rating mode **three-state again** (Box -> Subject -> Auto on M), as decided 2026-10-19.
- B4/B5: **keep all** untested inputs (Wiener attenuation, contam 0.85, lum_z2 into x_E, x_E +0.05, merged20 ramp,
  Blur Meter line rules, sharplib grid pooling) until the refit tests them.

## Owner pivot (2026-10-24, later)

- Merged: UI fixes (f0b81be), subject restart (fb73fc6), panel fit (7f2eddc), merged25 rule fixes (973e50a); sharplib C++17 default (5d7d033).
- eagle level study (3edd460): RAW Edge Width cannot carry the level; Joint Level proposed.
- Owner: "Joint Level is good, but maybe we can tap into the existing MTF measurement logic? ... For now drop the Pair Ratings,
  let's pivot to an MTF-like measurement system." Magpie reading: pair picks out of the fit; the score becomes a measured MTF
  against the system MTF (pitch, OLPF, diffraction, noise); validated on u_geo stacks, N grades and diag verdicts (checks only).
  eagle designs it: `notes/eagle/2026-10-24-mtf-score-design.md` (running). Joint Level parked behind it.
- Motion (2026-10-24): eagle designed Smear Check *(proposed)* (`notes/eagle/2026-10-24-motion-detector-design.md`). Owner:
  "Let's wait for MTF research." Not built; revisit with the MTF Score design (directional MTF). Meanwhile the coverage fix
  (motion cap on user box, subject zone, pair crops; branch sparrow-motion-coverage) goes ahead.
- Re-tune (owner, 2026-10-24): "Joint Level sounds good. Do an overall overview of the currently utilized protocols ... let's do
  a complete re-tune of the model. I'd like to start with something that would tell us what dominates in the frame - texture vs
  edges (vs completely unreadable, in which case - just mark it as soft). From there the model picks the readings which are the
  most attenuated to that path." eagle jobs: `notes/eagle/2026-10-24-protocol-audit.md` (audit, Content Router, per-path Joint
  Level; primary fit on u_geo + N, pair picks as held-out test, second arm with pair rows) and `notes/eagle/2026-10-24-wiener-review.md`
  (Box Shrink at high ISO; eyelash frame R52_0491). Open owner question: unreadable (soft) vs Empty Target (unrated).

## History rewrite (owner, 2026-10-24)

Owner: "Get these efforts over the finish line, after that - you're allowed to rewrite commits that Gemini wrote completely,
re-squash the changes as you see fit and write proper commits. For all 3 projects."
Ranges: magpie 5659309..e9bc7a7 (40 commits), sharplib a2a8c8f..a93b1e7 (7), crxfast 64ce4aa^..78504c6 (6).
Method (local only, never pushed): backup tag `pre-rewrite-2026-10-24` on each main; build squashed logical commits on a new
branch from each range base that reproduce the range's end tree exactly; replay our later commits with --rebase-merges; check
`git diff <old main> <new main>` is empty; then main moves (owner 2026-10-24: "move the main yourself, it's okay"). No identity changes (no GIT_AUTHOR_*); the commit
body names the original tool and dates.
Order: after the k = 1 revert, the eyelash debug and the re-tune build are merged.
- Joint Level v2 (2026-10-25, `notes/eagle/2026-10-25-joint-level-v2.md`): Line Width killed; Resolvable Blur per-frame ceiling
  adopted as candidate (owner: no fixed noise number); unreadable at most Soft (owner). Conflict: owner-sharp small eye boxes read
  Soft under every one-shot model. Owner: "Diag wins". eagle job `notes/eagle/2026-10-25-eye-box-conflict.md`: find the general
  mechanism the stacks and N miss (content-normalised readings); diag frames stay checks, passed as a by-product.
