"""python -m raterkit <command>: serve | stop | status <round dir> (server.py), registry backfill|count|check, analyse <dir>"""

import sys

from . import server


def registry(argv):
    """registry backfill (rebuild rounds 1-7, the 854 set and the graded frames from scratch files), count, check <file> <datetime>"""
    from . import exclude

    cmd = argv[0] if argv else 'count'
    reg = exclude.Registry()
    if cmd == 'backfill':
        exclude.backfill(reg)
        reg.save()
    if cmd in ('backfill', 'count'):
        print('registry %s: %d rows, %d wildcard file names' % (reg.path, len(reg.rows), len(reg.wild)))
        for rnd, kinds in sorted(reg.counts().items()):
            print('  %-8s %s' % (rnd, ', '.join('%s %d' % kv for kv in sorted(kinds.items()))))
    elif cmd == 'check':
        print('new' if reg.is_new((argv[1], argv[2] if len(argv) > 2 else '')) else 'seen')
    else:
        raise SystemExit('registry backfill | count | check <file name> [<time stamp>]')


def main():
    a = sys.argv[1:]
    if a and a[0] == 'registry':
        registry(a[1:])
    elif a and a[0] == 'analyse' and len(a) == 2:
        from . import analysis

        analysis.report(a[1])
    else:
        server.main(a)


if __name__ == '__main__':
    main()
