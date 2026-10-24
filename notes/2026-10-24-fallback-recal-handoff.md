# Fallback recalibration spike: handoff (sparrow, unfinished)

Branch sparrow-fallback-recal. Throwaway scripts in analysis-scripts/fallback/ (fbcommon, collect, testload, view_test, explore, fit, evaltest). No runtime file changed, no version bump.

Pipeline: af.sh / py.sh wrappers in the scratch folder (sparrow-fallback-recal under magpie-data) run af_field first pass per shoot, then collect.py writes records.json, fit.py fits, evaltest.py scores the owner-graded test folders.

Sample result (card-102EOSR5, park30sep, cam0929-card1; 637 fit rows, 113 scenes; scene = folder/burst): held-out rmse of the ridge 0.28 vs 0.85 for the burst-median u_sb on the same rows. On the owner test frames the fallback frames got worse: owner-sharp read Soft/Very soft went 1 -> 6 of 6 (u 0.7-0.9 -> 1.0-1.3, S about 50 -> about 42). Kill rule (owner-sharp Soft count must drop) fires on the sample fit.

Not done: full fit on card-100/101 and park1 (batch2 was running; folders fit_card-10*EOSR5 under the scratch dir), diag folder, N AUC, validate.py order table, level shares on the large sample.
Note: highiso shoot gives 0 rated frames (21 AF points, no single box, no subject).

## Follow-up round (burst dependence of the fallback level)

Branch rebased onto main (merged26) first: the first round ran on merged24 (the worktree base was older than main). fbcommon.levels_of updated to merged26 caps (at most likely, no graded penalty). Test folders rescored: 0 runtime mismatches.

Scripts: cardshift.py (card.json/card_digital.json of eagle-card2 through burst_explain over the real burst and alone), cardreport.py, evalone.py, featdiff.py. Output in the scratch folder: cardshift.json.

Numbers: see the report of this round. Short form: edge path is burst-independent (0 of 2462 frames change any value); fallback path 110 of 297 frames change level between real burst and alone. The stored eagle card features lack lum_z2_log10, which merged._box_z uses to fill the missing z_x_E of a fallback frame; the viewer pass has it. Swapping that one reading moves 102/R52_1071 alone from u 0.745 (S 52.8) to 1.548 (S 30.2), so eagle's card S 20-39 and the test-folder S 48-54 differ by features, not by burst membership.

Where pair crops always take the fallback path: pairscore feats carry no ew_* fields (field/pairscore.py), so every frame of the pair tables (validate.py sets H, C, P) is rated on u_sb: s_crop, p_lvl_crop and level_crop in validate.py, and anything that shows an absolute S or level for a pair crop. The logit/rank is unaffected by a fallback change.

## Round 3 (2026-10-24): path hygiene, feature-producer audit, one-shot fallback on viewer-pass features

Scripts in `analysis-scripts/fallback/` read every location from `MAGPIE_DATA`, `MAGPIE_FALLBACK_WORK` (spike scratch) and
`EAGLE_CARD2` (`envpaths.py`); no default, a clear exit message when one is unset.

### Producers of the features dict (path:line, merged26)

All rows go through `rawgate.merged_inputs` (field/rawgate.py:731-798), which fills every field from row columns: `lum_z2_log10` :778-786,
`x_E`/`ew_s`/`ew_se`/`ew_state` :769-772 (raw_ew_*), `sn_ref` :754, `airy` :797, `l_lens` :776-777 (column `l_lens`; no code writes it, so
it is 0.0 everywhere), `box_mb`/`box_es_dirs` :774-776. `add_to_row` (rawgate.py:566-594) still computes RAW Detail through `features()`
(:493); its docstring ("No RAW Detail is computed") is stale.

| Producer | Where | lum_z2 | ew_s/se/state, x_E | sn_ref | airy | l_lens | box_mb / box_es_dirs | Scoring call |
|---|---|---|---|---|---|---|---|---|
| AF-box rows (viewer pass, af_field) | rawgate.py:944 in score_frames (:845); af_viewer.py:2947, score_target.py:160, af_field.py:190,215 | yes | yes | yes | yes | 0 | yes | burst_explain per burst (:947) |
| Subject rows | track.measure row_out (track.py:2068) -> fa_sm_row (track.py:2186) -> subject_target.py:87 -> score_frames | yes | yes (mask window) | yes (frame line kept, rawgate.py ~905) | yes | 0 | yes (track.py:2046-2052) | burst_explain per burst |
| track.measure (tracked box, zone, trackjob.py:44) | track.py:2078, 2118 | yes | yes | yes | yes | 0 | yes | explain alone |
| pairscore crops | pairscore.py:193-206 (hand-built dict from the measure result m and ro) | NO | x_E only; ew_s, ew_se, ew_state NO | yes | yes | NO (merged reads 0) | yes | burst_explain over the crops (:276, :288), explain alone as base |
| libview.merged_view | libview.py:775 (raw_for_view :736-744 computes lum fresh when missing) | yes | yes | yes | yes | 0 | yes | ex from burst, else explain alone (:779) |
| librows.inputs | librows.py:160 | yes | yes | yes | yes | 0 | yes | ex from burst, else explain alone (:556) |
| librows.zone_inputs (Subject Fusion zone Details) | librows.py:164-181, fed by fa_sm_* (af_viewer.py:7170-7181) | NO | x_E only | yes | yes | NO | NO | explain alone (:556) |
| af_viewer previews | af_viewer.py:7553 (alone), :8003 (burst_explain) | yes | yes | yes | yes | 0 | yes | as stated |
| J5 | not a producer: merged.which (merged.py:518) switches a frame to J5 when sn_ref is None; fa_p, fa_tile75 only, no S | n/a | n/a | n/a | n/a | n/a | n/a | n/a |

Same frame, different level than the viewer's AF-box row: pairscore crops (no ew_*: always fallback path, no lum_z2), zone_inputs (no
ew_*, no lum_z2, no box_mb, so no smear cap), and every "explain alone" call on a fallback-path frame (C = 0, own medians) against the
burst row. The edge path is burst-independent.

### merged.py:16 against `_box_z`

merged.py:16 says RAW Detail has no weight (since 4ff8c92, merged12, 2026-10-18). `_box_z` (merged.py:521-558) reads `lum_z2_log10`:
x_E None and z2 known -> z_x_E = clip((z2-0.80)/0.46, -2, 3) (merged.py:545-546); x_E known and ramp > 0 -> zx += 0.15 ramp z2_std (:549-552).
Added by e61adc4 (2026-10-22 02:30, merged17, "gated lum_z2 fallback", the x_E None branch), restructured by c5b4a01 (2026-10-22 04:16,
merged20, the ramp term and the current form). The docstring was not updated. The x_E filled from z2 enters Stage B (u_hat), so it moves
u_sb of fallback frames.

### One-shot fallback on viewer-pass features

`viewerpass.py` (fit_* = af_field first passes of whole folders, test_* = owner-graded test copies); output kept in the scratch folder
(viewerpass.out). fit_card-101EOSR5 and park1 were killed incomplete and have no records; fit_highiso has no single-box frames.
