# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_cull.py - native Copy to folder for web/tests/cull_check.mjs: the STEPS below through af_viewer.Cull
(copy, forget, culls) with the first files of DIR, into fresh folders under SCRATCH/native, with the copy log in a
scratch culls.csv. config.json is not written (update_config is replaced here); DIR is only read.

    python web/tests/ref_cull.py DIR SCRATCH OUT.json

OUT.json: {files, steps, replies, log, culls}. A dest of a step is a folder name: native puts 'D1' under SCRATCH/native
and a new folder 'Sub' next to its near folder; the browser picks D1 and makes Sub inside its near folder."""

import json
import os
import shutil
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import af_viewer as av

av.update_config = lambda **kw: None  # never the viewer's config.json

# op copy {i, dest, new, near, last, rename}; junk {i, dest}: a different file of frame i's name in dest; culls;
# forget {dest}
STEPS = [
    {'op': 'copy', 'i': 0, 'last': True},
    {'op': 'copy', 'i': 0, 'dest': 'D1', 'new': True},
    {'op': 'copy', 'i': 0, 'dest': 'D1'},
    {'op': 'copy', 'i': 1, 'last': True},
    {'op': 'junk', 'i': 2, 'dest': 'D1'},
    {'op': 'copy', 'i': 2, 'dest': 'D1'},
    {'op': 'copy', 'i': 2, 'dest': 'D1', 'rename': True},
    {'op': 'copy', 'i': 2, 'dest': 'D1'},
    {'op': 'copy', 'i': 3, 'dest': 'Sub', 'new': True, 'near': 'D1'},
    {'op': 'copy', 'i': 3, 'dest': 'Nope'},
    {'op': 'copy', 'i': 3, 'dest': 'a/b', 'new': True, 'near': 'D1'},
    {'op': 'culls'},
    {'op': 'forget', 'dest': 'D1'},
    {'op': 'forget', 'dest': 'Sub'},
    {'op': 'forget', 'dest': 'Sub'},
    {'op': 'copy', 'i': 0, 'last': True},
]


def main():
    d, scratch, out = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]
    files = sorted(n for n in os.listdir(d) if n.lower().endswith('.cr3'))[:4]
    root = os.path.join(scratch, 'native')
    shutil.rmtree(root, ignore_errors=True)
    os.makedirs(root)
    cull = av.Cull(os.path.join(root, 'culls.csv'), [d], recent=[])
    at = {'D1': os.path.join(root, 'D1')}  # a folder name -> its native path
    replies = []
    for s in STEPS:
        try:
            if s['op'] == 'junk':
                with open(os.path.join(at[s['dest']], files[s['i']]), 'wb') as f:
                    f.write(b'0123456789')
                replies.append({'status': 200})
            elif s['op'] == 'culls':
                replies.append({'status': 200, 'files': cull.culls(d)})
            elif s['op'] == 'forget':
                r = cull.forget(at.get(s['dest'], s['dest']))
                replies.append({'status': 200, 'folders': [os.path.basename(f['path']) for f in r['folders']]})
            else:
                dest = s.get('dest')
                if s.get('new') and dest in ('D1',):
                    dest = at[dest]
                elif not s.get('new') and dest in at:
                    dest = at[dest]
                near = at.get(s.get('near')) if s.get('near') else None
                r = cull.copy(
                    os.path.join(d, files[s['i']]),
                    dest,
                    s.get('new', False),
                    near,
                    s.get('last', False),
                    s.get('rename', False),
                )
                at[r['dest']] = r['dest_path']
                replies.append({'status': 200, **{k: r[k] for k in ('status', 'file', 'dest', 'size')}})
        except av.CullError as e:
            replies.append({'status': e.code, 'error': str(e), 'suggest': getattr(e, 'suggest', None)})
    with open(os.path.join(root, 'culls.csv'), newline='', encoding='utf-8') as f:
        text = f.read()
    with open(out, 'w', encoding='utf-8') as f:
        json.dump({'files': files, 'steps': STEPS, 'replies': replies, 'log': text, 'culls': cull.culls(d)}, f)
    shutil.rmtree(root, ignore_errors=True)
    print(f'{len(STEPS)} steps: ' + ' '.join(str(r['status']) for r in replies))


if __name__ == '__main__':
    main()
