"""Detail: per rater agent, (a) any tool call that reads another rater's CSV or anything outside park_blind2 other
than its own tmp; (b) calls computing numeric sharpness (np/ImageFilter/FIND_EDGES/var/std/gradient); prints the
call head (IDs masked)."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import glob, json, re, os

P = f'{PATHS.TRANSCRIPTS}/'
exec(open('v_provenance.py').read().split('rows = []')[0])
for mf in sorted(glob.glob(P + '*/subagents/*.meta.json')):
    desc = json.load(open(mf)).get('description', '')
    if 'Perched blind rater' not in desc:
        continue
    fn = mf.replace('.meta.json', '.jsonl')
    q = re.search(r'Q(\d)', desc).group(1)
    other = [f'Q{k}' for k in '1234' if k != q]
    print('=====', desc, fn.split('/')[-3][:8])
    num = 0
    for ts, name, inp in calls(fn):
        s = json.dumps(inp)
        cmd = inp.get('command', '') if name == 'Bash' else s
        flag = []
        if any(re.search(rf'(perched|passB)_ratings_{o}\b', cmd) for o in other):
            flag.append('OTHER-RATER-FILE')
        if re.search(r'_Q[1-4]tmp', cmd) and not re.search(rf'_Q{q}tmp', cmd):
            flag.append('OTHER-TMP')
        if re.search(
            r'park_blind/|blind_key|key_|stage2|exiftool|field/park1|personal-repos|r52-raws/shoots/park1/|\.\./', cmd
        ):
            flag.append('OUTSIDE')
        if re.search(
            r'ImageFilter|FIND_EDGES|np\.(diff|gradient|var|std)|\.var\(|\.std\(|laplac|sobel|gradient|sharp(ness)?\s*=|tenengrad',
            cmd,
            re.I,
        ):
            flag.append('NUMERIC')
            num += 1
        if flag and ('NUMERIC' not in flag or num <= 4):
            print(ts, name, flag, re.sub(r'(?<![A-Za-z])[A-Z]{5}(?![A-Za-z])', 'XXXXX', cmd[:600]).replace('\n', ' | '))
    print('numeric-sharpness calls:', num)
