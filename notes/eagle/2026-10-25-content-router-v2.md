# Content Router v2: content classes for reading choice and calibration onto one u scale

eagle, 2026-10-25. Owner: "we need a classifier for these three, so we can pick the algos that work best on that type of content".
This is a design note: nothing here is fitted on owner grades.
- Scripts: `<magpie-data>/eagle-router2/` (a_feat, b_mod, c_cls, d_picks; outputs *.out, picks.*).
- Labels: owner grades N / card 1 / card 2 (human); stacks u_geo (human-derived); class rules and set content (agent).

## 1. Recommendation

Two blur-robust, one-shot axes give three readable classes plus unreadable:
- **Contrast:** coarse-band modulation m_c of the structure G1 and G2 share.
- **Edge share:** the 10-24 router's share_E.

| class | rule | content |
|---|---|---|
| **L** low-contrast surface | log10 m_c < 1.70 (below the stacks' q25) | skin with sparse fine lines: eye boxes |
| **E** edges | not L, share_E >= 0.5 | hard edges dominate |
| **T** texture | not L, share_E < 0.5 | feathers, fur, fabric |
| **U** unreadable | router path unreadable or empty | - |

Inside class L the set offset of u_fb almost vanishes: owner-sharp median u_fb is N 1.49, card 1 1.61, card 2 1.56 (spread 0.12
octave, against 0.5 octave between the sets overall). Most of the "N vs eyes" offset is therefore content (N is 58 % T, where
owner-sharp u_fb is 1.06; the cards are 55-86 % L), not only the grading view.

But:
- The readings rank badly on low-contrast stacks: in the 9 L-modal stacks the within-stack Spearman with u_geo is negative for
  A1 / A2 / A3, and only A5 (Stage A) holds 0.83.
- The stacks hold no faces or skin, so class L has no physical calibration source.
- The view confound still has to be measured, with the 50-frame view-swap set below.

## 2. Features and classes (sections 1-2 of the brief)

**Content exponent alpha_lo** (the first attempt, `a_feat.out`): rejected as a class axis. It is blur-confounded: in the stacks the
"smooth" class (alpha > 3) is 7-9 % of in-focus crops and 43 % of crops beyond 6 px. Classes built on it are unstable: 24 % of stacks
and 30 % of N bursts keep one class, mean modal share 0.72-0.76.

**Coarse modulation m_c** (`b_mod.out`):
- Definition: m_c = sqrt(2 sum_{f < 0.03} S_j / sum w^2) / level, from the stored cross spectrum. Units are relative but fixed for
  all frames.
- Noise-unbiased (G1 x G2) and exposure-invariant (it is a modulation).
- Nearly blur-invariant in magnitude: the within-stack sd of log10 m_c is 0.035 against 0.303 across stacks. Its rank still
  follows blur slightly (within-stack Spearman -0.90 on a tiny range).
- Weak noise dependence (Spearman -0.18 with Ln).

log10 m_c by set:

| set | median | owner-sharp median |
|---|---|---|
| stacks, in focus | 1.90 | - |
| N | 2.06 | 2.04 |
| card 1 | 1.51 | 1.42 |
| card 2 | 1.65 | 1.57 |
| diag eye boxes | 1.29-1.62 | - |
| 0805 | 1.12 | - |

**Classes from m_c and share_E** (`c_cls.out`):

| set | E | T | L | U |
|---|---|---|---|---|
| stacks | 34 % | 38 % | 21 % | 7 % |
| N | 34 % | 58 % | 8 % | 0 |
| card 1 graded | 11 % | 4 % | 86 % | 0 |
| card 2 graded | 11 % | 27 % | 62 % | 0 |
| card-2 shoot | 9 % | 35 % | 55 % | 0 |

**Stability:** all-same share is 39 % of stacks, 30 % of N bursts and 50 % of card-2 bursts; the mean modal share is 0.79-0.82.
About 1 frame in 5 changes class inside a burst, so routing must be **soft** (blend by the distance to the class boundaries), not
a switch. A hard switch caused the 10-24 rank loss.

**Per class: readings and offsets.**

| class | pooled owner AUC (sharp vs not): A1 / A2 / A3 / A5 | owner-sharp median u_fb: N / card 1 / card 2 | stacks within-Spearman: A1 / A2 / A3 / A5 |
|---|---|---|---|
| E | 0.76 / **0.85** / 0.80 / 0.73 (n 54) | 1.42 / 2.27 (n 2) / 1.77 (n 3) | 0.89 / 0.80 / 0.93 / 0.93 (22 stacks) |
| T | 0.67 / 0.73 / **0.83** / **0.83** (n 94) | 1.06 / - / 1.69 (n 5) | 0.89 / 0.77 / 0.90 / 0.91 (27) |
| L | 0.62 / **0.70** / **0.70** / 0.67 (n 69) | 1.49 / 1.61 / 1.56 | -0.62 / -0.66 / -0.17 / 0.83 (9) |

A1 = log2 4 ew_s, A2 = Band Ratio D, A3 = u_fb, A5 = own Stage A (notes 2026-10-25-numeric-score).
- Best reading per class: E -> Band Ratio; T -> u_fb or Stage A; L -> no reading is good (0.70). L is where the eye conflict lives.
- Mapping to physical u per class: E and T have their own stack calibration (22 / 27 stacks, within rho >= 0.9 for u_fb).
- L has 9 low-contrast stacks, with no skin, and the readings invert on them. **The missing data is a through-focus stack of a
  low-contrast skin-like target** (a face or a printed face at f/2.8, ISO 1600-6400, 70-200 at 200 mm) to calibrate class L
  physically, without owner grades.
- Derived curves (Band Ratio blur and diffraction) apply to every class. Only the floor differs by class.

## 3. The confound and the grading set that separates it

In the existing owner grades, content and grading view coincide: N birds were graded in Band Octave / burst views (stricter, by the
owner's own words), the cards on plain crops. A per-class offset fitted on them would absorb the view standard.

**View-swap set** (`picks.txt`: path, bytes, capture time; `picks_table.md`): 50 frames, all already owner-graded once.

| swap | frames | existing grades | classes (agent rule) | source |
|---|---|---|---|---|
| N -> plain crop | 30 bird frames from the 10 N bursts, round-robin over bursts | 12 sharp, 14 slight, 4 soft | E 16, T 11, L 3 | shoot folders; regrade in the same viewer and mode as the card grades |
| card -> Band Octave / burst view | 20 non-motion card eye frames from the real-burst testsets `card-eyebox-bursts-2026-10-21` and `card2-bursts-2026-10-24` (motion-tagged frames excluded) | 10 sharp, 10 slight | L 18, T 1, E 1 | regrade in the Band Octave / burst view used for N |

**How the swap separates the two effects:**
- view effect = grade(new view) - grade(old view) on the same frames;
- content effect = the class offset left after removing it.

Each frame stays its own control, so no reading enters the comparison.

## 4. Pre-registered judging of the router (once the view-swap grades exist)

Define the view-corrected owner labels: every set expressed in the plain-crop standard (N shifted by the measured view effect).
The router (soft blend: per-class reading weights and per-class floor, constants from stacks or physics where a class has them,
otherwise one constant per class fitted on the view-corrected labels, held out by set) is ACCEPTED only if all hold:
1. **Cross-class spread** of owner-sharp median u (view-corrected) <= 0.25 octave over E / T / L, against today's u_fb spread of
   0.6 octave.
2. **N** within-burst pairs >= mg_rank's on N minus 2 points, and pooled AUC >= 0.80.
3. **Card 1 / card 2** pooled AUC >= 0.75 each (today u_fb 0.77 / 0.67).
4. **Pair table** H / C / P (validate.py, recomputed): within 1 point of mg_rank, top-5 flips <= 10.
5. **Stability:** within-burst class changes do not move u by more than 0.25 octave at the class boundary (soft blend), checked on
   the 359 card-2 bursts.
6. **Diag acceptance:** the owner's blind-sort Sharp eyes are not Soft; order rows 1262 > 1261, 1969 > 1966, 0609 > 0608 pass.

Kill if 1 or 4 fails.
| # | view swap | file | bytes | captured | existing owner grade | class (agent rule) |
|---|---|---|---|---|---|---|
| 1 | N -> plain crop | `<raws>/shoots/cam0929-card1/R52_9575.CR3` | 40258730 | 2026:09:29 17:11:38.11 | sharp | E |
| 2 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_0341.CR3` | 39845034 | 2026:09:24 15:03:07.12 | sharp | E |
| 3 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_1294.CR3` | 26251434 | 2026:09:24 15:19:39.13 | sharp | T |
| 4 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_1325.CR3` | 21132458 | 2026:09:24 15:20:46.01 | sharp | T |
| 5 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_1926.CR3` | 35100330 | 2026:09:24 15:35:22.70 | sharp | T |
| 6 | N -> plain crop | `<raws>/shoots/park30sep/R52_0908.CR3` | 39878826 | 2026:09:30 17:16:50.37 | sharp | E |
| 7 | N -> plain crop | `<raws>/shoots/park30sep/R52_0967.CR3` | 40802986 | 2026:09:30 17:17:20.97 | sharp | T |
| 8 | N -> plain crop | `<raws>/shoots/park30sep/R52_0982.CR3` | 40821418 | 2026:09:30 17:17:21.59 | sharp | E |
| 9 | N -> plain crop | `<raws>/shoots/park30sep/R52_1085.CR3` | 33981610 | 2026:09:30 17:21:50.42 | sharp | L |
| 10 | N -> plain crop | `<raws>/shoots/park30sep/R52_1228.CR3` | 39603370 | 2026:09:30 17:25:08.33 | sharp | T |
| 11 | N -> plain crop | `<raws>/shoots/cam0929-card1/R52_9580.CR3` | 40369834 | 2026:09:29 17:11:38.36 | sharp | E |
| 12 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_0348.CR3` | 39842474 | 2026:09:24 15:03:07.35 | sharp | E |
| 13 | N -> plain crop | `<raws>/shoots/cam0929-card1/R52_9587.CR3` | 40269994 | 2026:09:29 17:11:38.71 | slight | L |
| 14 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_0336.CR3` | 39643818 | 2026:09:24 15:03:06.95 | slight | T |
| 15 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_1293.CR3` | 26169514 | 2026:09:24 15:19:39.10 | slight | E |
| 16 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_1327.CR3` | 21137066 | 2026:09:24 15:20:46.11 | slight | E |
| 17 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_1928.CR3` | 35077290 | 2026:09:24 15:35:22.77 | slight | T |
| 18 | N -> plain crop | `<raws>/shoots/park30sep/R52_0910.CR3` | 39817898 | 2026:09:30 17:16:50.44 | slight | E |
| 19 | N -> plain crop | `<raws>/shoots/park30sep/R52_0975.CR3` | 40747178 | 2026:09:30 17:17:21.23 | slight | T |
| 20 | N -> plain crop | `<raws>/shoots/park30sep/R52_0989.CR3` | 40864426 | 2026:09:30 17:17:21.83 | slight | T |
| 21 | N -> plain crop | `<raws>/shoots/park30sep/R52_1086.CR3` | 33948330 | 2026:09:30 17:21:50.46 | slight | L |
| 22 | N -> plain crop | `<raws>/shoots/park30sep/R52_1217.CR3` | 39333034 | 2026:09:30 17:25:07.97 | slight | T |
| 23 | N -> plain crop | `<raws>/shoots/cam0929-card1/R52_9581.CR3` | 40271018 | 2026:09:29 17:11:38.41 | slight | E |
| 24 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_0345.CR3` | 39853738 | 2026:09:24 15:03:07.25 | slight | E |
| 25 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_1328.CR3` | 21106858 | 2026:09:24 15:20:46.14 | slight | E |
| 26 | N -> plain crop | `<raws>/shoots/park1/101EOSR5/R52_1922.CR3` | 35092138 | 2026:09:24 15:35:22.57 | slight | T |
| 27 | N -> plain crop | `<raws>/shoots/park30sep/R52_0969.CR3` | 40758442 | 2026:09:30 17:17:21.03 | soft | E |
| 28 | N -> plain crop | `<raws>/shoots/park30sep/R52_0988.CR3` | 40618666 | 2026:09:30 17:17:21.79 | soft | E |
| 29 | N -> plain crop | `<raws>/shoots/park30sep/R52_0968.CR3` | 40761002 | 2026:09:30 17:17:21.00 | soft | E |
| 30 | N -> plain crop | `<raws>/shoots/park30sep/R52_0970.CR3` | 40737450 | 2026:09:30 17:17:21.07 | soft | E |
| 31 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/101EOSR5/R52_0214.CR3` | 22429866 | 2026:10:24 18:15:37.71 | sharp | L |
| 32 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/101EOSR5/R52_0556.CR3` | 22840490 | 2026:10:24 18:20:58.62 | sharp | L |
| 33 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/101EOSR5/R52_0131.CR3` | 18380970 | 2026:10:24 18:07:55.87 | sharp | L |
| 34 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/102EOSR5/R52_1595.CR3` | 24466602 | 2026:10:24 19:57:28.40 | sharp | L |
| 35 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_1159.CR3` | 37531818 | 2026:10:21 19:04:33.84 | sharp | L |
| 36 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_0759.CR3` | 32307882 | 2026:10:21 18:55:27.70 | sharp | L |
| 37 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_1018.CR3` | 36648618 | 2026:10:21 19:00:16.35 | sharp | L |
| 38 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/102EOSR5/R52_1733.CR3` | 25297578 | 2026:10:24 20:30:06.43 | sharp | L |
| 39 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/102EOSR5/R52_1698.CR3` | 23852714 | 2026:10:24 20:19:29.38 | sharp | L |
| 40 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_0580.CR3` | 39963818 | 2026:10:21 18:45:46.40 | sharp | L |
| 41 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_2158.CR3` | 39541418 | 2026:10:21 19:23:57.85 | slight | L |
| 42 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_0567.CR3` | 36834474 | 2026:10:21 18:45:01.55 | slight | L |
| 43 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/102EOSR5/R52_0500.CR3` | 30211242 | 2026:10:24 18:53:54.73 | slight | L |
| 44 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_0954.CR3` | 37189290 | 2026:10:21 18:59:41.08 | slight | L |
| 45 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_0700.CR3` | 34095786 | 2026:10:21 18:53:43.20 | slight | L |
| 46 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_0882.CR3` | 34486954 | 2026:10:21 18:58:22.18 | slight | L |
| 47 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/102EOSR5/R52_1333.CR3` | 21143722 | 2026:10:24 19:42:58.30 | slight | L |
| 48 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/101EOSR5/R52_0168.CR3` | 26244778 | 2026:10:24 18:10:34.03 | slight | L |
| 49 | card -> Band Octave / burst view | `<raws>/testsets/card2-bursts-2026-10-24/101EOSR5/R52_0398.CR3` | 20123306 | 2026:10:24 18:18:21.89 | slight | T |
| 50 | card -> Band Octave / burst view | `<raws>/testsets/card-eyebox-bursts-2026-10-21/R52_0272.CR3` | 32385706 | 2026:10:21 18:37:05.05 | slight | E |

## 5. View-swap results, router judgement, full-burst grades, gated burst relativity (2026-10-25)

Labels, all human:
- the 30 N frames regraded on plain crops (`nplain-grading`);
- all 446 frames of the two real-burst testsets graded in the Band Octave / burst view (`bandoct-grading`);
- the earlier grades.

Owner: motion tags are incomplete on the 1/120 shoot, so untagged card-2 softs may be motion. They are shown with and without.
Scripts: `<magpie-data>/eagle-router2/` e_swap, f_reg, g_eval, h_ci, i_router (outputs *.out).

### 5.1 View effect (pre-registered: new grade minus old grade, same frames)

| swap | n | mean | more lenient | same | stricter | transitions (old -> new) |
|---|---|---|---|---|---|---|
| N birds, Band Octave -> plain crop | 30 | **-0.27 level** | 9 | 20 | 1 | slight -> sharp 5, soft -> slight 4, sharp -> slight 1 |
| card eyes, plain crop -> Band Octave | 18 | +0.06 | 1 | 15 | 2 | - |

- On N the view effect is the same in every class: E -0.25, T -0.27, L -0.33.
- The view effect is real for the birds (the burst view made the owner stricter by about a quarter level) and absent for the eyes.

### 5.2 Content effect and the router criteria (pre-registered; labels on the plain-crop standard)

**Criterion 1: owner-sharp median u per class** (N plain 30, card 1 21, card 2 28, non-motion):

| arm | E | T | L | spread |
|---|---|---|---|---|
| u_fb | 1.68 (n 10) | 1.17 (n 13) | 1.56 (n 32) | 0.50 oct |
| **Band Ratio D** | 2.33 | 2.34 | 2.11 | **0.23 oct** |
| router class pick (raw) | 2.33 | 1.17 | 1.56 | 1.16 oct |

- Router with per-class offsets held out by set:
  - offsets from the cards (E +0.50, T +0.05, L -0.08), applied to N: spread 0.79;
  - offsets from N (E +0.84, T -0.41, L -0.16), applied to the cards: spread 0.79.
  - The offsets do not transfer between sets.
- **Router: killed by criterion 1** (0.79 > 0.25). Criterion 5 fails too: a class change moves u by a median 0.40 octave, q90 1.04
  (same class: 0.16 / 0.75).

**Criteria 2 and 3** (N original grades, within bursts):

| arm | N pairs | N AUC | card 1 AUC | card 2 AUC |
|---|---|---|---|---|
| mg_rank | 80.2 % | 0.784 | - | - |
| u_fb | 84.8 % | 0.811 | 0.722 | 0.635 |
| **Band Ratio D** | 83.0 % | 0.830 | **0.844** | **0.760** |
| router (held out) | 82.4 % | 0.768 | 0.744 | 0.708 |

- **Band Ratio alone, with no router, meets criteria 1-3:** spread 0.23 octave, N pairs 83.0 % against mg_rank's 80.2 %, card AUCs
  0.84 / 0.76.
- Criterion 4 (validate.py pair table) still needs sparrow.
- Criterion 6: Band Ratio passes 1262 > 1261 and 0609 > 0608; it ties 1969 / 1966 under its 0.60 floor, so the floor must move.
- **Content effect:** once labels are on one standard, the content offset is small for Band Ratio (0.23 octave) and 0.5 octave for
  u_fb (texture reads sharper). The large N-vs-eyes gap of u_fb is content plus the 0.27-level view effect, not the view alone.

### 5.3 Full-burst grades: within-burst pair agreement

67 bursts (44 with graded pairs), 446 frames.
- Burst type is set by registration links: consecutive frames that pass the Burst Smear guards (NCC >= 0.60, unique peak or camera
  prior, dt <= 0.5 s). A burst is **dynamic** when fewer than 80 % of its links pass (rule fixed before scoring).
- Links: ok 260, ambiguous 78, no neighbour in time 30, aperture 6, other 5.
- Result: 37 dynamic bursts (281 frames) and 30 static-ish (165 frames).

| arm | all (570 pairs) | static-ish (171) | dynamic (399) | card 1 / card 2 | card-2 untagged softs dropped | pooled AUC |
|---|---|---|---|---|---|---|
| mg_rank (burst) | 69.8 % [61.9, 77.2] | 66.1 % | 71.4 % | 74.3 / 67.5 | 71.6 % | 0.616 |
| u_fb | 65.4 % | 77.8 % [60.0, 87.6] | 60.2 % [48.9, 71.2] | 52.4 / 72.0 | 66.9 % | 0.693 |
| A5 own Stage A | 70.2 % | 69.0 % | 70.7 % | 70.7 / 69.9 | 71.6 % | 0.508 |
| Band Ratio D | 61.5 % | 76.9 % [59.2, 89.3] | 54.9 % [42.9, 66.7] | 55.8 / 64.4 | 66.1 % | 0.662 |
| router form | 65.6 % | 74.9 % | 61.7 % | 52.9 / 72.0 | 65.5 % | 0.700 |
| gated (below) | 69.8 % | 67.3 % | 70.9 % | 71.7 / 68.9 | 71.4 % | - |

Burst-bootstrap CIs (44 bursts) overlap everywhere: no arm differs from mg_rank significantly in any cell (`h_ci.out`).

Pattern:
- The one-shot level readings (u_fb, Band Ratio) are better on static-ish bursts (77-78 % vs 66 %) and worse on dynamic ones
  (55-60 % vs 71 %).
- The burst-relative Stage-A order (mg_rank, or A5, which orders the same way) is flat at 66-71 % in both.

### 5.4 Gated burst relativity (the owner's question)

**Design.** Frames chained by verified links form a group. Inside a group the comparison is burst-relative (burst_explain over the
group only); across groups, and for single frames, it is one-shot (A5, the same Stage-A order without a burst).

**On these bursts:**
- 373 of 446 frames (84 %) sit in a verified chain of two or more: all 165 static-ish frames and 208 of the 281 dynamic ones.
- Gating changes nothing measurable: 69.8 % overall, -0.5 points [-3.9, +3.1] on dynamic, +1.2 [-1.4, +4.1] on static-ish.
- mg_rank's errors are not where the content fails to match: pairs inside one verified chain 70.5 %, pairs across chains 69.4 %.

**Answer to the owner (inference, these 44 bursts).**
- On portrait bursts, burst relativity did not break on dynamic content. The Stage-A order is about 70 % right on dynamic and
  static-ish bursts alike.
- What breaks on dynamic content are the one-shot LEVEL readings: their content dependence is no longer constant inside the burst.
- Registration-gated relativity is cheap and safe (84 % of frames would keep the burst path), but it does not buy accuracy here,
  because the frames it would exclude are not the ones mg_rank gets wrong.
- The remaining errors (about 30 %) sit in both burst types and need a better reading, not a different burst rule.
- Caveats:
  - Card-2 bursts carry incomplete motion tags: the owner's untagged softs may be smear, which no sharpness reading here measures.
  - The dynamic-bird case (BIF) is not in this set, and that is where the owner's concern is strongest. A gated test there needs
    graded bird-in-flight bursts.

**Next (proposal).**
1. Band Ratio D as the one-shot NUMBER (criteria 1-3 met; floor lowered so 1969 / 1966 do not tie), with sparrow's pair table
   (criterion 4).
2. Keep the in-burst order from the burst-relative Stage A while it shows no dynamic-content failure, with registration gating as
   a guard (no measurable cost).
3. Collect graded bird-in-flight bursts to test the gate where it should matter.

## 6. Bird-in-flight bursts (owner grades, human, NORMAL view = plain-crop standard, 2026-10-25)

Data and method:
- `testsets/bif-bursts-2026-10-24`: 116 frames, 3 bursts after the capture-gap rule. 2388 / 2389 have no AF box.
- Readings measured at main with the runtime code (`<magpie-data>/eagle-bif/a_collect.py`). Analysis as in section 5
  (`b_eval.py`, `c_perburst.py`).
- wrongpart / nosubject frames are left out of the pairs and examined separately.

**All three bursts are dynamic by the registration rule.** Verified links: 3 / 21, 18 / 44, 21 / 46. Link states: ambiguous 43,
ok 31, no matching content 13, aperture 11, other 13. Only 53 of 114 frames sit in a verified chain.

**Within-burst pairs** (146 pairs; clean graded frames):

| arm | all | burst 2390-2411 (23 pairs) | 2622-2666 (85) | 2696-2742 (38) | pooled AUC |
|---|---|---|---|---|---|
| mg_rank (burst) | 67.8 % | 56.5 | 61.2 | 89.5 | 0.467 |
| u_fb (one-shot) | **87.7 %** | 78.3 | 98.8 | 68.4 | **0.833** |
| A5 own Stage A (one-shot) | 82.2 % | 60.9 | 84.7 | 89.5 | 0.837 |
| Band Ratio D | 73.3 % | 78.3 | 100.0 | 10.5 | 0.750 |
| gated (burst inside chains, else A5) | 82.2 % | - | - | - | - |

- Burst 2696-2742 has 38 owner-sharp frames and one not-sharp frame, so its 38 pairs hang on one frame.
- With 3 bursts no CI is meaningful.
- The direction agrees with the owner's concern: on bird-in-flight bursts the burst-relative order (mg_rank) is the worst arm, and
  one-shot readings do better in two of three bursts.

**Mechanism** (from the debug frame R52_2706 of the same burst, note `2026-10-25-underexposure-2706.md`):
- The AF box falls alternately on the dark bird and on bright sky; the target level spans 43-2609 DN within one burst.
- The burst-centred Detail SNR terms read a darker target as blurrier.
- On static portrait bursts (section 5) the exposure of the target is nearly constant, so the same centring did not hurt.

**wrongpart / nosubject frames** (AF box off the bird; median rank percentile inside the burst, 0 = judged sharpest; top-3 count):

| frames | mg_rank | u_fb | A5 | Band Ratio |
|---|---|---|---|---|
| owner-sharp (60) | 0.42 | 0.28 | 0.33 | 0.36 |
| **wrongpart (24)** | **0.39, 3 in top 3** | 0.76, 0 | 0.64, 0 | 0.72, 0 |
| nosubject (21; 11 already Empty Target) | 0.76 | 0.86 | 0.80 | 0.48, 3 in top 3 |

- mg_rank rates frames whose AF box is on the background as sharp as owner-sharp frames: burst-relative background texture wins.
- The one-shot arms push them down.

**Answer to the owner's question (inference, 3 bursts).** Yes: on dynamic content the shipped burst relativity cannot be relied on,
and the reason is specific. It centres exposure-dependent terms (Detail SNR) within a burst whose target exposure and content
change frame to frame.
- Registration gating does not rescue it: only 46 % of bird frames chain.
- The fix that helps both cases is to remove the exposure / contrast dependence from the terms: Band Ratio instead of absolute
  Detail SNR, and noise only in the limit (`notes/eagle/2026-10-25-underexposure-2706.md`, fix target `field/merged.py` Stage A).
  Then rank one-shot or burst-relative only inside verified chains.
- Needs the pair table (H / C / P) after a refit, and more bird-in-flight bursts.
