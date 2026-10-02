"""Rescued subject-box frames: was the AF box actually off the bird? Compare the AF box with the rescue crop
(which was shifted toward the rater-given head zone) and the pass-A crop. Prints per rescue (B, box kind, reason,
box size, overlap of AF box with rescue crop, whether rescue-crop centre lies inside the AF box, pass-B rating)."""

from vcommon import *

res = [r for r in B if r['kind'] == 'rescue']
out = []
for r in sorted(res, key=lambda r: (r['B'], r['frame'])):
    kp = KP[(r['id'], r['image'])]
    ka = KI[(r['id'], kp['src_image'])]
    rx0, ry0, rx1, ry1 = map(int, (kp['x0'], kp['y0'], kp['x1'], kp['y1']))
    ax0, ay0, ax1, ay1 = map(int, (ka['x0'], ka['y0'], ka['x1'], ka['y1']))
    s = f"B{r['B']:>3} {ka['box_state']:<4} {kp['reason']:<11} zone {kp['zone']:<3} rule {ka['crop_rule']:<11}"
    if ka['box_state'] in ('head', 'body'):
        bx0, by0, bx1, by1 = map(int, ka['af_boxes'].split(','))
        side = max(bx1 - bx0, by1 - by0)
        # intersection of AF box with rescue crop, as share of the box
        iw = max(0, min(bx1, rx1) - max(bx0, rx0))
        ih = max(0, min(by1, ry1) - max(by0, ry0))
        ov = iw * ih / ((bx1 - bx0) * (by1 - by0))
        cx, cy = (rx0 + rx1) / 2, (ry0 + ry1) / 2
        inside = bx0 <= cx <= bx1 and by0 <= cy <= by1
        # distance of AF-box centre to rescue-crop centre in box sides
        d = np.hypot((bx0 + bx1) / 2 - cx, (by0 + by1) / 2 - cy)
        s += f" box {bx1 - bx0}x{by1 - by0} sq={square_exact(ka['af_boxes'])} ov_box_in_rescue {ov:.2f} rc_centre_in_box {inside} dist {d:.0f}px={d / side:.1f} sides"
        r['ov'] = ov
        r['inside'] = inside
        r['dist'] = d
        r['side'] = side
    s += f" -> passB {r['rater']} {r['rating']} {r['reason']}"
    print(s)
