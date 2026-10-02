import struct, sys


def boxes(f, start, end, depth=0, path=''):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        hdr = f.read(16)
        size, typ = struct.unpack('>I4s', hdr[:8])
        hl = 8
        if size == 1:
            size = struct.unpack('>Q', hdr[8:16])[0]
            hl = 16
        elif size == 0:
            size = end - pos
        t = typ.decode('latin1')
        extra = ''
        if t in ('stsz', 'co64', 'stco', 'stsd'):
            f.seek(pos + hl)
            extra = f.read(min(40, size - hl)).hex()
        print('  ' * depth + f'{t} @{pos} size {size} {extra}')
        if t in ('moov', 'trak', 'mdia', 'minf', 'stbl', 'dinf'):
            boxes(f, pos + hl, pos + size, depth + 1)
        if t == 'uuid' and depth == 0:
            pass
        pos += size


f = open(sys.argv[1], 'rb')
f.seek(0, 2)
n = f.tell()
boxes(f, 0, n)
