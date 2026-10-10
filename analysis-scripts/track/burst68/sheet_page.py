"""THROWAWAY: contact sheets of the page's track (POST /api/track output saved in the scratch out folder)."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import common as c

t = c.load_page_track()
bx = {n: f['box'] for n, f in t.items()}
lab = {n: f['how'] + (f' {f["conf"]:.2f}' if f.get('conf') else '') for n, f in t.items()}
c.sheet(bx, c.OUT + '/sheet_page.jpg', labels=lab)
c.crop_sheet(bx, c.OUT + '/crops_page.jpg', labels=lab)
