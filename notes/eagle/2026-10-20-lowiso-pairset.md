# Low-ISO RAW-path pair set: design, pre-registration, first tranche (eagle, 2026-10-20)

Brief (magpie, on the owner's "Prep pair ratings on the local files, let's get that full RAW path over the line"): a fresh,
never-fitted Pair Rating set below ISO 1600 on the camera AF box, large enough to decide whether a RAW-only box input can
replace the camera JPEG box (5ar, 5at: the JPEG box leads on V, 49 pairs, CI about +-10).

Labels:
- The owner's pair picks are **human** (V1, V2, R copies, read for the sizing only).
- Arm orders, discordance flags, the box proxy and the registration are machine output, **no label**.
- Burst choice and pair choice are **agent selection**, not labels.

## 1. Answer

1. **The local roots cannot supply the set.** Below ISO 1600, almost every local burst is already in a pair set, a picks
   file, N or the retired 854 table. Fresh, never-fitted low-ISO field material on the local disk:
   - six small bursts (3 to 8 frames: the 2026-10-02 shoot in `review/r52-burst-copies`, two cam0929-card1 bursts),
   - one 20-frame `testsets/f300` burst, and one 9-frame burst, both of which do not register (1 frame of 12, 1 of 9),
   - one fresh card sweep (a second one is in a scene the owner excluded from C).
   These hold **3 discordant pairs**. The decision needs about 40 decided discordant pairs per arm (section 2).
2. **Built anyway, as tranche 1:** `lowiso-raw-2026-10-20.json`, 7 items, **16 pairs** (8 field pairs, 3 of them discordant,
   and 8 full-sweep pairs). Its CI on the arm difference is about +-5.5 points: a pilot and a check of the machinery, not the
   decision.
3. **The decision needs tranche 2, from the drives:** 252 fresh low-ISO bursts that the tables of earlier runs list on the
   offload SSD (park1, park30sep) and on the camera card (2026-10-16/17).
   - 1684 window frames, about 42 GB of C-RAW.
   - The copy list is `<magpie-data>/eagle-lowiso/offload_copy_list.csv`.
   - The copy writes into the raws folder, so the **owner** has to do it (agents may not).
   - After the copy, rerun the builder: the tranche-1 draws stay as they are.
   - Expected: about 370 asks, CI +-1.1 points. A 150-burst subset gives about 240 asks and +-1.4.
4. **Pre-registered** (section 4):
   - arms J (the reference), A = E, B = E_jx2, C = E_pj50;
   - 5ar's rules 1, 2 and 4 on the fit sets, rule 3 on this set;
   - "replace" also needs the Bonferroni 98.3 % CI lower bound above -3;
   - the set is never fitted.
   - Already known from 5ar / 5at: **A fails rule 2** on the fit sets (+1.1 against a bar of +1.5). The new set cannot rescue
     A unless magpie changes rule 2 before the rating.

## 2. Size: how many pairs resolve a 3-point difference

**Quantity.** d_X = agreement(X) - agreement(J) in points, on the owner's decided pairs below ISO 1600. It is paired and
burst-bootstrapped, X a candidate arm.

**Why only some pairs count.** On a pair both arms order the same way, a_X - a_J = 0. On a pair they order differently
(discordant), exactly one of them agrees with the owner. So

    d_X = q_X (1 - 2 pi_J)            (ties ignored)

- q_X is the discordant share of the pair population.
- pi_J is the share of the decided discordant pairs on which J is right.

d_X can never exceed q_X.

**Observed rates.** Measured by `build_lowiso_set.py sizing` with frozen weights (merged14 for J and S, the 5ar Exposure-Tone
refit for A, B, C). The data are the judged crops of the owner's low-ISO field bursts, V1 + V2 + R below ISO 1600: 21 bursts,
373 frame pairs, 182 decided pairs.

| | E (A) | E_jx2 (B) | E_pj50 (C) | any candidate |
|---|---|---|---|---|
| discordant share, all pairs of the judged frames | 5.4 % | 5.6 % | 5.9 % | 7.5 % |
| discordant share, the owner's decided pairs | 7.1 % | 7.7 % | 8.2 % | 10.4 % |
| frozen-weight agreement on the 182 decided pairs (J 80.2, S 73.6) | 78.6 | 79.1 | 78.6 | |

- **Cannot-tell rate:** 21 % on discordant pairs (5 of 24), 13 % on concordant ones (25 of 188).
- **The fresh local pool agrees:** 3 discordant pairs of 39, 7.7 %.

**Derived (normal approximation, pi near 1/2).**

    se(d_X) = q_X sqrt(DE / n_X)

- n_X is the number of decided X-discordant pairs that are asked.
- DE is the design effect of the burst clustering (assumed 1.5).

What 80 % power against |d| = 3 points needs:
- **With enrichment:** n_X = (2.8 q_X / 0.03)^2 DE = **41** decided discordant pairs per arm.
- **Without enrichment** (pairs at random): N = 2.8^2 q_X DE / 0.03^2 = **732** decided pairs.
- So asking only where the arms disagree cuts the owner's work about ninefold.

**Checked numerically** (`proto/2026-10-20-lp-sizing.py`). The simulation draws bursts, discordance at the observed rates,
burst effects (sd 0.5 on the logit) and the owner's tie rates. It then runs the builder's draw and the Horvitz-Thompson ratio
estimator with a burst bootstrap, 60 replications per row:

| fresh bursts (about 4 registered frames each) | asks | decided X-discordant | CI half-width | power at d = -2.6 |
|---|---|---|---|---|
| 8 (tranche 1) | 12 to 13 | 2 to 3 | 5.4 to 5.7 points | 0.07 |
| 60 | 94 | 21 | 2.0 to 2.1 | 0.58 |
| 150 | 238 | 55 | 1.3 to 1.4 | 1.00 |
| 250 (the offload pool) | 370 | 75 | 1.1 | 1.00 |

- The CIs cover the true finite-population d in every replication, so they are conservative.
- The derived se is slightly pessimistic: it predicts 2.5 at n = 20, the simulation gives 2.0.

**Requirement.**
- At least 40 decided discordant pairs per candidate arm.
- With one ask per discordant pair, about 21 % cannot-tell and 75 % of the "any candidate" discordant pairs discordant for a
  given arm, that is about 70 discordant asks plus the 30 % random share: about 100 asks.
- Because a fresh burst holds only about 0.4 discordant pairs (7.5 % of about 6 registered pairs), those 100 asks need about
  150 fresh bursts.

## 3. Selection

**Fresh means never named anywhere.** The builder's `inventory` step reads the maker notes of every local CR3 (5146 files),
groups bursts (`field/burst.group`, one camera folder per sequence whatever local copy holds it) and marks every frame named by:
- any `pair-sets/*.json` (R, H, C, P, V1, V2, top-ups, re-judge),
- the picks copies,
- `noise_bands.json` and N,
- the path column of the retired 854 table (`G.csv`; its grades are not read).

A burst with any marked frame is not fresh.

Identity rules:
- **Inside the October card family:** the file name alone, because copies rename folders. This is conservative.
- **Inside the September shoots:** folder plus name, and a validation copy matches by name.

**Local result (the brief's roots plus `review`, `testsets/f100`, `f300`, `stack0929`, `body-samples`).**
- The brief's own roots hold **2 fresh low-ISO bursts** of 4 frames each (cam0929-card1).
- Every other low-ISO burst there is a rated window or the rest of a rated sweep.
- 2026-October-13-14 and 2026-raws are inside P.
- The extra folders add the 2026-10-02 shoot (no pair set names it).
- Downloaded third-party samples are left out.

**Rules per item:**
- Frames below ISO 1600 with a single camera AF box, at least 3 of them.
- A window of at most 12 frames.
- The reference is the frame of the highest box proxy: top-2 % squared Laplacian of the camera JPEG inside the AF box. It
  only picks the reference and is not a label.

**Sweeps.**
- `stacks.csv` status `new`, kind `sweep`, ISO below 1600: two sweeps.
- R52_4133-4153 is dropped. It is a sweep in the b560 scene, which the owner excluded from C for two subjects; the smoke-test
  crop shows exactly that, a sharp foreground branch over the soft sparrow.
- R52_4834-4851 (b619 scene, crow in willow) stays. It is fresh frames in a scene C fitted, so it is analysed apart and never
  counted in the primary estimate.

**Registration.**
- The builder runs the pair page's own `pairs.prepare`, with the crop pinned on the reference's AF box (part `af`).
- The set therefore holds only frames the page will register.
- The page re-registers on open; the pinned crop was reproduced exactly on every opened item (`reused` true).

**Pairs, field items** (per item, seed `[20261020, crc32(id)]`, so adding items later does not change these draws):
1. `n_r = max(1, ceil(0.3 n_d / 0.7))` pairs at random from all pairs first.
2. Then `n_d = min(|D|, 8)` pairs at random from the remaining discordant pairs D. D holds the pairs any candidate orders
   against J, under the frozen weights.
3. Every pair's inclusion probability comes from 4000 repeats of the same draw (`selection.csv`, next to the set). That makes
   the reweighted estimate design-unbiased, even though the acceptance test uses refit arms whose discordance differs from the
   frozen proxy.

**Pairs, sweep items:**
- The sharpest frame (box proxy) against 8 frames spread over the sweep, plus at most 4 discordant pairs.
- Deterministic.

**Tranche 1, all below ISO 1600** (the one band):

| item | ISO | frames | pairs | discordant (any) | asked |
|---|---|---|---|---|---|
| lo-r52-burst-copies-R52_0111 (2026-10-02, cat) | 500 | 3 | 3 | 0 | 1 |
| lo-r52-burst-copies-R52_0114 (cat) | 500 | 3 | 3 | 0 | 1 |
| lo-r52-burst-copies-R52_0131 | 500 | 3 | 3 | 1 | 1 |
| lo-r52-burst-copies-R52_0704 (crow in flight) | 500 | 8 | 21 | 1 | 2 |
| lo-cam0929-card1-R52_9708 (1000 mm f/14) | 250 | 4 | 6 | 1 | 2 |
| lo-cam0929-card1-R52_9723 (1000 mm f/16) | 250 | 4 | 6 | 0 | 1 |
| lo-2026-October-16-card-R52_4838-sweep | 160 | 12 | 66 | 0 | 8 |

- The two cam0929 bursts are the seconds just before and after R item 87 (R52_9712-9722), so their scene is in R, a fit set.
- The crow pairs show different wing poses: the owner may skip a frame there.

**Tranche 2** (`build_lowiso_set.py offload`): from the label-free tables of earlier runs, with no drive opened.
- Tables: `sp-abs/out-p1`, `out-p30`, `_scratch/card1018`.
- The same freshness and AF-box rules; at most 12 frames from the middle of each burst.
- Contents:
  - park1, 2026-09-24: 31 bursts, 267 frames, 6.7 GB.
  - park30sep, 2026-09-30: 31 bursts, 168 frames, 4.3 GB.
  - Card 2026-10-16: 153 bursts. Card 2026-10-17: 37 bursts. Together 1249 frames, 31.2 GB.
  - Medians: ISO 500 to 640. Mostly "Animal (dog or bird)".
- Backlight cannot be read from the metadata. Varied light comes from four shooting days.
- The card's AF area is a proxy for a single box (Spot, 1-point, Flexible Zone). The builder's own `inventory` checks the
  single box after the copy.

## 4. Pre-registration (fixed before any answer; also in the set file under `prereg`)

**Arms.** Each arm changes fa_p, fa_tile75 and es_n50 below EXIF ISO 1600 only, read against J5's mean and sd as the JPEG box
is.
- **J**, the camera JPEG box (merged14 as shipped): the reference.
- **S**, the shipped RAW Box: the reference for rule 2.
- **A = E**, the Exposure Tone.
- **B = E_jx2**, Exposure Tone + JPEG XL d 2.
- **C = E_pj50**, Exposure Tone + IJG JPEG q 50 on the camera grid. It is the best RAW-only arm on the fit sets (5at: 87.8,
  +0.4 against J), chosen now, before this set is seen.

**Metric.** Pair agreement on decided pairs (cannot-tell dropped) with the 5ar harness:
- stage A and stage B refit on H, C, P and R, all rows;
- this set scored with that fit;
- paired on the pairs both arms order;
- burst bootstrap, 2000 draws.

**Estimators.**
- **Primary:** the population difference X - J over all frame pairs of the field items, weighted by Horvitz-Thompson with the
  pre-computed inclusion probabilities (`selection.csv`).
- **Secondary, reported:** the unweighted difference on the asked field pairs; the random stratum alone; the sweep item alone;
  the same arms on the camera AF box region itself (et-afbox style) instead of the judged crop.

**Rules:**
1. Fit sets below 1600, X - J: CI not entirely below 0, and point >= -1.5. (5ar, unchanged; known: A -1.1, B -0.4, C +0.4.)
2. Fit sets below 1600, X - S: point >= +1.5. (5ar, unchanged; known: A +1.1, so A fails; B +1.9; C +2.7.)
3. **This set, primary estimator, X - J: point not below -3.**
4. Low-ISO sweeps, Spearman X - S: not below -0.01. (5ar, unchanged; known: all pass.)

**Replace.**
- A candidate replaces the JPEG box only if it passes rules 1 to 4 **and** the rule-3 CI lower bound is above -3.
- With three candidates, that bound uses the Bonferroni 98.3 % CI.

**Never fitted.**
- No fit, tuning, early stop or arm choice uses these answers.
- They are read once, after the owner finishes.
- A burst added after this note is a new tranche with the same rules. Its draws do not change the earlier ones.

## 5. Launch (for the owner; agents never use 8060-8061)

Port 8060 is in use now by the card set's pair viewer. Stop that viewer first, or swap the port for 8061. From the main
checkout:

```sh
cd <repo>
source <magpie-data>/agent-env.sh
MAGPIE_PAIR_SET=<magpie-data>/pair-sets/lowiso-raw-2026-10-20.json \
  .venv/bin/python af_viewer.py <magpie-data>/pairs-lowiso-state/empty-root \
  --host 127.0.0.1 --port 8060 \
  --state-dir <magpie-data>/pairs-lowiso-state \
  --ratings <magpie-data>/pairs-lowiso-state/ratings.csv --owner user-pairs
```

Then open `http://127.0.0.1:8060/pairs.html`. The same command with absolute paths is in
`<magpie-data>/pairs-lowiso-state/LAUNCH.txt`.

## 6. Smoke test (agent port 8118)

- No other agent viewer was listening on 8101-8119 at the start.
- The viewer ran from the worktree under `taskset -c 0-3`, on a copy of the state folder, with the final set file.
- **The list loads:** `/api/pair/sets` shows all 7 items, all ratable.
- **Three items opened:** a 3-frame cat burst, the crow burst and the sweep. Each was ready in 5 to 25 s, part `af`, pinned
  crop reused.
- **The first two pairs of each render:** 960 x 480 PNG, both halves with content (grey sd 24 to 55), render 30 to 190 ms.
- The pick rows came out with mode `rejudge`, part `af` and the crop column, which is what `validate.py` reads.
- The viewer was stopped by PID (SIGINT) and the scratch state deleted.

## 7. Incident in this run, no effect on data

- A helper script of mine ran from the session scratchpad, which also holds another session's `copy.py`. Python imported it as
  the standard module `copy`, and it ran.
- It is the add-only RAW copy script of 2026-10-19. No drive was mounted:
  - all 3884 sources were missing, and every row errored before any write;
  - the 2080 hard links were already present;
  - no file or folder under the raws root is newer than the run.
- Its only effect: its own `scratchpad/manifest.partial.csv` was rewritten with error rows. `testsets/_copies/MANIFEST.csv` is
  untouched (14:24).
- From then on, helpers ran with `python -I` from a folder of their own.

## 8. Checked, derived, guessed

- **Checked numerically:**
  - the discordance rates and tie rates (V, R);
  - the sizing simulation;
  - the fresh-burst inventory and the offload counts;
  - the registration and the pinned crops on the page;
  - the smoke test.
- **Derived:** d = q (1 - 2 pi); the se and the sample-size formulas.
- **Assumed:**
  - DE 1.5 and burst sd 0.5 (no direct estimate on 21 bursts);
  - the registration yield of the offload bursts (about 60 %, as on the local tranche: 25 of 41 frames);
  - the card AF-area proxy for a single box.
- **Not established:**
  - backlit bursts (not in the metadata);
  - whether the card's 10-16 field bursts share scenes with C. They are other bursts of the same day; the scene overlap is not
    checked.

## 9. Files

- Set: `<magpie-data>/pair-sets/lowiso-raw-2026-10-20.json`.
- Selection table (inclusion probabilities, discordance flags, the arms' C differences; no label):
  `<magpie-data>/pair-sets/lowiso-raw-2026-10-20.selection.csv`.
- State: `<magpie-data>/pairs-lowiso-state/` (`empty-root/`, `LAUNCH.txt`).
- Builder: `analysis-scripts/pairval/build_lowiso_set.py`. Steps: `inventory`, `sizing`, `candidates`, `register`, `select`,
  `write`, `offload`. It reuses the 5at prototypes `oj-score`, `oj-codecs`, `m14-lib` and needs `cjxl` / `djxl`.
- Work folder (scores, npz, registration, copy list): `<magpie-data>/eagle-lowiso/`.
- Sizing simulation: `notes/eagle/proto/2026-10-20-lp-sizing.py`.

**Regrow after the copy:**
```sh
build_lowiso_set.py inventory --work W --extra-roots <copied root>
build_lowiso_set.py candidates --work W
build_lowiso_set.py register --work W
build_lowiso_set.py select --work W
build_lowiso_set.py write --work W --out <set>
```

## 10. Tranche 2 (eagle, 2026-10-19)

Same pre-registration (the `prereg` block of the t2 file is identical to tranche 1's). Labels: none read. The tranche-1
answers in the state folder were not opened; the arm orders and discordance flags are machine output, burst and pair choice
agent selection.

**Copy (owner-authorised, add-only, `<magpie-data>/eagle-lowiso/copy_t2.py`, run with `python -I`, one stream, ionice -c3).**
- Every source was matched to its table row by folder, name, byte size and EXIF SubSecDateTimeOriginal (names repeat across
  shoots and cards); every copy was created exclusively, read back, sha256-compared and set to mode 444.
- Tranche-2 list: 1684 frames, 41.98 GB, all `copied-verified`: offload SSD park1 267 frames, 6.78 GB; park30sep 168, 3.94 GB;
  the 2026-10-14..17 card (now mounted as EOS_DIGITAL; the manifests say EOS_DIGITAL1) 1249, 31.26 GB, into `shoots/card-<N>EOSR5`.
- The 355 card-only stack frames of the 2026-10-19 copy: 346 copied (14.40 GB), 9 already present (equal sha256).
- `testsets/_copies/MANIFEST.csv`: 2039 rows appended (backup `MANIFEST.backup-2026-10-19.csv`); `ROOTS.md` updated.
- The card mounted as EOS_DIGITAL1 on 2026-10-19 is another card: 1273 CR3, R52_8101-9373, 2026-10-15..19, ISO 2000-25600,
  no focus bracketing; `find_stacks.py` finds 2 short AF hops (ISO 16000-25600) and no sweep. Nothing below ISO 1600 and no
  through-focus sweep: nothing copied. 196 of its names repeat names on the other card with other capture times.

**Builder (`--tranche 2`).** Work folder `<magpie-data>/eagle-lowiso/t2/`.
- `candidates --prior <t1 set>,<t1 candidates.json>`: every frame of a tranche-1 item or candidate window is left out; new ids
  `t2:<folder>:<first>:<path>` do not depend on the burst numbering (the added files renumber bursts).
- 236 candidates (card 174, park1 31, park30sep 31), no new low-ISO sweep (all card sweeps below 1600 are rated or in tranche 1).
- `register`: 16 refused by the content gate (no detail), 209 with at least 2 registered frames; 1096 of 1472 window frames
  registered (74 %).
- `select --max-items 150`: a seeded draw over the 209 registered items (seed [20261020, 2, 150], no score read), 59 in
  `t2/reserve.json` for a later tranche; 2 drawn items have fewer than 2 frames every arm scores: **148 items**.
- `write --base <t1 set>`: the 7 tranche-1 items first, byte-identical as JSON objects, then the 148 items `lo2-*`
  (`"tranche": 2`). The write step refuses two items with the same id or the same picks key.

**Why the answered tranche-1 pairs are not asked again.** The viewer files picks under `pair_key` (first frame's real folder
and name, frame count) and replays the rows of that key with the same crop and part; a re-judge item asks the first listed
pair with no judgement (`Burst.gap_next`, `pair_n`). The tranche-1 items are unchanged, so the keys, crops and parts match. No
tranche-2 item shares a key with another item.

**Tranche 2 by ISO (all below 1600, EXIF ISO of the item median).**

| ISO | items | asked pairs |
|---|---|---|
| 100-400 | 63 | 137 |
| 500-640 | 31 | 95 |
| 800-1250 | 54 | 130 |
| all | 148 | 362 (196 random, 166 discordant stratum) |

- Frozen-weight discordance with J over all 2215 tranche-2 pairs: E 6.3 %, E_jx2 7.0 %, E_pj50 6.4 %, any 9.4 % (sizing: 5.4,
  5.6, 5.9, 7.5 %). Asked X-discordant: E 137, E_jx2 150, E_pj50 139.
- The random share of the asks is 54 %, above the nominal 30 %: the rule draws at least one random pair per item, and most items
  have 0 or 1 discordant pair. Rule unchanged from tranche 1.

**Expected CI on this design** (`proto/2026-10-19-lp-t2-ci.py` on the real selection table, simulated answers with the
sizing note's tie rates and burst sd 0.5; 154 field items of both tranches, 370 asks, about 110-120 decided X-discordant pairs
per arm): primary HT estimator 95 % CI half-width 1.15-1.34 points, Bonferroni 98.3 % 1.40-1.64, coverage 1.00 (conservative).
The sweep item is analysed apart and is not in these numbers.

**Smoke test** (agent port 8118, worktree, `taskset -c 0-3`, scratch copy of the state, no other agent viewer listening):
155 items listed, all ratable; 6 tranche-2 items (park1 x2, park30sep, card 100/101/102EOSR5) ready in 0-6 s, part `af`, pinned
crop reused, first pair 960 x 480 PNG with content in both halves (grey sd 14-58). No pick was sent. Viewer stopped by PID
(SIGINT), scratch state deleted.

**Files.** Set `<magpie-data>/pair-sets/lowiso-raw-2026-10-20-t2.json`; selection table (both tranches, `tranche` column)
`lowiso-raw-2026-10-20-t2.selection.csv` next to it; the tranche-1 files are unchanged. `LAUNCH.txt` names the t2 file.
