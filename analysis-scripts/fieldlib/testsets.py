"""Shared testsets: the frames every agent benchmarks on (analysis-scripts/testsets/noise_bands.json).

noise_bands(primary_only=True) -> list of dicts, one per band, in the manifest's order:
  id        band id, for example 'f100-iso400'
  iso       ISO of the band
  testset   test set folder name (f100, f300)
  note      the manifest's note for the band
  paths     absolute paths of the band's CR3 files: the primary frames, plus the extra frames when primary_only is false

near_miss() -> list of dicts, one per burst of the manifest's near-miss set (bursts that the user named as candidates for
AF pulsing and near misses, and bursts waiting for a hand grade, marked needs_user_grade in the manifest), with the keys of noise_bands() plus
  burst     the burst id as the viewer numbers it (field/burst.py group: 1-based over the folder by capture time)
  tags      the tag of each frame in paths order (the af_field.py verdict, sharp or soft), or None where untagged
  es_rel    the burst-relative edge steepness of each frame, same order
  tag_source  the manifest's statement of where the tags come from (a model verdict, not a rating)
The near-miss paths are relative to MAGPIE_RAWS (shoots/<shoot>/<file>), which must be set.

The noise-band manifest holds paths relative to the testsets root: the folder MAGPIE_TESTSETS names, else $MAGPIE_DATA/testsets,
else $MAGPIE_RAWS/testsets. Nothing is read from the CR3 files here; the functions only resolve paths and check that
each file exists. A missing root, an unset MAGPIE_RAWS (near_miss) or a missing file raises TestsetError, which names the file and the variable to set.
"""

import json
import os

MANIFEST = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'testsets', 'noise_bands.json'
)  # the manifest


class TestsetError(RuntimeError):
    """the testsets root is not configured, or a frame of the manifest is missing"""

    __test__ = False  # not a pytest class


def root():
    """testsets root folder: MAGPIE_TESTSETS, else $MAGPIE_DATA/testsets, else $MAGPIE_RAWS/testsets; raises
    TestsetError when none of them names an existing folder"""
    tried = []
    for var, sub in (('MAGPIE_TESTSETS', ''), ('MAGPIE_DATA', 'testsets'), ('MAGPIE_RAWS', 'testsets')):
        v = os.environ.get(var, '').strip()
        if v:
            p = os.path.join(os.path.expanduser(v), sub) if sub else os.path.expanduser(v)
            if os.path.isdir(p):
                return p
            tried.append(p)
    raise TestsetError(
        'testsets root not found: set MAGPIE_TESTSETS (or MAGPIE_DATA with a testsets folder); tried %s'
        % (tried or 'nothing')
    )


def noise_bands(primary_only=True):
    """bands of the manifest (dicts as in the module docstring); with primary_only false each band also lists its extra
    frames. Raises TestsetError when the root or any listed file is missing, so a benchmark never runs on fewer
    frames than the manifest names."""
    with open(MANIFEST) as f:
        bands = json.load(f)['bands']
    base = root()
    out, missing = [], []
    for b in bands:
        rel = list(b['primary']) + ([] if primary_only else list(b.get('extra', [])))
        paths = [os.path.join(base, *r.split('/')) for r in rel]
        missing += [p for p in paths if not os.path.isfile(p)]
        out.append(dict(id=b['id'], iso=b['iso'], testset=b['testset'], note=b.get('note', ''), paths=paths))
    if missing:
        raise TestsetError('missing testset frames under %s: %s' % (base, ', '.join(missing)))
    return out


def near_miss():
    """bursts of the manifest's near-miss set (dicts as in the module docstring); paths are resolved against
    MAGPIE_RAWS. Raises TestsetError when MAGPIE_RAWS is unset or not a folder, or any listed file is missing."""
    v = os.environ.get('MAGPIE_RAWS', '').strip()
    base = os.path.expanduser(v)
    if not v or not os.path.isdir(base):
        raise TestsetError('MAGPIE_RAWS is not set to a folder (%r); the near-miss set lives under it' % v)
    with open(MANIFEST) as f:
        sec = json.load(f)['near_miss']
    out, missing = [], []
    for b in sec['bursts']:
        paths = [os.path.join(base, *fr['path'].split('/')) for fr in b['frames']]
        missing += [p for p in paths if not os.path.isfile(p)]
        out.append(
            dict(
                id=b['id'],
                iso=b['iso'],
                testset=b['folder'],
                note=b.get('note', ''),
                paths=paths,
                burst=b['burst'],
                tags=[fr.get('tag') for fr in b['frames']],
                es_rel=[fr.get('es_rel') for fr in b['frames']],
                user_grade=[fr.get('user_grade') for fr in b['frames']],
                user_grade_region=b.get('user_grade_region'),
                user_excluded=b.get('user_excluded', False),
                tag_source=sec.get('tag_source', ''),
            )
        )
    if missing:
        raise TestsetError('missing near-miss frames under %s: %s' % (base, ', '.join(missing)))
    return out
