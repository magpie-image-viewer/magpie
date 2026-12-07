# Burst hill-climb comparison (parked, 2026-12-08)

Owner, 2026-12-08: "we'll have a hill-climbing comparison tool later on to pick the best shot from the burst."

Status: parked, not designed. Recorded so the browser port leaves room for it.

## Idea as understood (to confirm with the owner)

- Pick the best frame of a burst by direct comparison instead of rating every frame: keep a current best, show it beside a
  challenger, keep the winner, move on (a king-of-the-hill pass over the burst).
- Start from the Fusion Score order (best first) so the first holder is likely the winner and few comparisons are needed;
  scores stay hidden while comparing if the owner wants blind picks.
- Result: the hero pick of the burst (Shift+H today), and optionally a pick/reject for the losers.

## Relation to what exists

- Pair Rating (pairs.html) rank mode already ranks a whole burst from pair answers; that is a research tool and stays native
  only for now (owner, Q16). The hill-climb tool is a culling tool for every user, so it belongs in the browser build.
- Compare (Q) in the Image view already shows two frames side by side; the tool could be a mode of it.
- Owner picks made with it are pair picks of a kind (winner over challenger) and could feed the ground-truth sets later;
  count them apart from the pre-registered pair sets.

## Open questions for the owner

1. A mode of Compare, or its own screen?
2. Blind (no scores shown) or with scores?
3. Only the best frame, or a top-N?
