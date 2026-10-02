"""Post hoc (validator): E3 with the rescued subject-box frames split by AF-box geometry.
Rule, fixed before computing the split shares: d = distance from the AF-box centre to the rescue-crop centre
(approximate head position) in units of the box's longer side.
  box ON the bird   : body box (not exactly square) with d <= 0.8   (head at or just beyond the body-box edge)
  box OFF the bird  : d > 1.3, or an exactly square (head) box with d >= 1.0
  ambiguous         : the rest (reported both ways)
Also splits `none` into A3 (no subject box in any frame of the burst) and the rest."""

from vcommon import *

exec(open('v_e3.py').read().split('wd = e3(')[0])
A3 = {i for (i, im), k in KI.items() if k['crop_rule'] == 'manual'}
cls = {}
for r in resc:
    if r['box'] == 'none':
        cls[id(r)] = 'none'
        continue
    ka = KI[(r['id'], r['src'])]
    kp = KP[(r['id'], r['image'])]
    bx0, by0, bx1, by1 = map(int, ka['af_boxes'].split(','))
    side = max(bx1 - bx0, by1 - by0)
    cx = (int(kp['x0']) + int(kp['x1'])) / 2
    cy = (int(kp['y0']) + int(kp['y1'])) / 2
    d = np.hypot((bx0 + bx1) / 2 - cx, (by0 + by1) / 2 - cy) / side
    sq = square_exact(ka['af_boxes'])
    cls[id(r)] = 'on' if (not sq and d <= 0.8) else 'off' if (d > 1.3 or (sq and d >= 1.0)) else 'amb'
for c in ('on', 'off', 'amb', 'none'):
    rs = [r for r in resc if cls[id(r)] == c and judged(r)]
    print(
        f'rescued {c}: judged {len(rs)} sharp {sum(r["rating"] == "sharp" for r in rs)} bursts {len({r["id"] for r in rs})} raters {dict(Counter(r["rater"] for r in rs))}'
    )
noneA = [r for r in offA if r['id'] not in A3]
print(
    f'pass-A none, non-A3: judged {sum(judged(r) for r in noneA)} sharp {sum(r["rating"] == "sharp" for r in noneA)} raters {dict(Counter(r["rater"] for r in noneA if judged(r)))}'
)
on_extra = [r for r in resc if cls[id(r)] == 'on']
off_true = noneA + [r for r in resc if cls[id(r)] in ('off', 'none')]
off_amb = off_true + [r for r in resc if cls[id(r)] == 'amb']
e3(E1rows, off_true, label='V1 box truly off (no-box non-A3 + off rescues), on = E1')
e3(E1rows + on_extra, off_true, label='V2 same, box-on-body rescues moved to box on')
e3(E1rows + on_extra, off_amb, label='V3 V2 + ambiguous as off')
e3(E1rows, [r for r in offA if r['id'] in A3], label='A3 only (never any subject box)')
e3(E1rows, on_extra, label='box-on-body rescues vs E1 (crop/pose effect, not box-off)')
e3(E1rows, noneA + [r for r in resc if cls[id(r)] == 'none'], label='no subject box (none), non-A3')
e3(
    [r for r in E1rows if r['rater'] != 'Q3'],
    [r for r in off_true if r['rater'] != 'Q3'],
    label='V1 without any Q3 row',
)
