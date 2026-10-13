# Spike: f/4 and f/5.6 focus-stack ladders and virtual AF boxes (2026-10-14)

All labels here are physical blur-disc sizes computed from the lens focus distance (agent-made), not the user's ratings.

Scripts (throwaway):

- `analysis-scripts/ladders/04_patch_select.py`, `05_patch_measure.py`, `06_patch_eval.py`.
- `analysis-scripts/noedge/03_f4_variants.py`.

Outputs: `$MAGPIE_DATA/_scratch/card-1014b/` (`field-out/`, `ladders/`).

## Data

- 1650 CR3 frames in 33 stacks of 50 frames; 30 stacks (1500 frames) were labelled.
- Scenes:
  - pen with clip, at f/4 and f/5.6;
  - printed card;
  - cork disc at f/4 and f/5.6;
  - gnome toy (knit hat).
- ISO 100 to 25600; there is no stack at ISO 1600-5000.
- The scene-8 gnome stacks at ISO 6400 and above have no low-ISO twin to fix the subject distance, so they are not labelled.

## Sharp end still undersampled

- 65 frames lie under 3 px (old set: 100), and only 31 pairs have both frames under 3 px.
- Near focus, the median blur step between frames is about 2.7 px at both f/4 and f/5.6.
- Likely cause (magpie): the camera's focus-bracketing step width is defined relative to the depth of field. Stopping down therefore does not shrink the blur per step.
- A target tilted in depth (for example a ruler or a printed page at about 45 degrees) gives a continuous range of blur within each frame. Virtual AF boxes along the tilt would then sample the sharp end densely.

## AF-box levels against blur (today, merged11u)

The four groups are blur bins: under 1.5 px, 1.5-3 px, 3-6 px and 6-12 px.

- Sharp share: 81 %, 79 %, 55 % and 1.5 %.
- The 3-6 px bin also has 17 % likely and 19 % noedge.
- ISO under 1600: 92 % / 90 % / 75 % sharp in the three sharpest bins.
- ISO 6400 and above: 75 % / 72 % / 44 % sharp in the same bins.

## Virtual AF boxes (126 patches, 26100 patch-frames)

- Patch distance comes from the peak of the JPEG band-pass energy; no evaluated reading enters it.
- Most patches are textures (pen, card text, cork, knit hat). The edge/texture classifier is weak and treated as unverified.
- Sharp share by blur bin (under 1.5, 1.5-3, 3-6, 6-12 px): 73 %, 64 %, 28 %, 2 %.
  - By ISO: 87 / 82 / 44 % under ISO 1600, 66 / 53 / 18 % at ISO 6400 and above.
- Noedge under 3 px:
  - all patches: 2.5 % (n 1162), against 7-11 % for the AF box;
  - low-contrast texture under ISO 1600: 15.1 % (n 106).
- Within-stack pair accuracy:

  | Reading | All pairs | Both frames under 6 px |
  |---|---|---|
  | mg_p | 0.656 | 0.851 |
  | raw_ew_x | 0.713 | 0.845 |
  | raw_ew_share | 0.900 | 0.587 |

- The reverse-label check (peak from `raw_ew_core`) kept only 10 patches; it is too thin to confirm anything.
- Green Detail was not evaluated on the patches. Its circularity question from the overnoise spike stays open.

## No-Edge fill variants

Recovery is the share of noedge frames under 3 px that read sharp or likely. False sharp is the share of noedge frames over 6 px that read sharp or likely; the share at the sharp level alone is in brackets.

- AF box, old and new sets together:
  - frames scored today, for reference: recovery 94.2 % (n 121), false sharp 11.6 % (2.6 %);
  - `A_min`: recovery 81.8 % (n 33), false sharp 13.7 % (3.4 %) on n 2966;
  - `B_med`: false sharp 46.6 % (31.4 %);
  - `C_drop`: false sharp 40.7 % (22.9 %).
- Patches:
  - frames scored today: false sharp 6.5 % (1.4 %);
  - `A_min`: false sharp 14.0 % (5.6 %), recovery 96.6 % (n 29).
- `A_min` by ISO band:
  - under ISO 1600: false sharp 2.0 % (0.0 %) on the patches and 5.1 % on the new AF box;
  - ISO 6400 and above: false sharp 19.3 % (8.1 %) on the patches and 16.3 % (6.3 %) on the new AF box.
- Reading (magpie): the floor fill is safe at low noise. At high noise a missing edge tile is often noise hiding the edge, and the fill leaks false sharp frames. A noise-dependent rule fits: fill below a noise threshold, keep withholding the level above it. The threshold should be set on these stacks.
