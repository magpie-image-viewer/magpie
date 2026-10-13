# Focus-stack ladders from the 2026-10-13 card (physical labels): first results

Spike by sparrow, scripts `analysis-scripts/ladders/` (throwaway), outputs `$MAGPIE_DATA/_scratch/card-1014/ladders/`
(labels.csv, metrics.md, contact.png). Shots: 3621 CR3 on the user's exFAT SSD, folder `2026-October-13-14` (copied from
the card 2026-10-14, 218.6 GB, names and sizes verified). Labels are PHYSICAL (blur-disc diameter from the focus
distance, the lens and the f-number; subject distance z from the lowest-ISO twin's peak), not the user's ratings.

## Data

- 85 stacks (79 with >= 14 frames), 16 scenes (gnome toy, badge, cork disc, ruler, receipt, cloth, clamp, orange,
  tripod), each scene as an ISO ladder 100..51200 at 50 mm f/2 (a few at f/2.8), and a cork disc at 400 mm
  (70-200 + 2x) f/5.6 and f/11, ISO 100..25600. 71 stacks, 15 scenes, 3202 frames labelled.
- fd_mm (maker notes 0x4058) is noisy, not monotone: smoothed with a degree-4 polynomial over the frame index (rms 0.8 mm
  at 50 mm, 6-9 mm at 400 mm = 2-4 px of blur there).
- The sharp end is barely sampled: frames per |c| bin <1.5 px 51, 1.5-3 px 49, 3-6 px 105, 6-12 px 208, >12 px 2789.
  The bracket step near focus is about 3.5 px of blur at 50 mm f/2, so a stack has about 2 frames under 3 px. Pairs with
  both frames under 3 px: 28 in total. The data rank coarse defocus well and cannot rank the sharp end.

## Ranking within stacks (pair accuracy, stack bootstrap 95 % CI)

- box_std 0.971, raw_ew_share 0.879, raw_ew_core 0.878, gd_z 0.783, gd_rel 0.723, mg_p 0.623 [0.595, 0.651],
  mg_p_base 0.611. Large-blur pairs dominate; box_std (contrast) wins there by construction. mg_p exists on only 17.9 %
  of frames (crisp edge needed); mg_p saturates at 6 px, gd_z at 48 px.
- Registered Green Detail term: mg_p - mg_p_base +0.012 [+0.004, +0.026] (scene level +0.012 [+0.001, +0.029]): the term
  helps on physical labels too, small as expected.
- gd_z is circular in variant A (z from its own peak); variant B (z from box_std) gives the same z within 0.5-2 mm.

## Levels against the physical blur (af_field levels, merged11u)

| |c| bin | frames | sharp | likely | unsure | noedge | overnoise |
|---|---|---|---|---|---|---|
| 0-1.5 px | 51 | 54.9 % | 3.9 % | 7.8 % | 25.5 % | 7.8 % |
| 1.5-3 px | 49 | 55.1 % | 8.2 % | 6.1 % | 28.6 % | 2.0 % |
| 3-6 px | 105 | 36.2 % | 19.0 % | 4.8 % | 31.4 % | 8.6 % |
| 6-12 px | 208 | 6.7 % | 12.0 % | 31.7 % | 40.9 % | 8.7 % |
| >12 px | 2789 | 0.0 % | 0.9 % | 11.2 % | 78.5 % | 9.3 % |

## Reading (magpie)

Two failure modes show on physical labels, matching the user's strict-rating goal:
1. In focus but "no edge": 25-30 % of frames under 3 px get no level (low-contrast subjects: cloth, cork, orange).
2. Too lenient: 36 % of frames at 3-6 px read sharp (the user's Soft starts at 3 px).
The sharp-end ordering itself cannot be judged on these stacks (bracket step too coarse). A future stack should use a
finer focus step near focus (or 50 mm at f/4-f/5.6, which halves the blur per step) and start just in front of focus.
