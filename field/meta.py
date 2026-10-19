# SPDX-License-Identifier: GPL-3.0-or-later
"""Per-file metadata for af_field.py: one persistent exiftool per worker.

Reads the maker notes from the CR3 header bytes (cr3.read_cr3) or from an
in-camera JPEG. Besides what af_bird.py reads:
  - fd_mm: the lens-reported focus distance as a float, from the undocumented
    Canon tag 0x4058 (word 1 = float32). It updates every frame, in ~1 mm
    steps near 1 m, while FocusDistanceLower/Upper come in ~5 % steps. On the
    RF 50 mm it tracks the screen's dot-strip focus with slope 1.05 and an
    offset of about -70 mm (as FocusDistance*, F19). It is NaN when the tag is
    absent; fd_src says which source was used (0x4058 / bracket midpoint).
    Bodies without the tag (or with word 1 = 0) use the bracket midpoint; an
    open bracket (FocusDistanceUpper 655.35 m = infinity) gives NaN, fd_src
    'bracket-inf'.
  - AFPointsInFocus, RollAngle / PitchAngle (camera level), ImageStabilization,
    ShutterMode, FocusMode, SubjectSwitching, AI Servo 1st/2nd image priority,
    SequenceNumber / RawBurstImageNum (0 on all R5 II files seen so far).
No tag was found that marks pre-capture frames (checked on screen bursts).
"""

import atexit, json, multiprocessing.util, os, shutil, struct, subprocess, tempfile
from .fastmeta import KEYS as EXTRA_TAGS  # R5 Mark II maker-note tags of the exiftool fork (field/fastmeta.py, crxfast)

NUM_TAGS = [
    'ValidAFPoints',
    'NumAFPoints',
    'AFImageWidth',
    'AFImageHeight',
    'AFAreaWidths',
    'AFAreaHeights',
    'AFAreaXPositions',
    'AFAreaYPositions',
    'FocusDistanceLower',
    'FocusDistanceUpper',
    'Canon_0x4058',
    'ExposureTime',
    'ISO',
    'FocalLength',
    'FNumber',
    'RollAngle',
    'PitchAngle',
    'SequenceNumber',
    'RawBurstImageNum',
    'MeasuredEV',
    'ExposureCompensation',
]
SETTING_TAGS = [
    'ServoAFCharacteristics',
    'CaseAutoSetting',
    'AFTrackingSensitivity',
    'AFAccelDecelTracking',
    'AFAreaMode',
    'SubjectToDetect',
    'EyeDetection',
    'WholeAreaTracking',
    'ContinuousDrive',
]
TEXT_TAGS = [
    'SubSecDateTimeOriginal',
    'LensModel',
    'Model',
    'FocusMode',
    'ShutterMode',
    'SubjectSwitching',
    'AIServoFirstImage',
    'AIServoSecondImage',
    'ActionPriority',
    'InitialAFPointInServo',
    'ImageStabilization',
    'Orientation',
    'AFPointsInFocus',
    'PictureStyle',
    'Sharpness',
    'HighISONoiseReduction',
    'RFLensType',
    'CanonExposureMode',
    'MeteringMode',
    'WhiteBalance',
    'Quality',
] + SETTING_TAGS
# tags that exist in more than one group: read from this group only (the JSON key stays the bare tag name),
# so that exiftool and fastmeta report the same source (Canon maker notes; Exif IFD for the compensation)
TAG_GROUP = {
    'ExposureCompensation': 'ExifIFD:',
    'MeteringMode': 'Canon:',
    'WhiteBalance': 'Canon:',
    'CanonExposureMode': 'Canon:',
    'Quality': 'Canon:',
}


def exif_args():
    g = lambda t: '-' + TAG_GROUP.get(t, '') + t
    return ['-j', '-q', '-u'] + [g(t) + '#' for t in NUM_TAGS] + [g(t) for t in TEXT_TAGS]


def exiftool_cmd():
    """the exiftool command: MAGPIE_EXIFTOOL (path of the exiftool script or executable) when set, else
    'exiftool' from PATH. A Perl script is run through perl on Windows, where it cannot run by itself."""
    exe = os.environ.get('MAGPIE_EXIFTOOL', '').strip() or 'exiftool'
    if os.name == 'nt' and os.path.isfile(exe) and not exe.lower().endswith('.exe'):
        return ['perl', exe]
    return [exe]


class ExifTool:
    """One persistent exiftool (-stay_open) per worker process (as in af_bird.py).
    Raises OSError (FileNotFoundError) when exiftool cannot be started."""

    def __init__(self):
        self.p = subprocess.Popen(
            exiftool_cmd() + ['-stay_open', 'True', '-@', '-'],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self.dir = tempfile.mkdtemp(prefix='af_field_', dir='/dev/shm' if os.path.isdir('/dev/shm') else None)
        atexit.register(self.close)
        multiprocessing.util.Finalize(self, self.close, exitpriority=10)

    def meta(self, name, head):
        """exiftool on the CR3 header bytes, stored under the file's own name"""
        tmp = os.path.join(self.dir, name)
        with open(tmp, 'wb') as f:
            f.write(head)
        try:
            return self.meta_file(tmp)
        finally:
            os.unlink(tmp)

    def meta_file(self, path):
        self.p.stdin.write(('\n'.join(exif_args() + [path, '-execute1']) + '\n').encode())
        self.p.stdin.flush()
        out = b''
        while not out.endswith(b'{ready1}\n'):
            line = self.p.stdout.readline()
            if not line:
                raise RuntimeError('exiftool died')
            out += line
        return json.loads(out[: -len(b'{ready1}\n')])[0]

    def close(self):
        if self.p.poll() is None:
            try:
                self.p.stdin.write(b'-stay_open\nFalse\n')
                self.p.stdin.flush()
                self.p.wait(5)
            except Exception:
                pass
        shutil.rmtree(self.dir, ignore_errors=True)


def f32(word):
    return struct.unpack('<f', struct.pack('<I', int(word) & 0xFFFFFFFF))[0]


FD_INF = 655.345  # FocusDistanceUpper at or above this (655.35 = 0xffff / 100) means infinity


def focus_mm(e):
    """-> (fd_mm, source). 0x4058 word 1 as float32 when it is a plausible
    distance, else the midpoint of FocusDistanceLower/Upper (m); NaN with
    source 'bracket-inf' when the upper bound is infinity (no midpoint)."""
    if e.get('FocusDistanceMM'):  # Olympus: FocusInfo FocusDistance, millimetres (field/orf.py)
        return float(e['FocusDistanceMM']), 'olympus'
    v = e.get('Canon_0x4058')
    if isinstance(v, str):
        w = v.split()
        if len(w) >= 2:
            try:
                d = f32(w[1])
                if 50 < d < 1e6:
                    return d, '0x4058'
            except (ValueError, struct.error):
                pass
    lo, hi = e.get('FocusDistanceLower'), e.get('FocusDistanceUpper')
    try:
        lo, hi = float(lo), float(hi)
        if 0 < lo and hi >= FD_INF:
            return float('nan'), 'bracket-inf'
        if 0 < lo < 1000 and 0 < hi < 1000:
            return 500 * (lo + hi), 'bracket'
    except (TypeError, ValueError):
        pass
    return float('nan'), 'none'


def af_boxes(e, img_w=None, img_h=None):
    """AF areas in image pixels (x0, y0, x1, y1), as af_bird.af_boxes: centres
    relative to the image centre, +y up, in AFImageWidth x AFImageHeight,
    scaled to the analysed image when that differs."""
    n = int(e.get('ValidAFPoints') or 0)
    if not n:
        return []
    arr = lambda k: [int(v) for v in str(e[k]).split()][:n]
    W, H = e['AFImageWidth'], e['AFImageHeight']
    out = []
    for w, h, x, y in zip(arr('AFAreaWidths'), arr('AFAreaHeights'), arr('AFAreaXPositions'), arr('AFAreaYPositions')):
        cx, cy = W / 2 + x, H / 2 - y
        out.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
    if img_w and img_h and (img_w, img_h) != (W, H):
        sx, sy = img_w / W, img_h / H
        out = [(x0 * sx, y0 * sy, x1 * sx, y1 * sy) for x0, y0, x1, y1 in out]
    return out


def box_ok(b, W, H):
    """True when AF box b (x0, y0, x1, y1 image px) is a usable box in a W x H image: positive width and height and a
    centre inside the image. The R5 Mark II writes a zero-size point far off the image (x=-4096, w=h=0) for a Flexible
    Zone AF 1 frame without a placed point; that is no AF box."""
    if not (b[2] > b[0] and b[3] > b[1]):
        return False
    if W and H:
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        return 0 <= cx <= W and 0 <= cy <= H
    return True


def af_mode_use(boxes, focus_pts, W, H):
    """(mode, use) of a frame from its AF boxes (af_boxes, one per AF point, in point order) and the indices of its
    in-focus points: degenerate boxes (box_ok) are dropped first; one valid box is 'single' (use = [it]), several are
    'multi' (use = the in-focus valid ones), none is 'none' (the frame has no AF target)"""
    ok = [i for i, b in enumerate(boxes) if box_ok(b, W, H)]
    if len(ok) == 1:
        return 'single', [boxes[ok[0]]]
    if ok:
        return 'multi', [boxes[i] for i in focus_pts if i in ok]
    return 'none', []


def settings_key(e):
    g = lambda k: str(e.get(k, '?'))
    if 'auto' in g('ServoAFCharacteristics').lower():
        case = f"CaseAuto {g('CaseAutoSetting')}"
    else:
        case = f"{g('ServoAFCharacteristics')} TS {g('AFTrackingSensitivity')} AD {g('AFAccelDecelTracking')}"
    return (
        f"{case} | {g('AFAreaMode')} | subj {g('SubjectToDetect')} eye {g('EyeDetection')} "
        f"WAT {g('WholeAreaTracking')} | {g('ContinuousDrive')}"
    )


def servo_label(e):
    """short label of the Servo settings under test"""
    g = lambda k: str(e.get(k, '?'))
    if 'auto' in g('ServoAFCharacteristics').lower():
        return f"CaseAuto {g('CaseAutoSetting')}"
    return (
        f"TS{int(e['AFTrackingSensitivity']):+d} AD{int(e['AFAccelDecelTracking']):+d}"
        if str(e.get('AFTrackingSensitivity', '')).lstrip('+-').isdigit()
        and str(e.get('AFAccelDecelTracking', '')).lstrip('+-').isdigit()
        else f"TS{g('AFTrackingSensitivity')} AD{g('AFAccelDecelTracking')}"
    )
