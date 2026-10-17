# THROWAWAY spike (Content Map, round 2, 2026-10-17). Not runtime.
"""Start the scratch viewer of this worktree on <scratch>/burstlink (symlinks to the burst) at port 8101, owner agent, scratch
state. Usage: start_viewer.py [port]. The process replaces this one; stop it by PID."""

import os
import sys

import env

port = sys.argv[1] if len(sys.argv) > 1 else '8101'
S = env.SCR
os.makedirs(os.path.join(S, 'vstate'), exist_ok=True)
os.chdir(env.REPO)
py = os.environ.get('MAGPIE_PY') or os.path.join(env.TOP, 'magpie', '.venv', 'bin', 'python')
os.execv(
    py,
    [
        py,
        'af_viewer.py',
        os.path.join(S, 'burstlink'),
        '--host',
        '127.0.0.1',
        '--port',
        port,
        '--owner',
        'agent',
        '--state-dir',
        os.path.join(S, 'vstate'),
        '--ratings',
        os.path.join(S, 'vstate', 'ratings.csv'),
    ],
)
