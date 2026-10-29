# SPDX-License-Identifier: GPL-3.0-or-later
"""Inspect sensor-readout evidence, not codec depth. RAWs are read only.

python tools/inspect_readout.py frame.CR3 ...
python tools/inspect_readout.py --list paths.txt

The list contains one path per line. Output is JSONL; unknown/conflict are
explicit results, I/O failures return a nonzero exit status. Derived depths
are owner-policy predictions, not independently validated ADC labels.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from field import fastmeta, rawcrop, readout  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='*')
    parser.add_argument('--list', type=Path, help='one RAW path per line')
    args = parser.parse_args()
    paths = args.paths
    if args.list:
        paths += [line.strip() for line in args.list.read_text().splitlines() if line.strip()]
    if not paths:
        parser.error('provide RAW paths or --list')
    failed = False
    for path in paths:
        try:
            result = readout.inspect(path).as_dict()
        except (rawcrop.Unavailable, fastmeta.Unsupported, OSError, ValueError, subprocess.SubprocessError) as exc:
            result = readout.Result(None, 'error', str(exc)).as_dict()
            failed = True
        print(json.dumps(dict(file=path, **result), allow_nan=False), flush=True)
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
