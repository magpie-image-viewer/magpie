"""Exploratory split of the two nominal secondary leads that are continuous (pre-twig focus lag, pre-twig signed focus
error) by session half; per-takeoff values from sec15.csv.  usage: python3 lagsplit15.py > lagsplit15.txt"""

import sys
import numpy as np, pandas as pd

sys.path.insert(0, __import__('os').path.dirname(__import__('os').path.abspath(__file__)))
from lib15 import *

S = pd.read_csv(f'{SP}/sec15.csv')
S['half'] = np.where(S.flight <= 44, '5-44', '45-84')
for k in ['pre_flag', 'pre_err', 'pre_infocus']:
    for h, g in [('all', S)] + list(S.groupby('half')):
        X = g[['TS', 'scen', k]].dropna()
        obs, p = perm_strat(X[k].values, X.TS.values, X.scen.values, lambda v, gg, s: strat_diff(v, gg, s, -2), B=10000)
        cm = X.groupby(['TS', 'scen'])[k].median().round(1).to_dict()
        print(
            f'{k:12} flights {h:6}: -2 minus +2 = {obs:+.2f} (perm p {p:.3f}); medians by (TS, type) {cm}; n {len(X)}'
        )
