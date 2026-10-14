# NN sharpness run 2: results on the human test sets (2026-10-14)

Run 2 adds real defocus tiles (focus-ladder blur disc and DPRaw disparity, agent physical labels) and a within-stack ranking
loss to the run 1 synthetic pool. Three models, trained on the user's laptop (RTX 4070, about 11 min each): run2 (fine-tune
from run 1, seed 0), run2s (from scratch, seed 0), run2-seed1 (fine-tune, seed 1). Copies and outputs:
`$MAGPIE_DATA/_scratch/nn-design/{run2,run2s,run2-seed1}/`, eval outputs beside them. Scripts: `analysis-scripts/nn/eval.py`,
`ladder.py`, plus the throwaway `paired_eval.py`, `paired_ladder.py`, `hiiso_check.py`, `timing.py`.

Protocol identical to run 1 (`notes/2026-10-15-nn-run1-results.md`). Labels: P, G, N and hiiso are the user's own (human);
the laptop's real-tile val/test numbers (v_rpair test 0.897 / 0.900 / 0.870) are agent physical labels. Burst-bootstrap 95 % CIs.
The input check passed: kit2/train.py builds the same input and head as eval.py.

## Numbers (run1 / run2 / run2s / run2-seed1)

- P pair accuracy, pair crop: 0.824 / 0.765 / 0.805 / 0.799 (1381 pairs, 40 bursts). Registered crop: 0.798 / 0.784 / 0.791 / 0.799.
- P, ISO >= 6400, registered crop (367 pairs): 0.703 / 0.749 / 0.763 / 0.757.
- P, net - (merged11 + Registered Green Detail), registered crop, pooled: +0.003 / -0.012 / -0.009 / +0.002, all CIs span 0.
  At ISO >= 6400: -0.014 / +0.034 [-0.037, +0.119] / +0.034 [-0.032, +0.111] / +0.037 [-0.050, +0.126].
- P, net - linear control, pair crop: -0.019 / -0.078 [-0.152, -0.009] / -0.038 / -0.043.
- G AUC (merged11 0.929), pooled: 0.896 / 0.838 / 0.824 / 0.856; diff vs merged11 -0.033 / -0.091 / -0.106 / -0.074, all CIs below 0.
  ISO 1600-5000: -0.026 / -0.088 / -0.088 / -0.066 (CIs below 0). ISO >= 6400: -0.034 / -0.032 / -0.047 / -0.047.
- N within-burst accuracy (merged11 0.846): 0.856 / 0.802 / 0.790 / 0.820.
- LOBO combination merged11 + S1 + net on P: +0.000 / -0.014 / +0.003 / +0.000.
- hiiso human picks (6 stacks, 110 non-tie pairs), 480 px crop at the AF box centre, unregistered: 0.827 / 0.918 / 0.909 / 0.918
  against mg_p 0.727. Caveat: mg_p exists for only 35 of 54 frames and the missing ones count as lowest, which handicaps mg_p;
  6 correlated stacks. A hint, not evidence.
- Inference, 480 px crop, onnxruntime CPU: about 12 ms on 1 thread, 3 ms on 8 threads (all four models; run 1's earlier 24.9 / 7.4 ms
  was probably measured under load).

## Verdict (magpie)

Kill run 2 as a general runtime candidate: it loses to merged11 on the graded set at every ISO band (worse than run 1),
does not beat run 1 or the linear control on the pair picks, and adds nothing to merged11 + Registered Green Detail pooled.
Training on agent physical labels did not transfer to the user's picks at normal ISO.

Open: a high-noise-only role. At ISO >= 6400 on P it gains about +0.05 over run 1 and +0.035 over the current score (CI spans 0),
and it leads on the tiny hiiso set. It is the same open question as Band Ladder: judge both on the new extreme-ISO bursts
(user, 2026-10-14: shooting more tomorrow), on the same rows as mg_p + Green Detail + Band Ladder, with the frames that have no
mg_p handled explicitly instead of ranked lowest.
