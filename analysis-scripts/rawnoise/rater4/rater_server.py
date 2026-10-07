# THROWAWAY research code (RAW noise spike, round-4 phone rater, 2026-10-07). Not runtime code. Writes only picks.csv
# (and its backup copies and picks.log.csv) in --dir.
"""Server of the round-4 phone rater: the round-3 server (rater3/rater_server.py) with the round-4 page.

  python rater_server.py --host <lan ip> --port 8122 [--dir <rater folder>]

Default folder: $MAGPIE_SCRATCH/rawnoise/rater4 (items.json and img/ written by build_rater4.py). Same endpoints,
picks.csv and picks.log.csv as round 3; only the page (rater.html in this folder) and the default folder differ.
"""

import argparse
import os
import signal
import sys
import threading
from http.server import ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'rater3'))
import rater_server as RS

RS.HERE = HERE  # the handler serves rater.html from this folder


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--host', default='127.0.0.1')
    ap.add_argument('--port', type=int, default=8122)
    ap.add_argument('--dir', default=os.path.join(RS.SCRATCH, 'rawnoise', 'rater4'))
    a = ap.parse_args()
    app = RS.App(a.dir)
    srv = ThreadingHTTPServer((a.host, a.port), RS.make_handler(app))
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=srv.shutdown, daemon=True).start())
    print(f'rater on http://{a.host}:{a.port}/  ({len(app.items)} items, picks -> {app.csv})', flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
