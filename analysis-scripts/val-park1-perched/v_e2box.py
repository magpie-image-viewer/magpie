"""E2 by box kind (exact-square head box vs body box): does 'soft with clutter crisper' happen with a head box too?"""

from vcommon import *

E1rows = [r for r in A if r['box'] in ('head', 'body')]
for lab, f in (
    ('head box (exact square)', lambda r: square_exact(r['af_boxes'])),
    ('body box', lambda r: not square_exact(r['af_boxes'])),
):
    rows = [r for r in E1rows if f(r)]
    cs = image_share(rows, lambda r: r['rating'] == 'soft' and r['clutter_sharp'] == 'yes')
    so = image_share(rows, lambda r: r['rating'] == 'soft')
    m, ci = boot_pooled(cs)
    print(
        f'{lab}: judged images {len(cs)}, soft {np.mean(list(so.values())):.3f}, soft & clutter-sharp {m:.3f} [{ci[0]:.3f},{ci[1]:.3f}], among soft {sum(cs.values()) / sum(so.values()):.2f}'
    )
