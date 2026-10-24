# Eye-box grading result: candidate killed, main level holds

magpie, 2026-10-24. The owner graded the 29 portrait frames of `testsets/card-eyebox-2026-10-25` in a scratch viewer
(grades in `magpie-data/eyebox-grading/ratings.csv`, scorer `magpie-data/eyebox-grading/score.py`; per-frame grades stay
out of the repository). 28 of 29 graded (R52_1300 not graded). Owner: "None of the shots that I'd call very soft but a
lot of slight." Owner grades are human ground truth; the model levels are from eagle's `r_pick.out` (merged25-era main,
Joint Level v2, eye-box candidate = Content Augmentation + Band Ratio + Line Bound).

Grades used: sharp 15, slight (= Probably sharp) 11, of which 5 tagged motion; 2 tagged nosubject (AF box off the
subject), left out below. No soft or very soft grade.

| Model | exact level | within one level | owner-sharp read soft / very soft |
|---|---|---|---|
| main | 18/26 | 26/26 (100 %) | 0/15 |
| Joint Level v2 | 3/26 | 6/26 (23 %) | 12/15 (12 very soft) |
| candidate | 4/26 | 7/26 (27 %) | 12/15 (2 very soft) |

Pre-registered rule (eagle, 2026-10-25 note): accept at >= 80 % within one level and no owner-sharp frame very soft;
kill at >= 1/3 owner-sharp read soft or very soft. **Candidate: killed. Joint Level v2: killed.** Main passes.

Where main misses (all one level): 4 slight frames read Sharp (no motion tag), 4 slight frames read Soft (2 with
motion tag). The 3 motion frames main capped read Probably sharp, as the owner graded them. The 2 nosubject frames read
Soft; the right answer there is a target warning, not a level.

Consequences:
1. The eye-box conflict is settled by the owner's grades: the stacks / N-calibrated one-shot models are too strict on
   real portrait eye boxes at ISO 3200-12800. Re-tune work starts from main's level scale, not from Joint Level v2.
2. The open problem is the Sharp / Probably sharp boundary in both directions (8 of 26), plus motion frames that main
   drops to Soft instead of capping at Probably sharp. The 1/120 s 70-200 card (eagle job card2, running) is aimed at
   exactly this boundary.
3. Build plan of the eye-box note (Verified Line Width in C++, merged27 with the candidate level) is cancelled.
