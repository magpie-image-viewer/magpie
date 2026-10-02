"""Episode-level EXIF concordance: EXIF class by whether the strip predicts an EXIF bin reversal, and by box switch.
python3 concord.py > concord.txt"""

from lib import *

for est in ('af', 'cen'):
    E = pd.read_pickle(f'{W}/wob_{est}_ep.pkl')
    print(f'== estimator {est}: episodes {len(E)}')
    print(pd.crosstab([E.kind, E.pred_rev], E.exif, margins=True).to_string())
    print(pd.crosstab([E.kind, E.box_switch], E.exif).to_string())
    print(pd.crosstab([E.kind, E.after_rev], E.exif).to_string())
    art = E[(E.exif == 'FLAT') & E.pred_rev]
    print(
        'demonstrable strip artefacts (FLAT although a reversal is predicted):',
        len(art),
        'episodes,',
        art.tk.nunique(),
        'takeoffs,',
        len({(r.batch, f) for r in art.itertuples() for f in r.files.split(';')}),
        'stills',
    )
    print(art[['batch', 'kind', 'file0', 'file1', 'amp']].to_string(index=False))
