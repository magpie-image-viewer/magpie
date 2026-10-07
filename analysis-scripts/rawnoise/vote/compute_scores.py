# THROWAWAY research code (regime vote spike, 2026-10-07). Not runtime. numpy only.
"""Leave-one-burst-out scores of every vote form, the global logistic and the Fusion baselines, both targets, saved to
$VOTE_OUT/scores_vote.npz (keys '<target>|<config>|<form>', target a = sharp vs rest, b = sharp+slight vs soft+verysoft).
Configs: 'N1K1' one regime (control), 'N3K1' noise only, 'N1K3' content only, 'N3K3' (primary), 'N2K3'; sensitivity of the
noise variable: 'N3aK1' / 'N3aK3' (tertiles of the measured gain a), 'N3fK1' (tertiles of fa_sn, the JPEG noise sigma).
Usage: VOTE_LABELS=854|fresh compute_scores.py   (fresh: grades of the fresh ratings copy, file scores_vote_fresh.npz)"""

import os
import time

import numpy as np

import votelib as V
import voting as W
import v3lib as L

CONFIGS = [(1, 1, 'snr_zone', 'N1K1'), (3, 1, 'snr_zone', 'N3K1'), (1, 3, 'snr_zone', 'N1K3'), (3, 3, 'snr_zone', 'N3K3'),
           (2, 3, 'snr_zone', 'N2K3'), (3, 1, 'a', 'N3aK1'), (3, 3, 'a', 'N3aK3'), (3, 1, 'fa_sn', 'N3fK1')]  # fmt: skip


def main():
    t0 = time.time()
    labels = os.environ.get('VOTE_LABELS', '854')
    D = V.load(labels)
    R = np.stack([D[r] for r in V.READERS], 1)
    G = D['group']
    print(f'labels {labels}: rows {D["n"]}, bursts {len(np.unique(G))}, sharp {int(D["y_a"].sum())}', flush=True)
    S = {}
    for tg in ('a', 'b'):
        y = D['y_' + tg]
        for nk, ck, nvar, cfg in CONFIGS:
            o = W.lobo_votes(D, R, y, nk, ck, nvar)
            for k, v in o.items():
                S[f'{tg}|{cfg}|{k}'] = v
            print(tg, cfg, f'{time.time() - t0:.0f}s', flush=True)
        S[f'{tg}|glm|all_readers'] = L.lobo(R, y, G, W.LAM)
        j4 = np.stack([D['fa_p'], D['fa_tile75'], D['v1_post'], D['lum_z2_log10']], 1)
        S[f'{tg}|fusion|M_v1'] = W.lobo_m4(j4, D['Ln'], y, G)
        S[f'{tg}|fusion|JPEGonly'] = W.lobo_m4(
            np.stack([D['fa_p'], D['fa_tile75'], D['lum_z2_log10']], 1), D['Ln'], y, G
        )
    os.makedirs(V.OUT, exist_ok=True)
    np.savez(os.path.join(V.OUT, 'scores_vote.npz' if labels == '854' else f'scores_vote_{labels}.npz'), **S)
    if labels == '854':
        z = np.load(os.path.join(V.RN, 'rank', 'oof_854.npz'))
        for tg in ('a', 'b'):
            print(
                f'M_v1 4-input vs rank spike M_v1 (7-input) target {tg}: AUC ours {L.auc(S[tg + "|fusion|M_v1"], D["y_" + tg]):.4f}, rank spike {L.auc(z[tg + "_M_v1"], D["y_" + tg]):.4f}'
            )
    print(f'total {time.time() - t0:.0f}s')


if __name__ == '__main__':
    main()
