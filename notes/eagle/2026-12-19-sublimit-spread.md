# Spreading S below the limit: pre-registered kill test and design (eagle, 2026-12-19)

Brief (magpie, owner question 2026-12-19): "can we tighten up the scoring for these? So the frames get a lower rating while
keeping their levels?" Frames with u < u_lim all read S = 100 and tie (rank 1). Proposal under test: spread them over the top
of the Sharp band (S in [74, 100]) by their own sub-limit reading, so no frame changes level and nothing with u >= u_lim moves.
Labels: the owner's pair picks (human). Everything else here is agent work.

## 1. Pre-registration (written 2026-12-19 before any number of this test was read)

Data. validate.py of main 287f18b (worktree web-small-1), recomputed from the RAWs into a new scratch folder
(magpie-data/eagle-ties/pairs-main), sets H, C, P with validate.py's read rules (read_picks: undo, rerate, last judgement wins,
owner exclusions, skipped frames). A thin wrapper (notes/eagle/proto/2026-12-19-sublimit-run.py) calls validate.main() unchanged
and only copies each crop's level inputs (the merged feats) into the stored frame, so the sub-limit uncertainty can be read
later; S, e and the ranks are validate's own.

Population T (the tied pairs). Decided pairs (pick L or R; T answers dropped as validate does) whose two frames both have
s_crop == 100 exactly (so e_crop = u - u_lim <= 0 on both, not capped, not unrated).

Reading. e = e_crop = u - u_lim (log2 sensor px; u the level v3 blur, u_lim the frame's own limit). Lower e = sharper.
Pair score: 1 when the owner's pick has the lower e, 0 when higher, 0.5 when |e_a - e_b| < 1e-6 (the floor / grid-edge ties).

Cells. Sets H, C-full, C-gap (kind gap = mode gapbl), P; ISO bands <1600, 1600-<6400, >=6400 (validate.BANDS); and all of T.

CI. Scene-level bootstrap (validate.assign_scenes, SCENE_GAP_MIN 0.4 min; an inferred scene, not a label), 10000 draws,
percentile 95 %, seed 20261219. Burst-level CI printed beside it, not decisive.

Stop rule. Count T first. A cell is testable only with >= 20 pairs and >= 3 scenes. If all of T has < 20 pairs: say so and stop.

Kill rule (decisive, primary reading e only).
- PASS: the scene CI of all of T lies above 50 %, AND every testable set cell and every testable ISO-band cell has its scene CI
  lower bound above 50 %.
- FAIL: anything else. A cell whose point estimate is below 50 % is reported as harm. A partial pass (some cells pass, others
  do not) is a FAIL for shipping; spreading only in the passing regime would be a post-hoc forking path and is not proposed
  from this test.

Secondary (descriptive only, cannot rescue a FAIL): (a) order by u alone (u_lim moves only with Ln within a burst);
(b) the resolvability split: agreement on T pairs whose |e_a - e_b| exceeds the pair's combined posterior sd
sqrt(sd_a^2 + sd_b^2) against the rest, sd from the frame's own level v3 posterior (or the RAW Edge Width line's sd when that
bound binds); (c) the margin order z = e / sd.


### 1a. Amendment (2026-12-19, written while the recompute was still scoring, before any number of the test was read)

- Clamp ties. When the RAW Edge Width bound binds at the calibration floor (u = u_floor = log2 hypot(0.9, 0.6 airy), set by the
  aperture alone), two frames can share u exactly and differ in e only through BETA (Ln_a - Ln_b), i.e. noise-reading jitter,
  not blur. Primary pair score: 0.5 when |u_a - u_b| < 1e-6 OR |e_a - e_b| < 1e-6; otherwise as above. Report T by binding class
  first (both frames at u_floor, one, neither). Any mapping proposed later must keep clamp-tied frames tied.
- Few scenes. Each cell also lists its per-scene agreement; a testable cell does not pass when dropping any one scene puts its
  point estimate at or below 50 % (leave-one-scene-out), in addition to the CI rule.
- Gates before reading: no burst left out for missing frames in run.log; level v3 replicated from the stored crop inputs must
  match s_crop and e_crop on every frame of T (parity), else stop.

## 2. Result (read 2026-12-19 after the gates)

Gates: no burst left out (run.log), validate reproduces 1142.0/1478 (77.3 %, all sets, ties 0.5; KNOWLEDGE 00.6-19 had 1142);
level v3 replicated from the stored crop inputs matches s_crop and e_crop on all 789 scored crop frames (all 789 carry the stored inputs; parity 0 bad).
Exact S ties among the 1478 pairs: 25 (16 at 100, 7 at 28 = the smear floor, 2 at 89.34); 169 pairs hold an unrated frame.
Run: main 287f18b, pairscore ps14|t37|merged38+v3:split,content,ew,smear,unmeas,diffr,rd|g27|rgd7, scratch
magpie-data/eagle-ties/pairs-main (scores.json, validate.md, test.json).

- Frames at S = 100 among the 789 scored pair-crop frames: 41 (5 %); their e = u - u_lim: min -0.545, p10 -0.27, median -0.074,
  p90 -0.011 log2 px.
- T (decided owner pairs, both frames at S = 100): 16 of 1478. H 1, C-full 0, C-gap 12, P 3. ISO <1600 7, 1600-5000 3,
  >=6400 6. 7 inferred scenes, 10 bursts. Binding class: both at u_floor 2 pairs (both tie on u: 0.5), one 1, neither 13.
- STOP RULE FIRES: 16 < 20 pairs, and no set or ISO cell reaches 20 pairs and 3 scenes. No CI is reported as a verdict.
- Descriptive only (not a test): 11 agree, 3 disagree, 2 clamp ties (point 75 %; exact sign test on the 14 untied pairs
  p = 0.057 two-sided, pairs not independent: 10 bursts). Suggestive, underpowered. 12 of 16 are C-gap rows (over-sample easy
  pairs, handoff 2.2); 2 of the 3 disagreements are at ISO 10000 and 25600. Ordering by u alone gives the same 16 verdicts.
- Resolvability (secondary b): |e_a - e_b| median 0.052 log2 px (p90 0.21); the pair's combined posterior sd median 0.64
  log2 px (p10 0.59): 0 of 16 pairs exceed it, yet 11 of 14 untied pairs agree. The level v3 sd is the scatter of the absolute
  calibration lines across scenes; within a burst most of it is shared (same content, same lens), so it is the wrong sigma for
  a within-burst margin. No one-shot within-burst sigma exists in level v3 today; a margin in units of the posterior sd would
  flatten every one of these pairs.
- Coverage: the pair crops barely sample the owner's case (41 of 789 crop frames at S 100) against 877-1076 frames at S 100 on
  the rated shoots (KNOWLEDGE 00.6-6).

## 3. Design note for magpie (no mapping is proposed: the test stopped)

- No monotone S(u) can make sub-limit frames read below 100 while a frame at u = u_lim keeps 100: the sharper frame would read
  lower (a rank inversion against rank = S). The only order-consistent forms compress the top of the Sharp band (frames with
  0 <= e < log2(100/74) = 0.434 lose S but keep their level) or shift the limit with the bands. Either departs from "nothing with
  u >= u_lim moves"; the owner would have to accept that the 74-100 values of today's above-limit frames move down.
- Any monotone map in e breaks exactly today's 100-ties and no other pair order, so the order test above is the test of every
  such map. A margin form (e / sd) is not monotone in e and would reorder frames above the limit too.
- What would decide it: an owner pick session on S = 100 ties (blind picksheet, magpie-harness), low and mid ISO, pre-registered
  with this note's rules; >= 20 pairs per cell over >= 3 scenes, ideally >= 60 pairs over >= 6 scenes in all.
