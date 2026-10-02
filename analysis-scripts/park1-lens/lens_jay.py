"""Analyst's by-eye labels (unblinded) for the two WAT-off jay bursts, which are not in the blind rating set:
B190 = 101EOSR5/R52_1170-1182, B191 = R52_1183-1220 (views: analysis-scripts/park1/phaseA2/view/B190_1.jpg, B191_1..3.jpg).
Both: jay perched in a willow the whole burst (no takeoff; B190 frames 11-12 are a reframe with no subject box).
scene / clutter use the raters' categories: foliage (willow), some (branches cross near / in front of the bird).
They enter the analysis as perched ('JAY', phase 'perch') and are dropped in the sensitivity runs (--nojay)."""

import pandas as pd
from lens_load import OUT

pd.DataFrame(
    [
        dict(B=190, takeoff='no', t0=float('nan'), scene='foliage', clutter='some'),
        dict(B=191, takeoff='no', t0=float('nan'), scene='foliage', clutter='some'),
    ]
).to_csv(OUT + 'jay_labels.csv', index=False)
print(open(OUT + 'jay_labels.csv').read())
