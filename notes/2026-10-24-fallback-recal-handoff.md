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
