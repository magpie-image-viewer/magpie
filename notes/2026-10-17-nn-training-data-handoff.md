# NN sharpness scorer: training data handoff (2026-10-17)

Written 2026-10-17 by the Magpie lead for the NN training agent. Read it with `notes/2026-10-15-nn-problem-statement.md`
(task, physics, evaluation protocol) and `notes/2026-10-15-nn-v2-handoff.md` (budget and runtime rules); this note only
lists the data and labels that exist now and what changed in how they may be used. Paths use `<magpie>` (the
repository), `<magpie-data>` (the data folder next to it) and `<card>` (the camera card; its frames are now copied, see below; its DCIM
folders `100EOSR5` and `101EOSR5`). Marks: **human** (the owner's own judgement), **agent** (made by a Claude agent),
**measured**.

### Raw-frame location (updated 2026-10-17)

The card frames used by sets C and P were copied, whole bursts, to the second external SSD (`<ssd>` = the volume
labelled 6AF8-F29F) under `2026-October-16-card/100EOSR5` and `101EOSR5`: 59 bursts, 2014 CR3 files, SHA-256 verified
against the card. The `*-ssd.json` pair sets point there. Burst keys (`101EOSR5/R52_4891.CR3+12`) are unchanged, so the
`picks.csv` files need no remapping; the owner's pair viewers now run from the `*-ssd.json` sets.

## 1. Ground-truth policy (the owner's decisions, 2026-10-17)

- **Pair ratings are the ground truth.** The owner: "skip the old 854 image set, drop its ratings entirely. Rely on the
  sharpness data that we got from the pair ratings as those are gonna be A LOT more reliable as they were taken in a very
  controlled env."
- **The 854-frame graded set (`G.csv`, park1 era) is retired.** Do not train, tune, early-stop or report on it.
- **The near-miss grades of 2026-10-12 stay allowed** (the owner: "Yes, you can use the ratings from 10-12").
- The R52_0012..0024 burst labels (`notes/2026-10-17-burst-r52-0012-user-labels.md`) are **human** ordinal labels; use
  them as a check, not for training.
- Raw files, cards and SSDs are read only. Never write next to a CR3.

## 2. The data sets

| Set | Where (picks / labels) | Raw frames | Bursts | Rows | Label | Notes |
|---|---|---|---|---|---|---|
| H: high-ISO stacks (2026-10-14) | `<magpie-data>/pairs-hiiso-state4/picks.csv`; also **agent** physical labels `<magpie-data>/pair-sets/hiiso-2026-10-14-labels.csv` (`c_px_signed`: the blur disc from the focus geometry, not the owner's) | SSD `6AF8-F29F/2026-October-13-14` (paths in `pair-sets/hiiso-2026-10-14.json`) | 22 | 1855 (595 anchor rows, 159 `top` rows, 37 undo) | **human** pairs | All ISO >= 6400; about **6 distinct scenes**, the series cycle ISO 12800 / 25600 / 51200 / 6400 (inferred by eagle) |
| C: card focus stacks (2026-10-16 shoot, rated 2026-10-17) | `<magpie-data>/pairs-card1017-state/picks.csv` | `<ssd>/2026-October-16-card/`, paths in `<magpie-data>/pair-sets/card-2026-10-17-ssd.json` (45 items, 12-frame windows; the older `card-2026-10-17.json` points at the card) | 45 (43 rated, 2 skipped) | 507 (222 anchor rows, 8 undo, 2 `unratable`) | **human** pairs | 11 scenes, one lens (RF 70-200 + 2x, 400 mm, mostly f/5.6), ISO 100-25600 (see 2.2) |
| N: near-miss grades (2026-10-12) | `<magpie-data>/_scratch/nn-design/tables/N.csv`; source `ratings_rate.csv` of the rate-viewer session (see `notes/2026-10-12-raw-signal-for-algos.md` section 9) | `$MAGPIE_RAWS/shoots/...` (paths in `pair-sets/rate-2026-10.json`) | 13 main + 1 sensitivity | 200 graded frames (sharp 137, slight 59, soft 4) | **human** absolute grades | Exclusions per the note (bursts 03, 11; motion / nosubject frames) |
| P: AF-pulse bursts | `<magpie-data>/pair-sets/afpulse-2026-10-17-ssd.json` (19 items, 227 frames; the older `afpulse-2026-10-17.json` points at the card); picks in `<magpie-data>/pairs-afpulse-state/picks.csv` | the 6AF8 SSD (`<ssd>`) | 19 (12 usable) | 6-answer gap mode, rated 2026-10-17 | **human** pairs | Field bursts where the AF pulsed by >= 3 px of blur; for ranking only, never for the absolute level |

### 2.1 Set C in detail

- **37 bursts in Gap Pairs mode** (126 rows, `mode=gapbl`): an early version of the rule, 3 to 6 answers per burst,
  pairs chosen by the largest **Band Ladder** gap, stopped after 3 agreements in a row. Band Ladder agreed with the owner
  on 107 of 126 (84.9 %); the Fusion Score on the same 107 of 126.
- **6 bursts rated in full** (classic flow; 157 frame-vs-frame rows plus the anchor rows): b118-b122 (one scene, crow on
  an antenna against the sky, ISO 2000 / 25600) and b223 (rook in a tree).
- **Skipped:** b373 and b374 (items 25-26) failed to open ("no detail at any part"); a fix is in progress, and they will
  be redone in the new 6-answer gap mode (section 4).
- **Update, later on 2026-10-17:** the owner restarted the 37 early gap bursts in the 6-answer mode. One `rerate` row per
  burst was appended, so their old rows are superseded; the file before the reset is `picks.csv.bak-before-bulk-rerate`.
- **Quality of the 6-answer rerate (measured on the rows after the rerate, gap-mode judgements, undo applied):** 212
  rows over 38 bursts (34 with all 6 answers), 3 cannot-tell; 32 review rows (30 accepted). Band Ladder agrees with
  the owner on 187/209 decided rows: range pairs 102/108, sharp pairs 84/100. The sharp pairs (close frames near the
  keeper) are the informative rows for fine ranking; the early 3-answer mode had none. Test-retest: where the rerate asked
  a pair the owner had already judged before the reset, the answer was the same 108 times of 110.
- **Excluded by the owner:** items 36-40 (b557, b558, b560, b576, b586) were skipped because "two subjects in focus at
  different distances", so the frames have no single sharpness order. Their few partial rows (9, 6, 0, 3 and 4 judgements,
  with no review row) were made before the skip. Drop these bursts from training and evaluation.
- ISO of the 45 items: 100 x6, 125, 160 x2, 200 x2, 400 x2, 500, 640 x2, 800 x3, 1250, 1600 x3, 2000 x9, 2500 x2,
  4000 x4, 8000, 10000, 25600 x5.

### 2.1b Set P in detail

- Rated in the 6-answer gap mode (range + sharp pairs, then the review grid).
- **Excluded by the owner (do not feed to the model: "muddy/no-data"):** b61, b145, b435, b436, b36, b495, b3049. Any
  rows these bursts have in `picks.csv` were made before the skip; drop them from training and evaluation.
- Usable: the other 12 bursts (b531, b208, b429, b613, b507, b6408, b6407, b6409, b3048, b6527, b434, b508). The number of
  judgements per burst varies (3 to 20; some reached the review after 3 answers, a few have no review row); replay the
  rows with the read rules of section 3.1 rather than assuming 6 per burst.

### 2.2 Bias in the gap rows (read before you train on them)

- Gap rows over-sample **easy** pairs (large Band Ladder gaps). They are good for checking the coarse order and for
  placing each scene, poor for fine ranking. Weight or stratify them; do not pool them blindly with the classic rows.
- They were **chosen by Band Ladder**, so they are not a random sample of pairs; a model that copies Band Ladder looks
  better on them than it is. Report the classic rows (sets H and C-full) separately.
- Band Ladder and Green Detail were fitted partly on earlier pair picks that may overlap set H: on H their agreement is not
  a clean held-out number. Set C was never used in any fit.

## 3. File formats

### 3.1 `picks.csv` (one row per judgement, append-only)

Columns: `time` (UTC), `burst` (key: `<folder>/<first file>+<n>`), `a`, `b` (frame file names, or `anchor:<px>` for a
calibration pair against the base crop blurred by that many px), `pick` (`L` = a sharper, `R` = b sharper, `T` = cannot
tell, `undo` = cancels the previous judgement of that burst, `unratable` = the burst was refused), `crop`
(`x,y,size` of the judged crop in sensor px on the reference frame), `part` (the region: head, eye, scene, ...), `reg`
(per-frame registration offsets), `ms` (answer time), `pipeline` (crop render version, `pr6-png`), `note` (`top` =
top-round pair in set H; from the new gap mode: `range` / `sharp` / `review`).
`note=review` rows (pick and mode `review`, no judgement): `a` = the crops in the order shown, `b` = the frames the owner
marked *disagree*, note `ok=1` (order accepted), `ok=` (skipped) or `ok=0` (marks, extra pairs follow), then `;by=you|bl|fu`
(the sort shown; older rows have no `by`, the order was Band Ladder's).
Validation rows (from 2026-10-18, set `validation-2026-10-18-v2.json`, `mode` = `gapval2`, roles `range` / `top` / `repeat` in `note`, scorer columns `bl_` / `fu_` / `gd_` as in `gapval`): 8-frame windows of the validation bursts (new burst keys, so the 24 answers of the earlier 12-frame windows, mode `gapval`, stay in the owner's file under their own keys and are read as before). Read rule: the last judgement of a pair wins, a `repeat` row is the same pair asked again with its sides swapped, so compare it with the earlier answer by frame, not by side (test-retest: same sharper frame = consistent, otherwise a flip; `pairval/validate.py` prints the counts). A flipped repeat is the answer in force for its pair; a repeat answered cannot-tell leaves the pair with no decided answer (dropped from agreement counts). A cannot-tell anywhere is an answer, not asked again.
Re-judge rows (from 2026-10-18, `mode` = `rejudge`, `note` = `rejudge`, score columns blank): the owner (or an agent, see the `owner` stamp) answered again, blind, a pair already judged in an earlier burst; the crop and part are those of the first judgement (set item `crop`, `part`), the burst key is the same, so the row sits next to the old one. The last judgement of a pair wins by time among all rows of the burst key unless a study compares old with new: keep `mode` to tell them apart.
Gap columns (set C only, blank on classic rows): `mode` (`gapbl`), `bl_a`, `bl_b`, `bl_gap`, `bl_choice`, `bl_agree`
(Band Ladder), `fu_a`, `fu_b`, `fu_gap`, `fu_choice`, `fu_agree` (Fusion Score on the judged crop). A blank agree is a
cannot-tell.
`pick` = `skip` / `unskip` (from 2026-10-18; `a` = one frame name, `note=review`): the owner marked that frame's crop
*not comparable* (different content, for example another part of the bird) or took the mark back. The last skip row per
frame wins.
Read rules: drop every judgement (and every review row pair) that involves a frame whose last skip row is `skip`, and
drop that frame from the burst's frame list; apply `undo` rows in order; the last judgement of a pair wins; drop `anchor:` rows for frame-vs-frame
training but keep them for the px scale.

### 3.2 Per-frame defocus from the picks

The runtime pair fit (`<magpie>/field/pairs.py`, Bradley-Terry with the anchor pairs fixing the px scale) gives per frame
a relative defocus `u` (log2 px) with its standard error. Get it from a viewer running the set (`GET
/api/pair/fit?k=<id>&format=csv&names=1`) or call the fit directly. `hiiso-2026-10-14-labels.csv` is NOT that output:
it holds **agent** physical labels for set H (|c|, the blur disc computed from the focus geometry of each stack,
`pair-sets/README.md`); use it only as an auxiliary or check signal, never as the owner's judgement. The sharp end is coarse in set C: most stacks have only 1-2 frames under 3 px.

## 4. What comes next (data still being made)

- **Gap mode is changing** (branch `pairs-review`, in QA): every burst gets exactly 6 answers, 3 **range** pairs (sharpest
  vs worst, sharpest vs median, median vs worst) and 3 **sharp** pairs among the sharpest frames (1v2, 2v3, 1v3), then a
  review page (gap and classic bursts alike: cards with the owner's, Band Ladder's and Fusion's rank, blur in px, a
  *disagree* toggle per card; `note=review` rows: `a` = the order shown, `b` = the frames marked disagree, `ok=1` accepted,
  `;by=you|bl|fu` the sort). The `note` column tells the roles apart.
- The owner will redo b373 / b374 and may top up the 37 early gap bursts in the 6-answer mode, and may rate set P.
- New shoots should add scenes, another lens or focal length, and finer focus steps near the best frame.

## 5. Baselines on the pair data (measured, human picks)

From `<magpie>/analysis-scripts/pairval/validate.py` (stack-level bootstrap, 2000 draws; set C at that time had the 6
full bursts, 129 decided frame pairs; set H 1112): agreement with the owner

- Band Ladder: C 93.8 % [89.3, 96.9], H 92.3 % [90.5, 94.1].
- Fusion Score on the crop (with burst terms): C 79.8 % [73.1, 84.1], H 68.9 % [66.1, 72.1]; without burst terms C 67.4 %,
  H 50.1 % (chance).
- Detail Contrast C 92.2 %, fa_tile75 C 92.2 %, es_n50 C 91.5 %, x_E C 91.5 %, Green Detail C 86.8 % / H 76.0 %;
  `lum_r2post` C 41.1 % / H 48.4 % (worse than chance on C).
- Interim C3 (es_n50 for fa_p, scene-normalised RAW Detail; weights from the retired 854 set): 0.875 vs 0.684 for the
  shipped Fusion on the judged crop of the 6 full C bursts (+0.191 [+0.116, +0.247]). See
  `notes/eagle/2026-10-17-c3-pairfit-design.md` section 9.

## 6. Evaluation rules for the NN

- Bootstrap and leave-out by **scene** (H has about 6, C 11), not by burst.
- Report pair accuracy per set (H, C-full, C-gap separately), per ISO band (<1600, 1600-5000, >=6400), against Band Ladder
  and the shipped Fusion on the same rows.
- Never touch the owner's viewer state (`field/_viewer/`, `ratings_user.csv`) or the live state dirs above: copy the
  CSVs to your scratch area first. The pair viewers on ports 8060 / 8061 are the owner's.
