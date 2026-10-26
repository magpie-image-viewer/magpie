# Session handoff, 2026-10-26 (magpie)

Main at the end of the session: see `git log --oneline -20`. The libraries were rebuilt in place: crxfast 80fa875 (bounds fixes) and sharplib ff800e5 (`sharp_measure_tile`, ABI 4).

## Shipped today (owner decisions in quotes)

| Merge | What | Owner |
|---|---|---|
| fbf1737 | merged30: level v3 on by default; burst rank = shown S (competition rank, ties share, no tiebreak) | "Single shot algos only. 100% for all frames is acceptable." / "Merge it." |
| 3c51d3e | user fusion sliders, Weight Page, endpoints retired | "Retire the user sliders for fusion score." |
| 1fa5f24, 06fa9a1 | Case 6 tie OK; Case 2 strict 0609 > 0608 | "Case 6 - tie okay, Case 2 - 0609 is indeed cleaner." |
| 51000b9 | bad files become error rows; per-task deadline; pool restart on worker crash; tools/check_bad_files.py | "corrupted cr3 files taking down the whole viewer - should not happen" |
| crxfast 80fa875 | heap overflow in readQP and signed overflow in linedec fixed | (same) |
| 9f5508c | merged31 EpK: KD_LIM 0.42 (derived), ew floor censored in the posterior, NaN Box Edges cap | "go with all three. We'll try to deal with the weirdness on a case by case." |
| fbaae5a | mg_tile75 column (the Box Edges value the score read); v3 no-edge cap names its reason | display only |
| c14173d | clean exit on a bad MAGPIE_LEVEL; RAW Detail rows off in Subject mode with no subject; 1366 px Algorithms values | display only |
| 1915ad3 | tools/smoke_start.py (required start check, DEVELOPMENT.md); check_target_rows no longer waits on idle registration | environment |
| merged32 | two-pass Box Edges (120 + 240 px tiles), levelv3 Box Edges lines refitted on u_geo; CACHE_V c27, GATE_V g23 | "Two boxes - okay" |

## Numbers at merged32 (recomputed from the RAWs, validate.py, 1478 pairs H/C/P, rank by S, ties 0.5)

- Pair agreement 1139.5/1478 (77.10 %). The m27-1 order of merged29 had 87.08 %; the drop came with the owner's rank = score rule (merged30: 76.69 %).
- Eyes 21/26 within one level, owner-sharp eyes Soft or worse 0/15. Card rule PASS. N AUC 0.774.
- Diag: Cases 2-7 and 9 pass; Case 8 (0031 = 51) is the known failure.
- Shares on the six rated shoots: 44.6 / 14.3 / 19.9 / 21.2 (sharp / likely / soft / very soft). The owner accepted the physics limit over the old 5/15/35/45 target.
- First pass +25 % from the second tile pass (bif 116 frames: 18 s to 22.5 s). code-hawk candidate.

## Open for the owner

1. Edge Capture (notes/eagle/2026-10-26-case-0504-0505.md): a fixed AF box catches a high-contrast edge (jaw on shirt) when the subject moves, and Box Edges / RAW Edge Width read it instead of the eye. 23 % of a 145-frame sample are border-sensitive. Fixes need decisions:
   - (a) register the box on the same subject content within a burst. Does that fit the one-shot rule?
   - (b) Border Taper in sharplib. The pair sets cannot see it, so it needs ~10 moving-subject bursts with ~6 owner pairs each on AF-box rows.
2. R52_2706 (underexposed, JPEG tone range 5) reads 100 Sharp from a 4-tile RAW Box reading. Is that right by eye?
3. sharplib `core.hooksPath` was set and then unset by an agent running tools/install_hooks.py in a worktree. Its previous value is unknown. Run `python tools/install_hooks.py` in sharplib if the hooks should be on.

## Still known

- H set agreement is the weak cell (74 %).
- The heat map shows the single-pass es_q75.
- 65 N-set frame files are missing at their listed path (levelcheck "n" row).
- Case 8 fails.
- The f/2.8 eye under-read in Box Edges is still there (content or lens); a face-print through-focus stack would settle it (spec in notes/eagle/2026-10-26-box-edges-dof.md section 4).
4. Convention gap (follow-up): field/cppbox.py raises RuntimeError when `sharp_measure_tile` is missing. CLAUDE.md says newer exports are probed with hasattr so an older ABI-4 build still starts. The in-place sharplib build has the export, so nothing breaks today; a fallback to single-pass (with a greyed note) would restore the convention.
