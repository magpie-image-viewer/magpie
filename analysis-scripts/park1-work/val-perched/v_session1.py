"""Order-1 rows written by the first session (transcript heredoc) == order-1 rows in the frozen pass-A files; every
frozen row was written by exactly one append in the transcripts (no later edits)."""

import json, re, glob
from vcommon import *

exec(open('v_provenance.py').read().split('rows = []')[0])
written = defaultdict(list)
for mf in sorted(glob.glob(P + '*/subagents/*.meta.json')):
    desc = json.load(open(mf)).get('description', '')
    if 'Perched blind rater' not in desc:
        continue
    fn = mf.replace('.meta.json', '.jsonl')
    q = re.search(r'Q(\d)', desc).group(1)
    sess = fn.split('/')[-3][:8]
    for ts, name, inp in calls(fn):
        c = inp.get('command', '') if name == 'Bash' else ''
        for fnm in (f'perched_ratings_Q{q}.csv', f'passB_ratings_Q{q}.csv'):
            m = re.search(r"cat >> [^\n]*" + re.escape(fnm) + r" <<'?(\w+)'?\n(.*?)\n\1", c, re.S)
            if m:
                for line in m.group(2).splitlines():
                    if line.strip():
                        written[(fnm, line.strip())].append((sess, ts))
            if name in ('Write', 'Edit') and fnm in inp.get('file_path', ''):
                print('WRITE/EDIT on', fnm, sess, ts)
ok = bad = 0
multi = 0
sess_of = Counter()
for q in RATERS:
    for fnm, base in ((f'perched_ratings_{q}.csv', FA), (f'passB_ratings_{q}.csv', FB)):
        lines = open(f'{base}/{fnm}').read().splitlines()[1:]
        for l in lines:
            w = written.get((fnm, l.strip()))
            if w:
                ok += 1
                multi += len(w) > 1
                sess_of[(fnm[:6], q, w[0][0], l.split(',')[1] == '1')] += 1
            else:
                bad += 1
print('frozen rows found verbatim in a transcript append:', ok, ' not found:', bad, ' written more than once:', multi)
for k, v in sorted(sess_of.items()):
    print('  ', k, v)
print('rows not found verbatim (file, rater, order, image):')
miss = []
for q in RATERS:
    for fnm, base in ((f'perched_ratings_{q}.csv', FA), (f'passB_ratings_{q}.csv', FB)):
        for l in open(f'{base}/{fnm}').read().splitlines()[1:]:
            if not written.get((fnm, l.strip())):
                miss.append((fnm[:6], l.split(',')[0], l.split(',')[1], l.split(',')[3]))
print(miss)
# search transcripts for the missing lines' text fragments (notes) to find how they were written
for fnm, q, o, im in miss:
    base = FA if fnm == 'perche' else FB
    fn2 = f'perched_ratings_{q}.csv' if fnm == 'perche' else f'passB_ratings_{q}.csv'
    l = [x for x in open(f'{base}/{fn2}').read().splitlines()[1:] if x.split(',')[1] == o and x.split(',')[3] == im][0]
    hits = []
    for mf in glob.glob(P + '6aba280a*/subagents/*.jsonl'):
        t = open(mf).read()
        frag = json.dumps(l)[1:-1][:60]
        if frag in t:
            hits.append(mf.split('/')[-1][:15])
    print(fnm, q, o, im, 'found as JSON-escaped fragment in', hits)
