# THROWAWAY research tooling (phone-rater kit, 2026-10-10). Not runtime code: nothing under field/, the viewer or sharplib
# imports it. Raw folders, drives and cards are read only; every output goes to the round's scratch folder.
"""raterkit: one reusable phone rater for rating rounds.

A round is a config file (round.toml or round.json) plus a function that selects frames. The kit does the rest:

  config    load and check the round config
  items     build items.json, config.json, strata.csv and the crops img/ from selected rows
  crop      the fixed 100 % crop with context (embedded JPEG at native scale, clamped at the frame edges)
  exclude   the registry of every frame ever shown (or graded), so a new round only gets new frames
  server    the stdlib server (page, items, images, picks; append-only picks.csv and picks.log.csv)
  net       Wi-Fi address helper and the ufw command; refuses to bind 0.0.0.0
  pool      af_field frames.csv reader, symlinks into scratch, focus-pulse burst finder, per-burst caps
  analysis  picks replay, bootstrap CIs, paired differences, AUC, ISO bands, the cards-mode pick-to-label rule

Command line: python -m raterkit serve|stop|status <round dir>; python -m raterkit registry backfill|count|check.
See README.md of the analysis-scripts/rater folder.
"""

__version__ = '1.0'
