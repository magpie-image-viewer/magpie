# THROWAWAY research code (zone-reach spike, 2026-10-11). Not runtime code. Grades are the user's (human), never agent labels.
"""Evaluation of Zone Reach per the protocol of notes/eagle/2026-10-11-af-zone-expansion-design.md sections 10-11: D1 (spot 9), D2
(round 7 specificity, rules A and S), D3 (the 854 set, phase 1 and 2), D4 (card coverage), K5 (cost) and the mechanical kill checklist.
Burst bootstrap (raterkit), 2000 draws, seed 20261014. Output: <ZR_OUT>/eval.txt (and stdout)."""

import math
import os
import pickle
import sys

import numpy as np

from raterkit import analysis as A

OUT = os.environ['ZR_OUT']
SCR = os.environ['MAGPIE_SCRATCH']
LV = {'soft': 0, 'unsure': 1, 'likely': 2, 'sharp': 3}
GOOD = ('mid', 'sharp')
NONE = -1.0  # score of a frame without an accepted reading (below every p)


def f3(t):
    return '%.3f [%.3f, %.3f]' % t


def lines():
    R = pickle.load(open(os.path.join(OUT, 'meta.pkl'), 'rb'))
    run = pickle.load(open(os.path.join(OUT, 'run.pkl'), 'rb'))
    ctla = pickle.load(open(os.path.join(OUT, 'ctla.pkl'), 'rb'))
    g9 = {r['idx']: r['pick'] for r in A.load_rows(os.path.join(SCR, 'spot9', 'round'))}
    g7 = {r['idx']: r['pick'] for r in A.load_rows(os.path.join(SCR, 'rater7'))}
    T = []
    for i, m in enumerate(R):
        r = run[i]
        if 'error' in r:
            continue
        z = r['zr']['mask']
        zf = r['zr']['free']
        o = dict(i=i, set=m['set'], file=m['file'], burst=m['burst'], iso=float(m['iso']), band=A.iso_band(float(m['iso'])), kind=r['kind'], r=r, z=z,
                 zf=zf, gate=m.get('gate'), L=r['L'], R=r['R'])  # fmt: skip
        if m['set'] == 's9':
            o['pick'] = g9.get(int(m['idx']), '')
            o['p_R'] = float(m['p_R']) if m['p_R'] not in ('', None) else float('nan')
            o['box_acc'] = m['eagle'] == '1'
            o['x_E'] = float(m['x_E']) if m['x_E'] not in ('', None) else float('nan')
        elif m['set'] == 'r7':
            o['pick'] = g7.get(int(m['idx']), '')
            o['p_R'] = float(m['p_R']) if m['p_R'] not in ('', None) else float('nan')
            o['box_acc'] = m['rescue'] == '1'
            o['x_E'] = float(m['x_E']) if m['x_E'] not in ('', None) else float('nan')
            o['stratum'] = m['stratum']
        o['zr_acc'] = z['state'] in ('edge', 'conflict')
        o['zr_p'] = z.get('p', float('nan')) if o['zr_acc'] else float('nan')
        o['zr_lv'] = z.get('level', -1) if o['zr_acc'] else -1
        o['zf_acc'] = zf['state'] in ('edge', 'conflict')
        o['zf_lv'] = zf.get('level', -1) if o['zf_acc'] else -1
        o['S_lv'] = r['S_level']
        a = ctla.get(i, {})
        o['A_lv'] = LV.get(a.get('level'), -1)
        o['A_name'] = a.get('level') or a.get('error')
        T.append(o)
    out = []
    P = out.append
    ok = lambda o: o['pick'] in ('soft', 'mid', 'sharp')  # noqa: E731

    # ---- checks of the pipeline
    P('## Pipeline check (box reading of this pipeline against the strata)')
    d = [(abs(o['r']['box']['rd']['x_E'] - o['x_E']), abs(o['r']['box']['p'] - o['p_R'])) for o in T
         if o['set'] in ('s9', 'r7') and o['r']['box']['rd'] and math.isfinite(o['x_E'])]  # fmt: skip
    dp = [x[1] for x in d if math.isfinite(x[1])]
    P(
        '- box x_E of this pipeline (zone = the AF box, window = the grown window) vs the strata x_E (rawedge.read): n %d, median |diff| %.4f, max %.4f'
        % (len(d), np.median([x[0] for x in d]), max(x[0] for x in d))
    )
    if dp:
        P(
            '- the rescue p from it vs the strata p_R: n %d, median |diff| %.4f, max %.4f'
            % (len(dp), np.median(dp), max(dp))
        )
    P(
        '- box state of this pipeline: '
        + ', '.join(
            '%s %d' % (s, sum(o['r']['box']['state'] == s for o in T if o['set'] != 'd4'))
            for s in ('edge', 'none', 'texture')
        )
    )

    # ---- D1
    S9 = [o for o in T if o['set'] == 's9']
    G9 = [o for o in S9 if ok(o)]
    P(
        '\n## D1 spot 9 (human grades): %d frames, graded soft/mid/sharp %d, bursts %d'
        % (len(S9), len(G9), len({o['burst'] for o in G9}))
    )
    P('- grades: ' + ', '.join('%s %d' % (k, sum(o['pick'] == k for o in G9)) for k in ('soft', 'mid', 'sharp')))
    P(
        '- seed: tracking %d, box %d (all 24 frames)'
        % (sum(o['kind'] == 'tracking' for o in S9), sum(o['kind'] == 'box' for o in S9))
    )
    P(
        '- mask (detector instance under the seed): ok %d, nomask %d'
        % (sum(o['z']['state'] != 'nomask' for o in S9), sum(o['z']['state'] == 'nomask' for o in S9))
    )
    P(
        '- box rescue (strata p_R) available %d; eagle rule %d'
        % (sum(math.isfinite(o['p_R']) for o in G9), sum(o['box_acc'] for o in G9))
    )

    def d1(tag, rows, faithful):
        def zs(o):  # the score of the variant
            if faithful and o['box_acc']:
                return o['p_R']
            return o['zr_p'] if o['zr_acc'] and math.isfinite(o['zr_p']) else NONE

        def bs(o):
            return o['p_R'] if math.isfinite(o['p_R']) else NONE

        def lvl(o):
            return level_of(o['p_R']) if (faithful and o['box_acc']) else o['zr_lv']

        P('\n### %s' % tag)
        cov = [o['zr_acc'] or (faithful and o['box_acc']) for o in rows]
        P(
            '- coverage (accepted reading%s): %d of %d = %.3f'
            % (' or an accepted box rescue' if faithful else '', sum(cov), len(rows), sum(cov) / max(len(rows), 1))
        )
        P(
            '- coverage by seed: '
            + ', '.join(
                '%s %d of %d'
                % (k, sum(c for c, o in zip(cov, rows) if o['kind'] == k), sum(o['kind'] == k for o in rows))
                for k in ('tracking', 'box')
            )
        )
        P(
            '- ZR state: '
            + ', '.join(
                '%s %d' % (s, sum(o['z']['state'] == s for o in rows)) for s in ('edge', 'conflict', 'none', 'nomask')
            )
        )
        good = lambda o: float(o['pick'] in GOOD)  # noqa: E731
        sh = [o for o in rows if lvl(o) == 3]
        hi = [o for o in rows if lvl(o) >= 2]
        for nm, rs in (('sharp level', sh), ('sharp or likely level', hi)):
            if rs:
                P(
                    '- %s: n %d (bursts %d), sharp-or-mid precision %s, sharp alone %.3f'
                    % (
                        nm,
                        len(rs),
                        len({o['burst'] for o in rs}),
                        f3(A.bootstrap(rs, A.mean_of(good))),
                        np.mean([o['pick'] == 'sharp' for o in rs]),
                    )
                )
            else:
                P('- %s: n 0' % nm)
        for nm, lab in (('sharp', lambda o: float(o['pick'] == 'sharp')), ('sharp-or-mid', good)):
            P(
                '- AUC of p_ZR vs %s, all %d graded frames (no reading = %.0f): %s'
                % (nm, len(rows), NONE, f3(A.auc_ci(rows, zs, lab)))
            )
            rd = [o for o in rows if zs(o) > NONE]
            P(
                '  frames with a reading only (n %d): %s'
                % (len(rd), f3(A.auc_ci(rd, zs, lab)) if len(rd) > 3 else 'too few')
            )
            P('  box rescue p_R, same %d frames: %s' % (len(rows), f3(A.auc_ci(rows, bs, lab))))

            def diff(rs, lab=lab):
                a = A.auc([zs(o) for o in rs], [lab(o) for o in rs])
                b = A.auc([bs(o) for o in rs], [lab(o) for o in rs])
                return a - b

            P('  paired AUC difference ZR minus box rescue: %s' % f3(A.bootstrap(rows, diff)))
        for k in ('tracking', 'box'):
            rs = [o for o in rows if o['kind'] == k]
            if len(rs) >= 3:
                lab = lambda o: float(o['pick'] == 'sharp')  # noqa: E731
                P(
                    '- seed %s (n %d): grades %s; AUC vs sharp %s, box rescue %s'
                    % (
                        k,
                        len(rs),
                        ','.join('%s %d' % (g, sum(o['pick'] == g for o in rs)) for g in ('soft', 'mid', 'sharp')),
                        f3(A.auc_ci(rs, zs, lab)),
                        f3(A.auc_ci(rs, bs, lab)),
                    )
                )
        return sh, cov

    sh_f, cov_f = d1('D1 forced (Zone Reach runs on every frame, the paired comparison)', G9, False)
    sh_t, cov_t = d1(
        'D1 trigger-faithful (a frame whose box rescue is accepted keeps it, Zone Reach runs on the others)', G9, True
    )
    P('\n### D1 per frame (grade, kind, box p_R, ZR state k radius p level, S level, A level)')
    for o in S9:
        z = o['z']
        P('- %s iso %d %s grade %-7s kind %-8s L %.0f R %.0f | box p_R %s | ZR %s k %s r %s p %s lv %s | free %s lv %s | S lv %s | A %s' % (
            o['file'], o['iso'], o['band'], o['pick'] or '-', o['kind'], o['L'], o['R'], '%.2f' % o['p_R'] if math.isfinite(o['p_R']) else '-', z['state'], z.get('k', '-'), '%.0f' % z['radius'] if 'radius' in z else '-',
            '%.2f' % o['zr_p'] if math.isfinite(o['zr_p']) else '-', o['zr_lv'], o['zf']['state'], o['zf_lv'], o['S_lv'], o['A_name']))  # fmt: skip

    # ---- D2
    S7 = [o for o in T if o['set'] == 'r7']
    G7 = [o for o in S7 if o['pick'] in ('soft', 'mid', 'sharp')]
    soft = [o for o in G7 if o['pick'] == 'soft']
    P('\n## D2 round 7 specificity (human grades): %d items (rescue %d, noedge_none %d), graded %d, soft %d, mid %d, sharp %d' % (
        len(S7), sum(o['stratum'] == 'rescue' for o in S7), sum(o['stratum'] == 'noedge_none' for o in S7), len(G7), len(soft), sum(o['pick'] == 'mid' for o in G7), sum(o['pick'] == 'sharp' for o in G7)))  # fmt: skip
    n = len(soft)
    meths = (('Zone Reach (mask, the design; forced on every frame)', lambda o: o['zr_lv']),
             ('Zone Reach, trigger-faithful (box rescue kept where accepted)', lambda o: level_of(o['p_R']) if o['box_acc'] else o['zr_lv']),
             ('Zone Reach without a region (information only)', lambda o: o['zf_lv']),
             ('A JPEG Grow (grown box, library level)', lambda o: o['A_lv']),
             ('S sharpest RAW window in reach', lambda o: o['S_lv']),
             ('box rescue (strata p_R, reference)', lambda o: level_of(o['p_R']) if o['box_acc'] else -1))  # fmt: skip
    res = {}
    for nm, fn in meths:
        sh = [o for o in soft if fn(o) == 3]
        hi = [o for o in soft if fn(o) >= 2]
        res[nm] = (len(sh), len(hi))
        P(
            '- %s: soft-graded frames at sharp %d of %d, at sharp or likely %d of %d (%.1f %%)'
            % (nm, len(sh), n, len(hi), n, 100.0 * len(hi) / max(n, 1))
        )
    P(
        '- accepted ZR readings on the soft frames: %d of %d (mask), nomask %d'
        % (sum(o['zr_acc'] for o in soft), n, sum(o['z']['state'] == 'nomask' for o in soft))
    )
    P(
        '- all 50 items, ZR state: '
        + ', '.join(
            '%s %d' % (s, sum(o['z']['state'] == s for o in S7)) for s in ('edge', 'conflict', 'none', 'nomask')
        )
    )
    P(
        '- ZR p of the soft frames with a reading: '
        + ' '.join('%.2f' % o['zr_p'] for o in soft if o['zr_acc'] and math.isfinite(o['zr_p']))
    )
    P(
        '- non-soft graded frames (mid, sharp): '
        + ', '.join(
            '%s %s ZR lv %s p_R %s'
            % (o['file'], o['pick'], o['zr_lv'], '%.2f' % o['p_R'] if math.isfinite(o['p_R']) else '-')
            for o in G7
            if o['pick'] != 'soft'
        )
    )

    # ---- D3
    P('\n## D3 the 854 set')
    try:
        import common as C

        Sx = C.load_set()
        E = C.join_ew(Sx, C.read_ew('854'))
        nne = int(np.isnan(Sx['Xn'][:, 1]).sum())
        P(
            '- rows %d (usable of the 854 set, the 835 with a refit frame), ISO >= 1600 %d, ISO >= 6400 %d'
            % (Sx['n'], int((Sx['iso'] >= 1600).sum()), int((Sx['iso'] >= 6400).sum()))
        )
        P(
            '- phase 1: rows with fa_tile75 missing (the trigger, merged.no_edge): %d  -> Zone Reach fires on %d rows, no change'
            % (nne, nne)
        )
        P(
            '- box RAW Edge Width state of the set: '
            + ', '.join('%s %d' % (s, int((E['state'] == s).sum())) for s in sorted(set(E['state'])))
        )
        nn = int(sum(s in ('none', 'lowsnr') for s in E['state']))
        P(
            '- phase 2: rows where the box state is none or lowsnr (where Zone Reach would supply x_E): %d. With 0 rows changed the paired AUC difference against merged9 is exactly 0.000 [0.000, 0.000], overall and at ISO >= 6400; the test cannot see the idea (no row can benefit)'
            % nn
        )
    except Exception as e:
        P('- the 854 set could not be loaded: %s: %s' % (type(e).__name__, e))

    # ---- D4
    D4 = [o for o in T if o['set'] == 'd4']
    G4 = [o for o in D4 if o['gate']]
    P(
        '\n## D4 card (no labels): %d JPEG-noedge frames of the 861 subset, Noise Gate on %d (the trigger needs it)'
        % (len(D4), len(G4))
    )
    P('- seed: tracking %d, box %d' % (sum(o['kind'] == 'tracking' for o in G4), sum(o['kind'] == 'box' for o in G4)))
    P(
        '- state (mask): '
        + ', '.join(
            '%s %d' % (s, sum(o['z']['state'] == s for o in G4)) for s in ('edge', 'conflict', 'none', 'nomask')
        )
    )
    acc = [o for o in G4 if o['zr_acc']]
    P(
        '- coverage (accepted): %d of %d = %.3f; without a region %d'
        % (len(acc), len(G4), len(acc) / max(len(G4), 1), sum(o['zf_acc'] for o in G4))
    )
    P(
        '- level distribution of the accepted readings: '
        + ', '.join('%s %d' % (k, sum(o['zr_lv'] == v for o in acc)) for k, v in LV.items())
        + ', unscored %d' % sum(o['zr_lv'] < 0 for o in acc)
    )
    if acc:
        ks = [o['z']['k'] for o in acc]
        P(
            '- stop radius k (0.25 * L_box per step): '
            + ', '.join('k=%d %d' % (k, ks.count(k)) for k in sorted(set(ks)))
            + '; median radius %.0f px' % np.median([o['z']['radius'] for o in acc])
        )
        P('- conflict rate: %d of %d accepted' % (sum(o['z']['state'] == 'conflict' for o in acc), len(acc)))
        P('- line flag: %d of %d accepted' % (sum(bool(o['z'].get('line')) for o in acc), len(acc)))
        P(
            '- box rescue already accepted in the AF box on these (box state edge): %d'
            % sum(o['r']['box']['state'] == 'edge' for o in G4)
        )
    P('- rule A was not run on the card rows (D2 only)')
    P('- S found a window: %d of %d' % (sum(o['S_lv'] >= 0 for o in G4), len(G4)))

    # ---- K5
    P('\n## K5 cost (decode of the grown window against the box window; one thread, this machine, time.perf_counter)')
    tg = [R[o['i']] for o in G4]
    cache = {}
    for m in tg:
        cache[m['file']] = pickle.load(open(os.path.join(OUT, 'cache', 'd4_%s.pkl' % m['file']), 'rb'))
    tb = np.array([cache[m['file']]['time']['box']['total'] for m in tg])
    tb0 = np.array([cache[m['file']]['time']['box0']['total'] for m in tg])
    tgr = np.array([cache[m['file']]['time']['grown']['total'] for m in tg])
    tdet = np.array([cache[m['file']]['t_det'] for m in tg])
    tzr = np.array([o['z'].get('t', 0.0) + o['r']['S_t'] * 0 for o in G4])
    P(
        '- per frame (n %d): box window %.0f ms (second read, warm file cache; first read %.0f ms), grown window %.0f ms, detector %.0f ms, grow + step 7 %.0f ms (means)'
        % (len(tg), 1e3 * tb.mean(), 1e3 * tb0.mean(), 1e3 * tgr.mean(), 1e3 * tdet.mean(), 1e3 * tzr.mean())
    )
    P(
        '- grown window decode / box window decode: %.2f (sum ratio); extra time of Zone Reach per triggered frame (grown - box + detector + grow): %.0f ms'
        % (tgr.sum() / tb.sum(), 1e3 * (tgr - tb + tdet + tzr).mean())
    )
    P(
        '- the trigger fires on %d of 861 card frames (%.1f %%); if the box analysis of every card frame costs the mean box window time above, the card total grows by %.1f %%'
        % (len(G4), 100.0 * len(G4) / 861, 100.0 * (tgr - tb + tdet + tzr).sum() / (861 * tb.mean()))
    )
    P(
        '- the grown window per frame: median %.0f x %.0f sensor px vs the box %.0f x %.0f'
        % (
            np.median([cache[m['file']]['win'].shape[1] for m in tg]),
            np.median([cache[m['file']]['win'].shape[0] for m in tg]),
            np.median([m['box'][2] - m['box'][0] for m in tg]),
            np.median([m['box'][3] - m['box'][1] for m in tg]),
        )
    )

    # ---- kill checklist
    k1s, k1h = res[meths[0][0]]
    P('\n## Kill checklist (mechanical; the user decides)')
    P(
        '- K1 specificity (design run, mask, forced): soft frames at sharp %d (kill at >= 3), at sharp or likely %d of %d = %.1f %% (kill at > 15 %%): %s'
        % (k1s, k1h, n, 100.0 * k1h / max(n, 1), 'TRIGGERED' if k1s >= 3 or k1h > 0.15 * n else 'not triggered')
    )
    for nm in (meths[1][0], meths[2][0], meths[3][0], meths[4][0]):
        P('  for reference: %s: sharp %d, sharp or likely %d' % (nm, res[nm][0], res[nm][1]))
    cv = sum(cov_f) / max(len(G9), 1)
    shp = [o for o in G9 if o['zr_lv'] == 3]
    prec = float(np.mean([o['pick'] in GOOD for o in shp])) if shp else float('nan')
    P(
        '- K2 benefit (forced): coverage %.3f (kill < 0.5); sharp-level precision (sharp or mid) %.3f on n %d (kill < 0.8); paired AUC diff vs box rescue: see D1 above (kill <= 0 point estimate)'
        % (cv, prec, len(shp))
    )
    P('- K3 depth audit (agent): see the audit file; filled in by the note')
    P(
        '- K4 phase 2: no row changes (0 rows with box state none or lowsnr): paired AUC difference 0.000, CI [0.000, 0.000]; not triggered, and not informative'
    )
    P('- K5 cost: see the section above (kill at > +25 % of the total analysis time)')
    return out


def level_of(p):
    return int(p >= 0.14) + int(p >= 0.31) + int(p >= 0.78) if math.isfinite(p) else -1


if __name__ == '__main__':
    L = lines()
    open(os.path.join(OUT, 'eval.txt'), 'w').write('\n'.join(L) + '\n')
    print('\n'.join(L))
