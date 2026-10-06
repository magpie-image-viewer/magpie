# THROWAWAY spike code (not runtime): contact sheets of the AF box (embedded JPEG crop, 200 px tiles) for the
# raw_sharp_jpeg_soft frames the user rated NOT sharp (user ratings, selected disagreement base). Label: rating,
# direction, fa_sn, lum_r2post, r2post_v2. Usage: auc_sheets.py
# Reads $MAGPIE_SCRATCH/rawnoise/{base/selected.csv, auc/ratings_frozen_2026-10-06.csv, auc/v2feat.csv, rate/frames};
# writes $MAGPIE_SCRATCH/rawnoise/auc/sheets/*.jpg and index.csv.
import csv
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from PIL import Image, ImageDraw

from field import cr3

RN = os.path.join(os.environ.get('MAGPIE_SCRATCH', '.'), 'rawnoise')
AUCD = RN + '/auc'
T = 200  # tile px
LAB = 52  # label strip px
COLS, ROWS = 6, 4
ORDER = ['slight', 'soft', 'verysoft', 'motion', 'nosubject', 'wrongpart']


def main():
    sel = list(csv.DictReader(open(RN + '/base/selected.csv')))
    last = {}
    for r in csv.DictReader(open(AUCD + '/ratings_frozen_2026-10-06.csv')):
        last[r['file']] = r['rating']
    v2 = {r['key']: r for r in csv.DictReader(open(AUCD + '/v2feat.csv'))}
    items = []
    for r in sel:
        k = r['folder'] + '_' + r['file']
        if r['direction'] != 'raw_sharp_jpeg_soft' or last.get(k) not in ORDER:
            continue
        items.append((ORDER.index(last[k]), -float(r['lum_r2post']), k, r, last[k], v2[k]))
    items.sort(key=lambda t: t[:3])
    os.makedirs(AUCD + '/sheets', exist_ok=True)
    per = COLS * ROWS
    idx = []
    for s in range(0, len(items), per):
        part = items[s : s + per]
        sheet = Image.new('RGB', (COLS * T, ROWS * (T + LAB)), (20, 20, 20))
        d = ImageDraw.Draw(sheet)
        for j, (_, _, k, r, rt, f) in enumerate(part):
            x0, y0, x1, y1 = (int(v) for v in r['af_boxes'].split(';')[0].split(','))
            _, jpg = cr3.read_cr3(os.path.join(RN, 'rate', 'frames', k))
            im = Image.open(io.BytesIO(jpg)).convert('RGB')
            m = max(x1 - x0, y1 - y0) // 8
            c = im.crop((max(0, x0 - m), max(0, y0 - m), min(im.width, x1 + m), min(im.height, y1 + m)))
            sc = T / max(c.size)
            c = c.resize((max(1, int(c.width * sc)), max(1, int(c.height * sc))), Image.LANCZOS)
            cx, cy = (j % COLS) * T, (j // COLS) * (T + LAB)
            sheet.paste(c, (cx + (T - c.width) // 2, cy + (T - c.height) // 2))
            d.text((cx + 3, cy + T + 2), f'{rt}  {k[:24]}', fill=(255, 255, 120))
            d.text(
                (cx + 3, cy + T + 14),
                f"fa_sn {float(r['fa_sn']):.2f}  iso {int(float(r['iso']))}  w {int(float(r['box_w']))}",
                fill=(230, 230, 230),
            )
            d.text(
                (cx + 3, cy + T + 26),
                f"lum_r2post {float(r['lum_r2post']):.2f}  r2post_v2 {float(f['r2post_v2']):.2f}",
                fill=(230, 230, 230),
            )
            d.text((cx + 3, cy + T + 38), 'dir raw_sharp_jpeg_soft', fill=(150, 200, 255))
            idx.append(
                [f'sheet{s // per + 1}.jpg', j, k, rt, r['fa_sn'], r['lum_r2post'], f['r2post_v2'], r['direction']]
            )
        sheet.save(AUCD + f'/sheets/sheet{s // per + 1}.jpg', quality=88)
    with open(AUCD + '/sheets/index.csv', 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(['sheet', 'tile', 'frame', 'rating', 'fa_sn', 'lum_r2post', 'r2post_v2', 'direction'])
        w.writerows(idx)
    print(len(items), 'frames,', (len(items) + per - 1) // per, 'sheets')


if __name__ == '__main__':
    main()
