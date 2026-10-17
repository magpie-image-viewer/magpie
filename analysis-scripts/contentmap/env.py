# THROWAWAY spike (content map, 2026-10-17). Not runtime.
"""Environment and import path for the content-map spike scripts. Import it first. Paths come from the environment; the
defaults assume this checkout is a worktree under <top>/magpie/.claude/worktrees/<name> with the scratch folders beside
the main checkout (MAGPIE_TOP overrides <top>). An optional untracked env_local.py (same folder) may set the CONTENTMAP_*
variables of extract.py before they are read. Nothing here is user data."""

import os
import sys

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
_up = os.path.abspath(os.path.join(REPO, '..', '..', '..', '..'))  # worktree -> <top>
TOP = os.environ.get('MAGPIE_TOP', _up)  # folder that holds the shared scratch folders
for k, v in dict(
    MAGPIE_RAWS=os.path.join(os.path.expanduser('~'), 'r52-raws'),
    MAGPIE_CANON_CRXFAST=os.path.join(TOP, 'crxfast', 'build'),
    MAGPIE_SHARPLIB=os.path.join(TOP, 'sharplib', 'build'),
    MAGPIE_MODELS=os.path.join(TOP, 'magpie', 'models'),
    MAGPIE_SCRATCH=os.path.join(TOP, 'magpie-data', '_scratch'),
    FUSCAL_OUT=os.path.join(TOP, 'magpie-data', '_scratch', 'rawnoise', 'rawscore'),
).items():
    os.environ.setdefault(k, v)
try:
    import env_local  # noqa: F401  (untracked: CONTENTMAP_* paths of this machine)
except ImportError:
    pass
SCR = os.path.join(TOP, 'sparrow-scratch', 'contentmap')  # bulk outputs of this spike
R = os.path.join(REPO, 'analysis-scripts', 'rawnoise')
for p in (REPO, R + '/edgewidth', R + '/diffr', R + '/v3', R + '/rawonly', R + '/rawscore'):
    sys.path.insert(0, p)
os.makedirs(SCR, exist_ok=True)
