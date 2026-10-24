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
