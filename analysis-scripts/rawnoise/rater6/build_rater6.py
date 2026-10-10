# THROWAWAY research code (RAW noise spike, round-6 phone rater for Edge Gated Cross, 2026-10-10). Not runtime code:
# nothing under field/, the viewer or sharplib imports it. Raw folders, drives and cards are read only (symlinks live in
# the scratch folder). The page is NOT blind: it shows the readings. The ratings copy is read only, to exclude frames.
"""Builder of the round-6 phone rater: frames where Edge Gated Cross (RAW Detail with the edge mask) matters
(README.md in this folder).

Stages (run in this order; all output goes to --out, default $MAGPIE_SCRATCH/rater6):

  select  every R5 Mark II survey frame of the home folders that is NOT excluded (rounds 1-5 items, candidates and strata,
          the 854 set, the ratings copy) is eligible; the whole bursts that hold an eligible frame are symlinked into
          work/links/<burst>/ (the neighbours stay in the burst so the focus distance track is complete).
          -> work/sel.csv, work/links
  af      af_field.py (detector off, cpp box backend) on work/links, three times, each with its own sharplib build:
            ungated  default rating pass (the sharplib build with kGammaFloor 0.02)        -> work/af_ungated
            gated    MAGPIE_RAW_GATED_CROSS=1, same build (floor 0.02, the sharplib main)   -> work/af_gated
            gated0   MAGPIE_RAW_GATED_CROSS=1, scratch-only build with kGammaFloor 0.0     -> work/af_gated0
          The floor-0 build is never committed: the source of sharplib main is copied to scratch and the one constant edited.
  rank    joins the three runs, the focus distance track and the texture counts -> work/pool.csv (items6.py)
  items   strata, shuffle, crops and card images -> items.json, img/, strata.csv (items6.py)
  xcrops  wide 100 % context crops img/<n>_x.jpg and the 'x' entry of items.json, from strata.csv (items6.py; also run by items)

Usage: build_rater6.py <stage> [--out DIR] [--jobs N] [--mode ungated|gated|gated0]
Env: MAGPIE_SCRATCH (holds rawnoise/ of rounds 1-5 and rater6/), MAGPIE_RAWS, MAGPIE_SHARPLIB_FLOOR002, MAGPIE_SHARPLIB_FLOOR0,
MAGPIE_CANON_CRXFAST (build folders).
"""

import argparse
import csv
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
RN = os.path.join(HERE, '..')
REPO = os.path.abspath(os.path.join(HERE, '..', '..', '..'))
for p in (os.path.join(RN, 'rater5'), RN):
    sys.path.insert(0, p)
import build_rater5 as B  # noqa: E402  (selection helpers of round 5: survey rows, identities, exclusions)

SCRATCH = os.environ.get('MAGPIE_SCRATCH', '.')
OUT6 = os.path.join(SCRATCH, 'rater6')
B.OLDDIRS.append(os.path.join(SCRATCH, 'rawnoise', 'rater5'))  # round 5: items, strata, candidates and its links
MODES = {  # mode -> (gated switch, sharplib build env variable)
    'ungated': ('', 'MAGPIE_SHARPLIB_FLOOR002'),
    'gated': ('1', 'MAGPIE_SHARPLIB_FLOOR002'),
    'gated0': ('1', 'MAGPIE_SHARPLIB_FLOOR0'),
}


def stage_select(a):
    """see the module docstring"""
    survey = B.read_csv(B.SURVEY)
    byp, byfn = B.ident_maps(survey)
    ex, rated = B.excluded_idents(survey, byp, byfn)
    rows = B.survey_rows(survey, byp)
    byb = {}
    for r in rows:
        byb.setdefault(r['burst'], []).append(r)
    work = os.path.join(a.out, 'work')
    ldir = os.path.join(work, 'links')
    os.makedirs(ldir, exist_ok=True)
    sel, nb = [], 0
    for bu in sorted(byb):
        fr = sorted(byb[bu], key=lambda r: (r['datetime'], os.path.basename(r['path'])))
        if all(r['ident'] in ex for r in fr):
            continue
        tag = 'b%03d' % nb
        nb += 1
        d = os.path.join(ldir, tag)
        os.makedirs(d, exist_ok=True)
        for i, r in enumerate(fr):
            lp = os.path.join(d, os.path.basename(r['use']))
            if not os.path.islink(lp):
                os.symlink(r['use'], lp)
            sel.append(dict(tag=tag, i=i, link=lp, use=r['use'], path=r['path'], group=r['group'], iso=r['iso'],
                            band=r['band'], datetime=r['datetime'], burst=r['burst'], file=os.path.basename(r['use']),
                            eligible=int(r['ident'] not in ex)))  # fmt: skip
    with open(os.path.join(work, 'sel.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, list(sel[0].keys()))
        w.writeheader()
        w.writerows(sel)
    print('survey R5m2 rows', len(rows), 'excluded idents', len(ex), 'bursts linked', nb, 'frames linked', len(sel),
          'eligible', sum(s['eligible'] for s in sel))  # fmt: skip


def stage_af(a):
    """af_field on work/links, one mode (MODES)"""
    gx, libvar = MODES[a.mode]
    env = dict(os.environ, MAGPIE_DETECTOR='0')
    env['MAGPIE_SHARPLIB'] = os.environ[libvar]
    env.pop('MAGPIE_RAW_GATED_CROSS', None)
    if gx:
        env['MAGPIE_RAW_GATED_CROSS'] = gx
    work = os.path.join(a.out, 'work')
    cmd = [sys.executable, os.path.join(REPO, 'af_field.py'), os.path.join(work, 'links'), '--out',
           os.path.join(work, 'af_' + a.mode), '-j', str(min(a.jobs, 12)), '--no-sheets', '--no-plots', '--box-backend', 'cpp']  # fmt: skip
    t0 = time.time()
    rc = subprocess.call(cmd, env=env)
    print('af_field', a.mode, 'exit', rc, '%.0f s' % (time.time() - t0))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=('select', 'af', 'rank', 'items', 'xcrops'))
    ap.add_argument('--out', default=OUT6)
    ap.add_argument('--jobs', type=int, default=12)
    ap.add_argument('--mode', choices=tuple(MODES), default='ungated')
    a = ap.parse_args()
    if a.stage in ('rank', 'items', 'xcrops'):
        import items6

        return items6.wide_run(a) if a.stage == 'xcrops' else items6.run(a)
    {'select': stage_select, 'af': stage_af}[a.stage](a)


if __name__ == '__main__':
    main()
