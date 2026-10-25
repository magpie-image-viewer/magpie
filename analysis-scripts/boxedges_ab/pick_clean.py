# THROWAWAY spike helper (sparrow-boxedges-ab): print the --pick list of score_stacks.py (indices in sorted key order of ugeo.json)
# of the clean stacks (those not in stackfalloff/excluded_stacks.json). usage: python pick_clean.py ugeo.json
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
geo = json.load(open(sys.argv[1]))
exc = {e['group'] for e in json.load(open(os.path.join(HERE, 'stackfalloff', 'excluded_stacks.json')))['stacks']}
keys = sorted(geo)
print(','.join(str(i) for i, k in enumerate(keys) if k not in exc))
