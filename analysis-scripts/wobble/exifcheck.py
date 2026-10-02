"""Settings per file re-read with exiftool from every raw (exif_all.sh) vs the values in the CSVs used here.
python3 exifcheck.py > exifcheck.txt"""

from lib import *

cols = ['file', 'time', 'case', 'ts', 'ad', 'fnum', 'fd_lo', 'fd_hi', 'w', 'h', 'quality', 'model']
for b in BATCHES:
    X = pd.read_csv(f'{W}/exif_{b}.tsv', sep='\t', names=cols, dtype=str)
    df = pd.read_csv(f'{R}cr3/{b}/{FN[b]}_frames.csv', low_memory=False)
    m = df.merge(X, on='file', how='outer', indicator=True)
    both = m[m._merge == 'both']
    bad_ts = (both.ts.astype(float) != both.AFTrackingSensitivity.astype(float)).sum()
    bad_ad = (both.ad.astype(float) != both.AFAccelDecelTracking.astype(float)).sum()
    bad_case = (both.case != both.ServoAFCharacteristics).sum()
    bad_f = (
        (both.fnum.astype(float) != both.fnum_x.astype(float) if 'fnum_x' in both else both.fnum.astype(float)).sum()
        if False
        else 0
    )
    fdl = pd.to_numeric(both.fd_lo_y.str.replace(' m', ''), errors='coerce')
    bad_fd = (np.abs(fdl - both.fd_lo_x) > 0.005).sum()
    print(
        f"{b}: raws {len(X)}, csv rows {len(df)}, only-in-raw {int((m._merge == 'right_only').sum())}, only-in-csv {int((m._merge == 'left_only').sum())}; "
        f"mismatches TS {bad_ts}, A/D {bad_ad}, case {bad_case}, FocusDistanceLower {bad_fd}; TS {X.ts.value_counts().to_dict()} A/D {X.ad.value_counts().to_dict()} "
        f"case {X.case.value_counts().to_dict()} size {(X.w + 'x' + X.h).value_counts().to_dict()} quality {X.quality.value_counts().to_dict()}"
    )
