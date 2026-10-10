# THROWAWAY spike code (Smear Ellipse evaluation, 2026-10-11). Frame-to-frame pan of the stack0929 AF windows (static check).
import json, os, sys
import numpy as np
import smearlib as sl

se = sl.se
rows = json.load(open(sl.SCR + '/fstack.json'))['frames']
rows = [r for r in rows if r['file'].endswith('.CR3')]
rows.sort(key=lambda r: r['file'])
sel = rows[::6]


def smooth(P):
    return se.fourier_filter(P - P.mean(), 3.0, None)


prev = None
sh = []
for r in sel:
    G1, G2, a, b, s, ms = sl.read_frame(os.environ['RAWS_STACK'] + '/' + r['file'], r)
    P = smooth(G1)[20:-20, 20:-20]
    if prev is not None and prev[1] == (r['iso'], r['exp_s']):
        n = min(prev[0].shape[0], P.shape[0])
        A, B = np.fft.fft2(prev[0][:n, :n]), np.fft.fft2(P[:n, :n])
        C = np.real(np.fft.ifft2(A * np.conj(B)))
        i, j = np.unravel_index(np.argmax(C), C.shape)
        i = i - C.shape[0] if i > C.shape[0] // 2 else i
        j = j - C.shape[1] if j > C.shape[1] // 2 else j
        sh.append(
            (
                r['file'],
                r['iso'],
                round(1 / r['exp_s']),
                int(i),
                int(j),
                round(float(C.max() / np.sqrt((A * np.conj(A)).real.sum() * (B * np.conj(B)).real.sum()) * C.size), 2),
            )
        )
    prev = (P, (r['iso'], r['exp_s']))
print('frames', len(sel), 'pairs', len(sh))
print(
    '|shift| half px: median %.1f, max %.1f; shifts of 0: %d of %d'
    % (
        np.median([abs(x[3]) + abs(x[4]) for x in sh]),
        max(abs(x[3]) + abs(x[4]) for x in sh),
        sum(1 for x in sh if x[3] == 0 and x[4] == 0),
        len(sh),
    )
)
print('correlation peak median', np.median([x[5] for x in sh]))
print(sh[:8])
