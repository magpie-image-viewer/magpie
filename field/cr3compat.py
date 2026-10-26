# SPDX-License-Identifier: GPL-3.0-or-later
"""CR3 files from any Canon body: container probe, clear reasons and graceful degradation for the viewer.

The analysis (field/frame.py, field/fastframe.py) needs the full-size JPEG that the first track of a CR3
holds. Every CR3 body writes one, except in HDR PQ mode (bodies with an "HDR PQ" setting; seen here on the
EOS R5 Mark II and EOS R8 samples): then the full-size image, the ~1620x1080 PRVW preview and the THMB thumbnail are all
HEVC (10-bit, BT.2020 primaries, PQ transfer), and there is no JPEG in the file. Unknown future layouts
can fail in other ways. For those files this module gives the viewer what it can still show:

  probe(head)           which codec the full-size image, the preview and the thumbnail use
  reason(err, head)     one sentence for the page, instead of a Python exception
  meta_row(path, err)   the metadata part of a frame row (body, lens, exposure, AF area and boxes, focus
                        distance), from fastmeta (exiftool where fastmeta is unsure, fastmeta's partial reader
                        where exiftool is missing); the row keeps its 'error' key, so it is never scored
  af_note(row)          why a frame has no AF box ("AF data not available for <body>: manual focus", ...)
  preview_jpeg(head)    the PRVW preview as a JPEG: the stored JPEG, else the HEVC preview decoded by
                        ffmpeg (optional, on PATH or in MAGPIE_FFMPEG) and tone-mapped from PQ to sRGB, else None
  placeholder_jpeg(..)  a grey image with a message, when nothing can be decoded

Nothing here writes to the CR3 files: they are opened read-only.
"""

import io, math, os, shutil, struct, subprocess
import numpy as np

from field.cr3 import read_head

PRVW_UUID = bytes.fromhex('eaf42b5e1c984b88b9fbb7dc406e4d16')
HDR_REASON = (
    'HDR PQ CR3: the camera stored the embedded images as HEVC (10-bit PQ), not JPEG, so there is '
    'no image for the sharpness analysis'
)


def _kids(buf, a, b):
    while a + 8 <= b:
        size, typ = struct.unpack_from('>I4s', buf, a)
        hl = 8
        if size == 1:
            if a + 16 > b:
                return
            size, hl = struct.unpack_from('>Q', buf, a + 8)[0], 16
        elif size == 0:
            size = b - a
        if size < hl:
            return
        yield typ, a + hl, min(a + size, b)
        a += size


def _child(buf, span, name):
    if span is None:
        return None
    return next(((x, y) for t, x, y in _kids(buf, *span) if t == name), None)


def _stored_image(buf, p):
    """codec of the image stored at buf[p:] in a PRVW or THMB box: 'JPEG', 'HEVC' or None"""
    if buf.find(b'\xff\xd8', p, p + 64) >= 0:
        return 'JPEG'
    if buf.find(b'hvcC', p, p + 128) >= 0:
        return 'HEVC'
    return None


def probe(head):
    """-> dict(ftyp, full, prvw, thmb, hdr): the major brand, and the codec ('JPEG', 'HEVC', '?' or None when
    the image is absent) of the full-size image (trak 1), the PRVW preview and the THMB thumbnail"""
    out = dict(ftyp=None, full=None, prvw=None, thmb=None, hdr=False)
    try:
        top = list(_kids(head, 0, len(head)))
        if top and top[0][0] == b'ftyp':
            out['ftyp'] = head[top[0][1] : top[0][1] + 4].decode('latin1')
        moov = next(((x, y) for t, x, y in top if t == b'moov'), None)
        trak = _child(head, moov, b'trak')
        stbl = _child(head, _child(head, _child(head, trak, b'mdia'), b'minf'), b'stbl')
        stsd = _child(head, stbl, b'stsd')
        if stsd is not None:
            ent = head[stsd[0] : stsd[1]]
            out['full'] = 'HEVC' if (b'HEVC' in ent or b'hvcC' in ent) else 'JPEG' if b'JPEG' in ent else '?'
        i = head.find(b'PRVW')
        if i >= 4:
            out['prvw'] = _stored_image(head, i + 4)
        i = head.find(b'THMB')
        if i >= 4:
            out['thmb'] = _stored_image(head, i + 4)
    except (struct.error, ValueError, IndexError):
        pass
    out['hdr'] = out['full'] == 'HEVC' or out['prvw'] == 'HEVC'
    return out


def reason(err, head=None):
    """one sentence for the page about why a CR3 could not be analysed (err: the exception text)"""
    p = probe(head) if head else {}
    e = str(err)
    if p.get('hdr') or 'HDR PQ' in e:
        return HDR_REASON
    if 'bad embedded JPEG' in e:
        return 'the full-size JPEG embedded in the CR3 is missing or damaged'
    if 'no moov/mdat' in e:
        return 'not a CR3 layout this viewer can read (no moov or mdat box)'
    if 'exiftool' in e.lower() and 'start' in e.lower():
        return 'exiftool is not installed and the fast metadata reader could not read this file'
    return f'the analysis failed ({e})'


# ---- metadata of a frame that cannot be analysed ----

META_KEYS = (
    'Model',
    'LensModel',
    'FocusMode',
    'ShutterMode',
    'AFAreaMode',
    'SubjectToDetect',
    'EyeDetection',
    'WholeAreaTracking',
    'ServoAFCharacteristics',
    'CaseAutoSetting',
    'AFTrackingSensitivity',
    'AFAccelDecelTracking',
    'SubjectSwitching',
    'AIServoFirstImage',
    'AIServoSecondImage',
    'ActionPriority',
    'InitialAFPointInServo',
    'ImageStabilization',
    'Orientation',
    'PictureStyle',
    'Sharpness',
    'HighISONoiseReduction',
    'ContinuousDrive',
    'CanonExposureMode',
    'MeteringMode',
    'WhiteBalance',
    'Quality',
)


def meta_row(path, err):
    """the metadata keys of a frame row for a CR3 the analysis failed on (af_field._work's error row err):
    the error row plus body, lens, exposure, AF area and boxes (in AFImageWidth x AFImageHeight pixels, which
    is the full-size image size on every body checked), focus distance, 'note' (the reason for the page) and
    'meta_src' ('fast', 'exiftool', 'fast-partial' or '' when the metadata could not be read either)"""
    from field import fastmeta, frame, meta, optics

    row = dict(err)
    why = str(err.get('error', ''))
    if why.startswith('unreadable file'):  # not a CR3 question: the file cannot be opened (never read it again here)
        row.update(note=why[0].upper() + why[1:], hdr=False, meta_src='')
        return row
    head = None
    try:
        head = read_head(path)
    except OSError:
        pass
    e, src = {}, ''
    if head:
        try:
            e, src = fastmeta.get(None, os.path.basename(path), head)
        except Exception:
            try:
                e, src = fastmeta.meta(head, strict=False), 'fast-partial'
            except Exception:
                e, src = {}, ''
    model = e.get('Model') or 'this camera'
    why_text = reason(err.get('error', ''), head)
    if why_text == HDR_REASON or 'exiftool is not installed' in why_text:  # a valid file the viewer cannot analyse
        row['note'] = f'Analysis not available for {model}: {why_text}'
    elif not head or 'no moov' in str(err.get('error', '')):  # empty, foreign or cut before the CR3 structure
        row['note'] = 'Not a valid CR3: ' + ('the file is empty' if not head else why_text)
    else:  # a CR3 whose data failed to decode
        row['note'] = f'Damaged file: {why_text}'
    row['hdr'] = bool(head and probe(head)['hdr'])
    row['meta_src'] = src
    if not e:
        return row
    for k in META_KEYS:
        if e.get(k) is not None:
            row[k] = e[k]
    fd, fd_src = meta.focus_mm(e)
    row.update(
        time=e.get('SubSecDateTimeOriginal'),
        fl=e.get('FocalLength'),
        fnum=e.get('FNumber'),
        exp_s=e.get('ExposureTime'),
        iso=e.get('ISO'),
        expcomp=e.get('ExposureCompensation'),
        roll=e.get('RollAngle'),
        pitch=e.get('PitchAngle'),
        n_af=int(e.get('ValidAFPoints') or 0),
        fd_mm=None if math.isnan(fd) else fd,
        fd_src=fd_src,
        fd_lo=e.get('FocusDistanceLower'),
        fd_hi=e.get('FocusDistanceUpper'),
        setting=meta.settings_key(e),
        servo=meta.servo_label(e),
        sensor_diag=optics.sensor_diag_of(head),
    )
    W, H = e.get('AFImageWidth'), e.get('AFImageHeight')
    try:
        boxes = meta.af_boxes(e) if W and H else []
        pts = frame._in_focus_points(e)
    except (KeyError, ValueError, TypeError):
        boxes, pts = [], []
    fmt = lambda bs: ';'.join('%d,%d,%d,%d' % tuple(map(round, b)) for b in bs)
    row['img_w'], row['img_h'] = W, H
    row['af_in_focus'] = len(pts)
    mode, use = meta.af_mode_use(boxes, pts, W, H)
    if mode == 'single':
        row.update(af_mode='single', af_boxes=fmt(use), focus_pts='')
    elif mode == 'multi':
        row.update(af_mode='multi', af_boxes='', focus_pts=fmt(use))
    else:
        row.update(af_mode='none', af_boxes='', focus_pts='')
    return row


def af_note(r):
    """why frame row r has no usable AF box, or '' when it has one ('AF data not available for <body>: ...')"""
    g = lambda k: r.get(k) if isinstance(r.get(k), str) else ''
    mode = g('af_mode')
    model = g('Model') or 'this camera'
    if mode == 'single':
        return ''
    if mode == 'multi':
        return '' if g('focus_pts') else f'No AF point in focus recorded ({model})'
    area, fm = g('AFAreaMode'), g('FocusMode')
    if not area:
        why = 'no AF information found in the maker notes'
    elif area.startswith('Off') or fm.startswith('Manual'):
        why = 'manual focus'
    elif area.startswith('Unknown'):
        why = f'AF area mode not recognised ({area})'
    else:
        why = 'the camera recorded no AF area for this frame'
    return f'AF data not available for {model}: {why}'


# ---- images ----


def _ffmpeg():
    exe = os.environ.get('MAGPIE_FFMPEG', '').strip()
    if exe == '0':
        return None
    return exe if exe and os.path.isfile(exe) else shutil.which('ffmpeg')


def _hevc_annexb(data):
    """Annex-B HEVC stream of a Canon PRVW/THMB image payload (CISZ, hvcC, colr, pixi, IMGD boxes): the
    parameter sets of hvcC, then the length-prefixed NAL units of IMGD with start codes. -> (stream, w, h)"""
    boxes, q = {}, 0
    while q + 8 <= len(data):
        bs, bt = struct.unpack_from('>I4s', data, q)
        if bs < 8:
            break
        boxes[bt] = data[q + 8 : q + bs]
        q += bs
        if bt == b'IMGD':
            break
    hv, img, cisz = boxes.get(b'hvcC'), boxes.get(b'IMGD'), boxes.get(b'CISZ')
    if hv is None or img is None or len(hv) < 23:
        raise ValueError('no hvcC or IMGD box')
    lsm = (hv[21] & 3) + 1
    out, r = [], 23
    for _ in range(hv[22]):
        n = struct.unpack_from('>H', hv, r + 1)[0]
        r += 3
        for _ in range(n):
            ln = struct.unpack_from('>H', hv, r)[0]
            out.append(b'\0\0\0\1' + hv[r + 2 : r + 2 + ln])
            r += 2 + ln
    img, r = img[4:], 0  # IMGD: its own 4-byte length, then the NAL units
    while r + lsm <= len(img):
        ln = int.from_bytes(img[r : r + lsm], 'big')
        out.append(b'\0\0\0\1' + img[r + lsm : r + lsm + ln])
        r += lsm + ln
    cw, ch = struct.unpack_from('>II', cisz, 4) if cisz is not None and len(cisz) >= 12 else (0, 0)
    return b''.join(out), cw, ch


def _pq_to_srgb(rgb16):
    """uint16 RGB (BT.2020 primaries, PQ, full range) -> uint8 sRGB: PQ EOTF, BT.2020 -> BT.709, 100 cd/m2 as
    SDR white with an extended Reinhard roll-off (white at 4x), sRGB transfer. A preview, not a colour match."""
    m1, m2, c1, c2, c3 = 2610 / 16384, 2523 / 4096 * 128, 3424 / 4096, 2413 / 4096 * 32, 2392 / 4096 * 32
    e = rgb16.astype(np.float32) / 65535
    p = e ** (1 / m2)
    lin = 10000 * (np.maximum(p - c1, 0) / (c2 - c3 * p)) ** (1 / m1)
    M = np.array([[1.6605, -0.5876, -0.0728], [-0.1246, 1.1329, -0.0083], [-0.0182, -0.1006, 1.1187]], np.float32)
    x = np.maximum(lin @ M.T / 100, 0)
    x = x * (1 + x / 16) / (1 + x)
    s = np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(np.maximum(x, 0.0031308), 1 / 2.4) - 0.055)
    return (np.clip(s, 0, 1) * 255 + 0.5).astype(np.uint8)


def hevc_image(head, box=b'PRVW', timeout=20):
    """the HEVC image of the PRVW (or THMB) box as an 8-bit sRGB numpy array (h, w, 3), or None when there is
    none or ffmpeg is not available"""
    exe = _ffmpeg()
    i = head.find(box) if head else -1
    if exe is None or i < 4:
        return None
    p = i + 4
    try:
        w, h = struct.unpack_from('>HH', head, p + 6)
        sz = struct.unpack_from('>I', head, p + 12)[0]
        stream, cw, ch = _hevc_annexb(head[p + 16 : p + 16 + sz])
        cw, ch = cw or w, ch or h
        r = subprocess.run(
            [
                exe,
                '-v',
                'error',
                '-f',
                'hevc',
                '-i',
                '-',
                '-frames:v',
                '1',
                '-vf',
                'scale=in_color_matrix=bt2020:in_range=pc,format=rgb48le',
                '-f',
                'rawvideo',
                '-',
            ],
            input=stream,
            capture_output=True,
            timeout=timeout,
        )
    except (struct.error, ValueError, OSError, subprocess.SubprocessError):
        return None
    if r.returncode != 0 or not r.stdout:
        return None
    n = len(r.stdout) // 6
    # coded size: CISZ (a multiple of 8 or 16); fall back to guessing from the byte count
    if cw * ch != n:
        cw = next((c for c in (cw, (w + 15) // 16 * 16, (w + 7) // 8 * 8, w) if c and n % c == 0), None)
        if cw is None:
            return None
        ch = n // cw
    a = np.frombuffer(r.stdout[: 6 * cw * ch], '<u2').reshape(ch, cw, 3)[:h, :w]
    return _pq_to_srgb(a)


def _jpeg(rgb, quality=85):
    from PIL import Image

    out = io.BytesIO()
    Image.fromarray(rgb).save(out, 'JPEG', quality=quality)
    return out.getvalue()


def preview_jpeg(head):
    """the ~1620x1080 preview as JPEG bytes: the stored PRVW JPEG, else the decoded HEVC preview, else None"""
    i = head.find(b'PRVW') if head else -1
    if i >= 0:
        j = head.find(b'\xff\xd8', i, i + 64)
        if j >= 0:
            return head[j:]
    rgb = hevc_image(head, b'PRVW')
    return _jpeg(rgb) if rgb is not None else None


def placeholder_jpeg(lines, w=1620, h=1080):
    """a dark grey JPEG with the text lines centred, for a frame without a decodable image"""
    from PIL import Image, ImageDraw, ImageFont

    im = Image.new('RGB', (w, h), (38, 39, 43))
    d = ImageDraw.Draw(im)
    try:
        font = ImageFont.load_default(size=max(12, h // 30))
    except TypeError:  # Pillow < 10.1: fixed-size bitmap font
        font = ImageFont.load_default()
    y = h // 2 - len(lines) * h // 50
    for s in lines:
        tw = d.textlength(s, font=font)
        d.text(((w - tw) / 2, y), s, fill=(200, 200, 205), font=font)
        y += h // 25
    out = io.BytesIO()
    im.save(out, 'JPEG', quality=80)
    return out.getvalue()


def image_or_placeholder(path, head=None):
    """(JPEG bytes, decoded) for a CR3 without a usable embedded JPEG: the HEVC preview when ffmpeg can decode
    it, else a placeholder that says why"""
    try:
        head = head if head is not None else read_head(path)
    except OSError:
        head = b''
    jpg = preview_jpeg(head) if head else None
    if jpg is not None:
        return jpg, True
    if head and probe(head)['hdr']:
        lines = [
            os.path.basename(path),
            'HDR PQ CR3: the images in this file are HEVC, not JPEG.',
            'Install ffmpeg (on PATH, or set MAGPIE_FFMPEG) to see the preview.',
        ]
    else:
        lines = [os.path.basename(path), 'No image this viewer can decode in this file.']
    return placeholder_jpeg(lines), False


def work(p, raw=True, blur=True):
    """pool worker for the viewer: af_field._work, and for a CR3 it could not analyse the error row enriched
    by meta_row (still an error row: cached as such, never scored)"""
    import af_field

    r = af_field._work(p, raw, blur)
    if 'error' in r and p.lower().endswith('.cr3'):
        try:
            r = meta_row(p, r)
        except Exception as e:  # never lose the original error row
            r['note'] = f"Analysis not available: {r.get('error')} (metadata: {type(e).__name__}: {e})"
    return r


FRAME_KEYS = (
    'note',
    'hdr',
    'meta_src',
    'time',
    'af_mode',
    'af_boxes',
    'focus_pts',
    'af_in_focus',
    'n_af',
    'img_w',
    'img_h',
    'fl',
    'fnum',
    'exp_s',
    'iso',
    'expcomp',
    'roll',
    'pitch',
    'fd_mm',
    'fd_src',
    'fd_lo',
    'fd_hi',
    'setting',
    'servo',
    'sensor_diag',
) + META_KEYS


def error_frame(r):
    """the page's frame dict for an error row: file, error and the metadata meta_row found"""
    out = dict(file=r['file'], error=r['error'])
    out.update((k, r[k]) for k in FRAME_KEYS if k in r and r[k] is not None)
    if out.get('af_mode') and out['af_mode'] != 'single':
        out['af_note'] = af_note(out)
    return out
