# Low-ISO RAW path: INTERIM test on local labels (eagle, 2026-10-20)

**INTERIM. This is not the pre-registered test of `2026-10-20-lowiso-pairset.md` (5au).** The tranche-1 answers of set
`lowiso-raw-2026-10-20` were not read, scored or opened; they stay reserved for the single pre-registered test after
tranche 2.

Brief (magpie): with the owner's drives disconnected, make progress on the full-RAW-path decision below ISO 1600 using only
local labels. The owner: "Work with what we've got for now. Revive the old 854 image set if required." The 854 graded set is
therefore used here as supplementary labels, by owner decision.

Labels:
- The owner's pair picks (V1, V2, and the fit sets H, C, P, R) are **human**.
- The owner's frame grades (854 set G, near-miss set N) and level words on a reference stack (W) are **human**.
- The stage-B target (the R pair-fit u) is **human-derived**.
- Reference-frame choice (box proxy), registration and arm readings are machine output, **no label**.

## 1. Answer

1. **Below ISO 1600 the local labels add 9 decided pairs beyond V, and none of them separates any arm from the JPEG box.**
   - The 9 pairs are N grade pairs in 2 bursts at ISO 400. Every arm, J included, orders all 9 as the owner's grades do.
   - The 854 set has no pair below ISO 1600: its 50 frames there (4 bursts) are all graded sharp. This holds on the drive
     too, not only on the local disk.
   - Pooled V + N below 1600 (58 pairs, 15 bursts): A - J -5.2 [-14.3, +2.1], B - J -1.7 [-10.9, +4.7], C - J -5.2 [-14.8,
     +2.1]. These are V's numbers (-6.1, -2.0, -6.1) diluted by 9 concordant pairs. The discordant pairs, the only ones that
     move a difference, are V's alone: A +1 / -4, B +1 / -2, C +1 / -4.
2. **The pooled interim does not move the picture.** It deserves no weight beyond V's own. The decision stays where 5at left
   it: the JPEG box stays below ISO 1600, and the question waits for tranche 2 (the drive copy, 5au).
3. **Near the switch point (ISO 1600-3200), with every arm applied up to 3200 and refit (not pre-registered):**
   - On the held-out fit sets (346 pairs, 26 bursts) the JPEG box is level with the RAW Box: S - J -0.6 [-2.5, +1.9].
   - The candidate arms read A -1.2, B -2.0, C -1.4 against J. Every CI includes 0.
   - The grade pairs there (104 pairs, 5 bursts) favour the RAW side: S, A, B, C win 3 or 4 discordant pairs against J and
     lose none (3 bursts). That is 3 to 4 points, in 3 bursts.
   - So at 1600-3200 the JPEG box shows no advantage, and the RAW arms are interchangeable with the shipped RAW Box. This
     agrees with the switch at ISO 1600. It says nothing about the arms below 1600, where the JPEG box's lead comes from
     the tone of bright low-ISO scenes (5aq), a regime that 1600-3200 frames do not sample.

## 2. Label inventory (task 1)

Local means: the CR3 resolves on the local disk to a file of the same shoot. File names repeat across shoots, so a name match
in another shoot is not a match.

| source | label | frames | below ISO 1600 | ISO 1600 and above | local (below / above) | relation to merged14's fit rows | within-burst pairs made |
|---|---|---|---|---|---|---|---|
| G, the 854 set (park1 era, `G.csv`) | owner's grades sharp / slight / soft / very soft | 854 (519 / 178 / 127 / 30) | 50 in 4 bursts, all sharp | 804 (523 at 1600-3200 in 24 bursts, 281 above in 20) | 0 / 96 (87 in `shoots/park1`, 9 in validation copies) | 32 of the 96 local frames lie in R crops; no grade pair is a fit row | 101: 0 below 1600, 89 at 1600-3200, 12 above |
| N, near-miss grades (2026-10-12, `N.csv`) | owner's grades sharp / slight / soft | 208 (incl. the sensitivity burst) | 10 in 2 bursts (7 sharp, 3 slight) | 198 | 10 / 124 | 79 of the 134 local frames lie in R crops | 202: **9 below 1600**, 2 at 1600-3200, 191 above |
| W, level words on stack 9641-9670 | owner's words: 9655, 9656 sharp; 9654 likely; 9657 soft; 9653, 9658 very soft | 6 | 0 | 6 (ISO 2000) | 0 / 6 | set C scene b118 (fit) | 13 at 1600-3200 |
| V1 + V2 (validation, never fitted) | owner's pair picks | 97 judged frames, 72 decided pairs | 64 frames, **49 pairs**, 13 bursts | 33 frames, 23 pairs | all | never fitted | direct picks |
| Burst R52_0012-0024 labels (2026-10-17) | owner's ordinal words, judged on the subject | 13 | not established | not established | not resolved | - | 0 |
| Rater round 5 grades (2026-10-07) | owner's grades soft / mid / sharp on rater zone crops | 180 graded | 57 | 123 | 84 had local paths at the time (not re-resolved) | not in fit | 2 below 1600, 10 above; **not scored** |
| Rater rounds 3 and 4 (2026-10-07) | owner's picks of the right *reading* on a tile | 119 + 104 | round 3: 14 | round 3: 105 | - | not in fit | none: reading-vs-reading picks, no frame pair |
| Rj re-judge (2026-10-18) | owner's re-judged pairs | 9 judgements | 0 | all (H scenes) | all | repeats of H pairs | - |
| park1 anchor ratings | owner's ratings | - | - | - | - | - | **not read**: the files are `ratings_user*.csv` |
| park1 blind-rater ratings (stage 1 and 2, perched) | **agent** ratings | - | - | - | - | - | excluded: not human |
| lowiso-raw-2026-10-20, tranche 1 | owner's pair picks | 35 rows | - | - | - | - | **reserved, not read** |

Notes on the table:
- **G is mostly not local.** 754 of its 854 frames are on the offload drive only. The 4 field0925 rows have namesakes only
  on the 2026-10-16 card copy, which is another shoot, so they are left unresolved.
- **The R52_0012-0024 burst** was judged on the camera card 101EOSR5. No local card copy holds those names. The only local
  namesakes are in `stack0929` (2026-09-29, ISO 12800, Flexible Zone AF), and they are not shown to be the same burst.
- **Rater round 5:** the grades were given on the rater's zone crop, not on the AF box, and they give only 2 pairs below ISO
  1600. They are listed and not scored.
- **Record correction:** stack 9641-9670 is set C's b118 window (`100EOSR5/R52_9650+12`, card 2026-10-16, ISO 2000, f/5.6).
  The same file names exist in `cam0929-card1` (ISO 8000, f/14), in park1 and in a validation copy (`park1-b160`), all
  other shoots. The first pass of this run picked the cam0929 namesakes; the check against the EXIF ISO caught it.

## 3. Grade pairs (task 2)

Pair rule (the pair harness's, as the low-ISO builder uses it):
- Per graded burst, frames in time order, in windows of at most 12 frames. Only frames that resolve locally and carry a single
  camera AF box are used.
- The reference is the frame of the highest box proxy: the top-2 % squared Laplacian of the JPEG inside the AF box. It is
  label-free.
- The crop is pinned on the reference frame's AF box. `pairs.prepare` (part `af`) registers every frame; unregistered frames
  drop out.
- A pair is two registered frames of one window with different owner grades. y = 1 when frame a has the better grade.
- Result: 22 windows, 316 pairs. Below ISO 1600: 9 (N, park1 b246 and b251, ISO 400). At 1600-3200: 104 (G 89 in 3 bursts, N
  2, W 13). Above 3200: 203.

Held-out scoring of grade pairs:
- 18 of the 20 scored windows share frames, or the same physical burst, with a fit scene: R for G and N, C for W.
- Each such burst is scored with a fit that leaves out every fit scene of the same shoot whose frame numbers fall in the
  burst's range. That took 13 extra fits per arm.
- The other windows are scored with the all-rows fit, as V is.
- The bootstrap unit is the physical burst, not the window.

## 4. Interim test (task 3)

Harness:
- The 5ar / 5at harness unchanged: term set T8+td, 1/sqrt row weights, stage A and stage B refit leaving one scene out on H,
  C, P and R; V scored with the all-rows fit; paired burst bootstrap, 2000 draws.
- Arms as pre-registered (5au): J, S, A = E, B = E_jx2, C = E_pj50, below EXIF ISO 1600, read against J5's mu and sd.
- **Reproduction:** 2452 pick pairs. Fit sets below 1600: J 87.4, S 85.1, A 86.3, B 87.0, C 87.8. V below 1600: 73.5, 61.2,
  67.3, 71.4, 67.3. These are 5at's numbers exactly.

**INTERIM table, below ISO 1600** (agreement in %, pairs / bursts; differences paired against J):

| rows | J | S | A | B | C | S - J | A - J | B - J | C - J |
|---|---|---|---|---|---|---|---|---|---|
| fit sets, held out (262 / 29) | 87.4 | 85.1 | 86.3 | 87.0 | 87.8 | -2.3 [-5.0, +0.5] | -1.1 [-3.7, +1.2] | -0.4 [-3.2, +2.5] | +0.4 [-2.5, +2.9] |
| V (49 / 13) | 73.5 | 61.2 | 67.3 | 71.4 | 67.3 | -12.2 [-23.3, -2.7] | -6.1 [-16.7, +2.4] | -2.0 [-12.8, +5.4] | -6.1 [-17.3, +2.6] |
| N grades (9 / 2) | 100 | 100 | 100 | 100 | 100 | 0 | 0 | 0 | 0 |
| G grades | no pairs | | | | | | | | |
| **pooled V + N (58 / 15)** | 77.6 | 67.2 | 72.4 | 75.9 | 72.4 | -10.3 [-20.0, -1.9] | -5.2 [-14.3, +2.1] | -1.7 [-10.9, +4.7] | -5.2 [-14.8, +2.1] |

Discordant pairs against J (arm right / J right) below 1600:

| rows | S | A | B | C |
|---|---|---|---|---|
| fit sets | 5 / 11 | 5 / 8 | 8 / 9 | 9 / 8 |
| V | 0 / 6 | 1 / 4 | 1 / 2 | 1 / 4 |
| N | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |

Weight the interim deserves:
- **Zero beyond V below ISO 1600.** The added pairs are concordant for every arm, so they carry no information on an arm
  difference (d = q (1 - 2 pi), 5au). The pooled CI narrows only by dilution.
- **Grade pairs are easy pairs.**
  - Every arm agrees with 95 to 100 % of them, against 87 % on the fit-set picks at the same ISO.
  - Their discordant share is 0 to 4 %, against 5 to 8 % on direct picks (5au).
  - Per pair they resolve less than a direct pick.
- **Region mismatch.** The owner graded each frame on its own AF box (N: on the AF box, the subject zone or head / eye,
  depending on the burst). The pair is read on the reference frame's registered AF-box crop, so a frame whose box moved is
  read on another region than the one graded.
- **History of the 854 set.** The 854 set was used in older fits (merged10, merged11, the old noise table), not in merged14.
  The harness refits only on the picks of H, C, P and R. The arm constants (Exposure Tone curve, J5 mu and sd) are
  label-free. So no 854 grade enters a fit here.

At ISO 1600-3200 with the pre-registered switch (1600), the arms read the same shrink inputs, and they differ only through
their refit weights:
- grade pairs: A, B and C each lose 1 pair against J (-1.0);
- fit sets: within -0.9 to +0.3.

## 5. Near the switch point (task 4; not pre-registered)

Every arm applied up to ISO 3200 (cut 3201), refit the same way. ISO 1600-3200:

| rows | J | S | A | B | C | S - J | A - J | B - J | C - J |
|---|---|---|---|---|---|---|---|---|---|
| fit sets, held out (346 / 26) | 87.9 | 87.3 | 86.7 | 85.8 | 86.4 | -0.6 [-2.5, +1.9] | -1.2 [-3.1, +1.3] | -2.0 [-3.9, +0.6] | -1.4 [-2.8, +0.4] |
| discordant, arm right / J right | | | | | | 8 / 10 | 6 / 10 | 7 / 14 | 6 / 11 |
| grades G + N + W (104 / 5) | 95.2 | 99.0 | 98.1 | 99.0 | 98.1 | +3.8 [+1.9, +5.9] | +2.9 [+0.0, +5.0] | +3.8 [+0.0, +9.8] | +2.9 [+0.0, +5.0] |
| discordant, arm right / J right | | | | | | 4 / 0 | 3 / 0 | 4 / 0 | 3 / 0 |
| V (7 / 2) | 71.4 | 85.7 | 85.7 | 57.1 | 71.4 | one pair each way | | | |

Reading:
- **No JPEG-box advantage at 1600-3200.** This matches 5ao, where the JPEG box in the main model read -1.7 at 1600-3200.
- **The RAW-only arms sit at or below the shipped RAW Box there:** -0.6 to -1.5 against S on the fit sets, level on the
  grades.
- The 4 grade-pair wins come from 3 G bursts (ISO 1600, 2500, 3200), so the +2.9 to +3.8 has a 3-burst basis.
- With the switch at 3201, the arms below 1600 move by one V pair at most (V: A -6.1, B -4.1, C -4.1; fit sets A -1.1, B
  0.0, C -0.4).
- **What the 1600-3200 band can tell about the arms below 1600: little.**
  - The JPEG box's lead below 1600 sits in field bursts where the Scoring Tone lifts the crop by half a stop or more (5aq:
    +11.1 there, +2.2 elsewhere).
  - At 1600-3200 that regime is rare, because exposure is shorter and scenes are darker relative to clip (inferred, not
    measured here).
  - Agreement there therefore does not transfer.

The full 854 set after a drive copy, estimated from `G.csv` (no pixels read):
- below 1600: still 0 pairs;
- at 1600-3200: about 1220 within-window grade pairs in 19 bursts;
- at the local yield (89 of the 165 local single-box window pairs survive registration, 54 %; the single-box filter
  lowers it further) and the local discordant share (4 of 104, 3.8 %): at most about 660 scored pairs and 25 discordant
  pairs.
That would resolve about +-4 points at 1600-3200 (5au's sizing: 41 decided discordant pairs for 80 % power at 3 points). It is
a check of the switch point, not of the RAW path below 1600. Most of those bursts are R scenes and must be scored with those
scenes left out, as here.

## 6. Recommendation

1. **No change.** Keep the camera JPEG box below ISO 1600. Keep the switch at 1600; nothing here argues for moving it.
2. **The decision still needs tranche 2.** The local labels cannot supply low-ISO discordant pairs:
   - the 854 set has none below 1600 even on the drive;
   - N has 9 concordant ones.
3. **When the drive is back,** if a switch-point check is wanted, score the full 854 set at 1600-3200 with this harness. It is
   cheap: about 660 scored pairs, no owner time. Label it as grade pairs, apart from the picks.
4. **The tranche-1 answers stay unread** until tranche 2 is rated.

## 7. Checked, derived, guessed

- **Checked numerically:**
  - the reproduction of 5at (all ten numbers);
  - the inventory counts;
  - local resolution by shoot, with EXIF ISO checked against the tables;
  - registration of the 22 windows;
  - the held-out scene exclusion (18 of 20 windows, 13 extra fits);
  - every table and discordant count above.
- **Derived:** d = q (1 - 2 pi): pairs that every arm orders alike cannot move a difference (5au).
- **Estimated:** the full-854 yield at 1600-3200 (pair count from `G.csv`; yield and discordant share taken from the local
  windows).
- **Inferred, not measured:** the reason the tone regime of 5aq is rare at 1600-3200.
- **Not established:** the ISO and location of burst R52_0012-0024.

## 8. Files

Prototypes (PROTOTYPE, not runtime code; ruff formatted):
- `notes/eagle/proto/2026-10-20-li-inventory.py`: the inventory of G and N by ISO band, with local resolution by shoot. It
  writes `graded_rows.json`, the stack words W included.
- `notes/eagle/proto/2026-10-20-li-pairs.py`: graded windows, registration by `pairs.prepare` on the reference AF box, and the
  grade pairs.
- `notes/eagle/proto/2026-10-20-li-score.py`: the oj-score records plus the pre-registered arms per frame
  (`build_lowiso_set.score_job`). It scores pick sets and graded windows. `--arm-iso-max` (default 3201) also keeps the arms
  at 1600-3200.
- `notes/eagle/proto/2026-10-20-li-eval.py`: the harness on picks plus grade pairs, with per-burst held-out fits for grade
  pairs in fit scenes. `--cut 1600` gives the interim, `--cut 3201` the switch-point check.

Scratch: `<magpie-data>/eagle-interim/` (label copies, caches, outputs; kept for magpie's review, delete after).

Rerun (local roots of `testsets/_copies/ROOTS.md`, cores 8-11):
1. Copy `G.csv`, `N.csv`, the picks copies and a list of local CR3 paths into the work folder.
2. Run `li-inventory.py WORK`.
3. Run `li-pairs.py items | register | pairs`.
4. Run `li-score.py` on H, C, P, R, V1, V2 (two processes, about 12 min) and on `--graded registered.json`.
5. Merge the caches. Graded keys become `<set>|graded/<id>+0|<crop>`.
6. Run `li-eval.py --cut 1600` and `--cut 3201` with `M14_TERMS=T8+td M14_WEIGHT=sqrt`.
