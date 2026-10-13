# Spike: removing the No-Edge Rule (2026-10-14)

User, 2026-10-14: "I think we need to get rid of the noedge rule, it seems to do more harm than good for all of the shots."

Scripts: `analysis-scripts/noedge/` (throwaway). Outputs: `$MAGPIE_DATA/_scratch/noedge/spike-1014/results.md`.

## Variants

The missing `fa_tile75` is filled only on frames that the No-Edge Rule marks *noedge* today; overnoise is unchanged.

- `A_min`: fit minimum, 0.0859.
- `A_p1`: fit 1st percentile, 0.0937.
- `B_med`: fit median, 0.2071.
- `B_fapq`: `fa_p` mapped to the `fa_tile75` quantile.
- `C_drop`: 4-input refit without `fa_tile75`.

## Focus-stack ladders (physical labels, not human)

There are 2334 noedge frames. Recovery is the share of noedge frames under 3 px of blur that become sharp or likely (n 27). False sharp is the share of noedge frames over 6 px of blur that become sharp or likely (n 2274).

- `A_min`: recovery 81.5 %, false sharp 13.9 %, false sharp at the sharp level alone 3.1 %.
- `A_p1`: recovery 81.5 %, false sharp 17.2 %.
- `B_med`: recovery 92.6 %, false sharp 49.6 %, false sharp at the sharp level alone 34.1 %.
- `B_fapq`: recovery 92.6 %, false sharp 37.3 %.
- `C_drop`: recovery 88.9 %, false sharp 43.4 %.
- Reference, frames the model scores today: 14.4 % of those over 6 px read sharp or likely (n 443), and 89.7 % of those under 3 px (n 68).

## Human sets (the user's grades and pair picks)

- G (854 graded frames): 11 are noedge, too few to judge. Every paired AUC difference has a CI that includes 0; for `A_min` it is +0.0024 [-0.0013, +0.0092].
- G noedge frames by user grade: 4 sharp, 1 slight, 3 soft, 3 verysoft.
  - `A_min` keeps the 4 sharp frames at unsure.
  - `B_med` lifts 3 of the 4 sharp frames to likely.
- P (pair picks) and N (near-miss set): 0 noedge frames, so neither set can show an effect.

## Reading (magpie)

- In the user's rated bursts, noedge is rare: 11 of 854 frames, 0 in P and N. It is common on low-contrast still-life stacks.
- `A_min` treats a missing edge as the weakest edge seen in the fit. On the ladders it matches the false-sharp rate that scored frames have today (13.9 % against 14.4 %) and recovers most in-focus frames.
- The median and quantile fills let 35-50 % of clearly blurred frames read sharp or likely.
- The 10 % kill line in the brief sat below the model's own rate on scored frames, so the fair bar is that 14.4 %.
- The recovery count is small (27 frames under 3 px); the planned f/5.6 stacks will sample the sharp end better.
