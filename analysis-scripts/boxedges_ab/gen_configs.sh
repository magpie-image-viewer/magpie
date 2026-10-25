#!/bin/bash
# THROWAWAY spike helper (sparrow-boxedges-ab round 2): print the configuration list, one per line: NAME|ENV settings.
# Single scale: tile T in 80 120 160 240, NOFF 1 (one grid), 2 and 4 with independent (ind) or diagonal (diag) grids.
# Multi scale: {80,160}, {120,240}, {80,160,240} at NOFF 1 and 2, independent grids, pooled tiles or median of per-scale quantiles.
# The default (current behaviour) is t160_o4_ind.
for t in 80 120 160 240; do
    echo "t${t}_o1|MAGPIE_ES_TILE=$t MAGPIE_ES_NOFF=1"
    for o in 2 4; do
        echo "t${t}_o${o}_ind|MAGPIE_ES_TILE=$t MAGPIE_ES_NOFF=$o"
        echo "t${t}_o${o}_diag|MAGPIE_ES_TILE=$t MAGPIE_ES_NOFF=$o SHARP_TILES=legacy"
    done
done
for o in 1 2; do
    for agg in pool median; do
        echo "s80-160_o${o}_${agg}|MAGPIE_ES_TILE=160 MAGPIE_ES_NOFF=$o MAGPIE_ES_SCALES=80,160 MAGPIE_ES_SCALE_AGG=$agg"
        echo "s120-240_o${o}_${agg}|MAGPIE_ES_TILE=120 MAGPIE_ES_NOFF=$o MAGPIE_ES_SCALES=120,240 MAGPIE_ES_SCALE_AGG=$agg"
        echo "s80-160-240_o${o}_${agg}|MAGPIE_ES_TILE=160 MAGPIE_ES_NOFF=$o MAGPIE_ES_SCALES=80,160,240 MAGPIE_ES_SCALE_AGG=$agg"
    done
done
