# One-shot refit spike and merged27 build round: handoff

sparrow, 2026-10-25. Branch `sparrow-oneshot-refit`, from main b195d32. Agent measurements, not owner ratings.

## Commits

- 7db5837: feature parity for pair crops and zones (`rawgate.PARITY_KEYS`, `parity_inputs`), `pairscore.SCORE_V` ps12, `track.VERSION` t33, `librows.py`, spike scripts in `analysis-scripts/oneshot/`.
- b535ab7: A0 order sign fix in `nearmiss.py` and `diagcases.py`.
- 4394322: merged27. Diffstat against b195d32: 18 files, +1455/-39.
- 6625faf: Order Stability tables of Band Ratio D and A5 (analysis only).
- 8e130d6: WIP `analysis-scripts/oneshot/refit_r.py` (Job 4 rank refit, written, never run; stopped by the owner).

## merged27 (4394322)

- `field/merged.py`: new `_stage_b(mf, uw)`; new `own_uhat(f, uw=None)` (frame's own blur from its own readings, no burst medians); the `burst_explain` fallback uses `own_uhat(f_k, uw)`; `MODEL_V = 'merged27'`.
- The rank path (`mg_rank`, `logit`, `p_blur3`) is unchanged (burst-centred, order only, never enters S or the level). The lum_z2 fill, ramp and xe_plus are unchanged. A2 (ridge refit) rejected as briefed.
- `docs/viewer/ALGORITHMS.md` (Fusion Score row) and `docs/STATUS.md` (level section, version table) updated.
- `analysis-scripts/oneshot/verify27.py` (new).

## Step 2 numbers

- Alone vs burst: `verify27.py` over 4746 rated records, 0 assertion failures. Asserts merged27 level and S equal A1 and equal `merged.explain` of the frame alone, and that `logit` and `mg_rank` equal `records_m26.json`.
- Level changes, merged26 (A0, in burst) vs merged27: 132 of 402 fallback frames changed level, equal to the A1 count. By folder: card-101 76, card-100 22, park1 14, card-102 8, park30sep 3, cam0929-card1 3, test_bursts (eyebox) 1, c2b101 3, c2b102 2, others 0.
- Level shares on 4172 shoot frames: 54.2/15.9/9.0/20.9 (merged26) to 54.5/16.9/9.1/19.6 (merged27).
- Owner card2 grades: exact 14, within-1 28 of 30, unchanged.
- Diag cases: levels identical to A0. Pre-existing FAILs 0805, 1145, 1262 unchanged. Order rows: 1262>1261 failed under A0 `logit`, passed under the one-shot arms; 0609>0608 passed under A0, failed under the arms (near-tie).

## Viewer check

Scratch viewer from the worktree, port 8101 (PID 318207, stopped), folder `testsets/card2-bursts-2026-10-24/102EOSR5`: `R52_1071` is likely, S 52.76, `mg_uabs` 0.745, `mg_uhat` 0.636 (merged26: 56.92). `/api/libview/rows` reports merged27. A pair-crop or zone row was NOT checked in the viewer (unverified); parity is covered only by the script checks.

## Checks

py_compile OK; `tools/check_imports.py` OK; ruff on `field/merged.py` 17 findings, same as main.

## Woodpecker test plan

Worktree `/home/yaro/personal-repos/r52-viewer/magpie/.claude/worktrees/agent-a6a9c9110111b6fda`; scratch viewer on a port in 8110-8119 with scratch `--state-dir` and `--ratings`, folder `testsets/card2-bursts-2026-10-24/102EOSR5`. Expect: R52_1071 likely, S about 52.8; same level alone and in burst; `/api/libview/rows` model merged27; stored level equals `merged.explain` of the frame alone; also open a pair crop or zone row and compare with the same frame's whole-frame row (not yet checked).

## Job 3 (delivered)

mg_rank 1282/1478 (86.74 %), top-5 310/348. Band Ratio D at chance (50.5 % / 49.7 %). A5 83.63 %, 19 top-5 flips; A5b 87.21 %, 0 top-5 flips.

## Job 4 (stopped)

Plan: arms R0 (A5b), R1 (Stage A refit with Band Ratio in place of tdf/tdm), R2 (R1 plus own z), R3 (R1 without les); leave-one-scene-out; tests on H/C/P, N, portrait and BIF bursts, diag. Script `refit_r.py` exists, unrun. Caveat: it fits on pair rows H/C/P/R, not eagle's focusdb sequences. No numbers.

## Unverified

Viewer check covers one frame; no pair-crop/zone viewer row; `refit_r.py` never run; merged27 levels not compared to the merged26 viewer cache beyond the counts above.
