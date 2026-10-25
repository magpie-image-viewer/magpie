# Stack-card peak grading: v3 level too strict on in-focus frames

magpie, 2026-10-25. The owner graded 16 stack-card frames in a scratch viewer: 12 Burst Octaves peak frames (2 per ISO,
800-25600) and 4 controls 6-7 frames past the peak, shuffled names. Setup, key and scorer in
`magpie-data/cardpeak-grading/` (`key.csv`, `score.py`); per-frame grades stay out of the repository. The frames are
multi-point AF with no AF box, so the owner set a sharpness point instead of a box; most points fall inside the
stack box (two sit just above it). Owner: "I'm not certain about the absolute sharpness ratings, but sharp vs soft
should be accurate." Owner grades are human ground truth; v3 = eagle's level v3 prototype (stored Box Edges), S27 =
merged27.

Owner: all 12 peaks in focus (6 sharp, 6 slight), all 4 controls soft. Use the binary split; the sharp/slight split is
low-confidence by the owner's own words.

| | v3 | merged27 |
|---|---|---|
| in-focus vs soft AUC on S (48 pairs) | 0.958 | 0.875 |
| owner in-focus peaks read Soft or Very soft | 5/12 (all Very soft) | 3/12 |
| owner-sharp peaks read Soft or Very soft | 2/6 | 2/6 |
| controls read Soft or Very soft | 4/4 | 4/4 |
| within one level (4-level) | 11/16 | 13/16 |

- v3 ranks in-focus above soft better, but its level puts 5 of 12 in-focus peaks at Very soft, including frames at
  ISO 1600 and 3200. The over-strict level is not only an eye-box / small-box content effect and not only noise: it
  shows on the stack card's own target at low ISO.
- Neither model separates the owner's sharp from slight peaks (low-confidence labels).
- Consequence for the content-correction job (option b): the level offset has to be explained on this card too.
  These grades are acceptance checks, never fit targets.
