# Fallback recalibration spike: handoff (sparrow, unfinished)

Branch sparrow-fallback-recal. Throwaway scripts in analysis-scripts/fallback/ (fbcommon, collect, testload, view_test, explore, fit, evaltest). No runtime file changed, no version bump.

Pipeline: af.sh / py.sh wrappers in the scratch folder (sparrow-fallback-recal under magpie-data) run af_field first pass per shoot, then collect.py writes records.json, fit.py fits, evaltest.py scores the owner-graded test folders.

Sample result (card-102EOSR5, park30sep, cam0929-card1; 637 fit rows, 113 scenes; scene = folder/burst): held-out rmse of the ridge 0.28 vs 0.85 for the burst-median u_sb on the same rows. On the owner test frames the fallback frames got worse: owner-sharp read Soft/Very soft went 1 -> 6 of 6 (u 0.7-0.9 -> 1.0-1.3, S about 50 -> about 42). Kill rule (owner-sharp Soft count must drop) fires on the sample fit.

Not done: full fit on card-100/101 and park1 (batch2 was running; folders fit_card-10*EOSR5 under the scratch dir), diag folder, N AUC, validate.py order table, level shares on the large sample.
Note: highiso shoot gives 0 rated frames (21 AF points, no single box, no subject).
