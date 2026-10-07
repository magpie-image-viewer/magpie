# THROWAWAY research code (RAW noise spike, round-4 phone rater, 2026-10-07). Not runtime code.
"""Round-4 reading registry: the round-3 registry (rater3/registry.py) plus a slot for extra readings.

Import this module before anything that reads `registry.READINGS`. Entries of EXTRA are appended, in place, to the
round-3 `READINGS` list and `BY_ID` (the page order is the list order: RAW v1, RAW v2, JPEG, v3 n1, v3 n4, then EXTRA).

Slot for the sixth reading `es` (Edge Spread), not built yet: add one entry here with id 'es', name 'ES', kind 'raw',
select False (it takes no part in the zone choice), `value` a function returning None in the tile stage (like the v3
entries, it is measured on the item zones afterwards), ok `registry._ok_any`, cell None and an image function that
returns the card (uint8 RGB). Then give `build_rater4.py` a stage that measures it on the reference content tiles and
on the item zones, as rater3's stage v3 does. The page and the server read the readings from items.json "variants".
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'rater3'))
import registry

EXTRA = []  # reading entries appended after RAW v3 n4 (see the module docstring)

for _r in EXTRA:
    if _r['id'] not in registry.BY_ID:
        registry.READINGS.append(_r)
        registry.BY_ID[_r['id']] = _r
