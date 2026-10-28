# SPDX-License-Identifier: GPL-3.0-or-later
"""Debug package of one frame (the viewer's Options menu, GET /api/debug/package): a zip with everything an agent needs
to replay the frame's readings offline, in format "magpie-debug/1".

build(path, out_dir, ...) -> dict(path, name, size, sha256, gaps, ms): writes <out_dir>/magpie-debug-<h>.zip where h is the
first 16 hex digits of sha256 over the CR3's sha256 hex, the canonical JSON of target.json and the canonical JSON of
manifest.versions, so the same frame with the same target and the same code versions gives the same name. The zip holds
manifest.json, target.json, target_mask.png (a mask target only), readings/frame.json, readings/burst.json, raw/<the CR3's
own name> (a byte-exact copy, stored), images/preview.jpg, images/target_crop.png (16-bit linear luma of the target region,
before any display gamma), images/target_crop_display.png (the same crop with the Scoring Tone, 8 bit), logs/session.jsonl (the viewer's session log so far)
and README.txt.
A field that cannot be filled stays in its file as null and the manifest's gaps list says why.

The module reads the CR3 read only (it is opened with 'rb' and streamed into the zip once, hashed on the way) and writes
only under out_dir. It knows nothing of the viewer's server state: the caller gathers target pieces, readings and
settings (af_viewer.py debug_gather) and hands them in as plain data. make_target turns the pieces into target.json,
collect_versions / collect_libs / collect_env / git_state describe the code and the machine. Nothing here changes a
reading, so no version constant is bumped for it."""

import datetime
import hashlib
import io
import json
import math
import os
import platform
import re
import subprocess
import sys
import time
import zipfile

import numpy as np
from PIL import Image, ImageDraw

FORMAT = 'magpie-debug/1'
KEEP = 5  # packages kept in the out_dir (the newest by modification time); older ones and half-written ones are removed
CHUNK = 1 << 20  # bytes per read of the CR3 while it is copied into the zip and hashed
PREVIEW_QUALITY = 95  # JPEG quality of images/preview.jpg
LUMA_SCALE = 65535  # images/target_crop.png: linear luma 1.0 is this value (clipped); the file is 16-bit grey
VERSION_NAME = re.compile(
    r'^(?:[A-Z][A-Z0-9]*_)*V$|^VERSION$|^[A-Z][A-Z0-9_]*_VERSION$'
)  # a module constant that names a version
VERSION_MODULES = (  # imported when not loaded yet, so the manifest lists them even from a bare call
    'af_field',
    'field.focus_abs',
    'field.cppmodel',
    'field.merged',
    'field.subject',
    'field.subject_cpu',
    'field.rawgate',
    'field.track',
    'field.regdetail',
    'field.bandladder',
)
SECRET_TAGS = re.compile(
    r'serial|owner|gps|artist|copyright|author|camerainfo|userdef', re.I
)  # maker-note tags kept out of frame.json
PATH_KEY = re.compile(
    r'dir|folder|root|path|copy|recent|last|file', re.I
)  # settings that name a place on this computer

README = """Magpie debug package ({format})

One frame, packed so that an agent can replay what the viewer measured, offline.

  manifest.json              what this is: format, source file (name, size, sha256, mtime), git commit of the viewer,
                             every version constant, library versions, MAGPIE_* environment, viewer settings, gaps
  target.json                what was measured: kind (box, mask or none), the box in RAW sensor pixels, the camera's
                             AF points, the subject source, the mask file
  target_mask.png            only for a mask target: 8-bit mask (255 inside), at the full resolution the runtime reads
  readings/frame.json        every reading the viewer holds for the frame: the Library View rows (the numbers behind every
                             displayed value), the heat maps, the level and why, the scores, the Frame Noise line, Green
                             Detail registration, the Noise Ceiling, the maker-note AF data, the frame's stored rows
  readings/burst.json        the summary rows of every frame of this frame's burst (no neighbour CR3 is included)
  logs/session.jsonl         the viewer's session log up to the package (what it scored, showed and failed at), one JSON record per line
  raw/{raw}   the CR3, byte for byte; re-process this file to reproduce the readings
  images/preview.jpg         the full frame as the viewer shows it, the target drawn (JPEG quality {q})
  images/target_crop.png     16-bit grey PNG: the RAW luma of the target region before any display gamma, linear:
                             value / {scale} = linear luma, 1.0 clipped (the pipeline's own demosaic and camera matrix)
  images/target_crop_display.png   the same crop as 8-bit grey with the Scoring Tone (median to 0.18, sRGB gamma)

Coordinates: boxes in target.json are RAW sensor pixels (the full sensor mosaic, margins included). The viewer's own
image pixels are those of the embedded JPEG, unrotated: sensor px = image px + (crop_left, crop_top) (target.json crop).

Package name: magpie-debug-<h>.zip, h = first 16 hex digits of sha256 over the CR3's sha256 (hex), the canonical JSON
(sorted keys, compact separators) of target.json and the canonical JSON of manifest.versions.

PRIVACY: the CR3 carries its EXIF and maker notes: the camera body and lens serial numbers, possibly GPS and the owner
name. readings/frame.json leaves the serial, owner and GPS tags out, the CR3 does not. Share the package deliberately.
"""


def clean(v):
    """a JSON-safe copy of v: numpy scalars and arrays as Python numbers and lists, NaN and infinity as None, tuples and sets
    as lists, keys as strings, bytes as a size note"""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, (np.bool_,)):
        return bool(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        f = float(v)
        return f if math.isfinite(f) else None
    if isinstance(v, np.ndarray):
        return clean(v.tolist())
    if isinstance(v, dict):
        return {str(k): clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set, frozenset)):
        return [clean(x) for x in v]
    if isinstance(v, (bytes, bytearray)):
        return f'<{len(v)} bytes>'
    return str(v)


def canon(obj):
    """the canonical JSON text of obj (cleaned, sorted keys, compact separators, ASCII) that the package name hashes"""
    return json.dumps(clean(obj), sort_keys=True, separators=(',', ':'), ensure_ascii=True, allow_nan=False)


def package_hash(cr3_sha256, target, versions):
    """the 16 hex digits of the package name"""
    return hashlib.sha256((cr3_sha256 + canon(target) + canon(versions)).encode('ascii')).hexdigest()[:16]


def iso_utc(t=None):
    """a UTC ISO 8601 text of the epoch time t (default: now), whole seconds"""
    return datetime.datetime.fromtimestamp(time.time() if t is None else t, datetime.timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ'
    )


# ---- what code and machine produced the readings ----


def collect_versions(extra=None):
    """-> (dict module -> {constant: value}, gaps): every module constant that names a version (CACHE_V, MODEL_V, SM_V, GATE_V,
    CAL_V, VERSION, RGD_V, ...) of the loaded field modules and af_field, and of the modules in extra (name -> module: the
    viewer script itself, which runs as __main__). Modules in VERSION_MODULES that are not loaded are imported; one that
    cannot be imported is a gap. Values are str, int or float; a long string is cut at 300 characters"""
    import importlib

    gaps, mods = [], {}
    for n in VERSION_MODULES:
        try:
            mods[n] = sys.modules.get(n) or importlib.import_module(n)
        except Exception as e:  # noqa: BLE001 - an optional dependency of the module is missing
            gaps.append(f'versions: {n} not importable ({type(e).__name__})')
    for n, m in list(sys.modules.items()):
        if n == 'af_field' or n.startswith('field.'):
            mods.setdefault(n, m)
    for n, m in (extra or {}).items():
        mods[n] = m
    out = {}
    for n, m in sorted(mods.items()):
        if m is None:
            continue
        vals = {}
        for a in sorted(dir(m)):
            if a.startswith('_') or not VERSION_NAME.match(a):
                continue
            v = getattr(m, a, None)
            if isinstance(v, bool) or not isinstance(v, (str, int, float)):
                continue
            vals[a] = v[:300] if isinstance(v, str) else v
        if vals:
            out[n[len('field.') :] if n.startswith('field.') else n] = vals
    return out, gaps


def _git(args, cwd):
    """the stdout of a git call in cwd, or None (no git, not a repository, error)"""
    try:
        r = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def git_state(repo):
    """-> dict(commit, dirty) of the repository at repo: the HEAD commit and whether tracked files differ from it (None
    for both when git cannot tell)"""
    c = _git(['rev-parse', 'HEAD'], repo)
    st = _git(['status', '--porcelain', '--untracked-files=no'], repo)
    return dict(commit=c, dirty=None if st is None else bool(st))


def collect_libs(box_backend=None):
    """-> (dict, gaps): sharplib (ABI, version, instruction set, the commit of its checkout when it sits in a git
    repository), crxfast (ABI, version, instruction set, commit), rawpy, numpy, python, platform and the box backend in
    use. The two C libraries are read where the viewer already loaded them; libsharp exports no version string, so its
    version is null and the commit stands for it"""
    gaps, libs = [], {}
    try:
        from field import cppbox

        lib = cppbox.load()
        if lib is None:
            raise RuntimeError(cppbox.error)
        isa = None
        try:
            import ctypes

            v = ctypes.c_int32(0)
            lib.sharp_get_isa(ctypes.byref(v))
            isa = lib.sharp_isa_name(v.value)
            isa = isa.decode() if isa else None
        except Exception:  # noqa: BLE001 - an older build without the isa exports
            pass
        sdir = os.path.dirname(os.path.dirname(os.path.abspath(cppbox.path))) if cppbox.path else None
        libs['sharplib'] = dict(
            abi=int(lib.sharp_abi_version()),
            version=None,
            isa=isa,
            commit=_git(['rev-parse', 'HEAD'], sdir) if sdir else None,
        )
        gaps.append(
            'libs.sharplib.version: libsharp exports no version string; commit is the checkout it was built from'
        )
    except Exception as e:  # noqa: BLE001
        libs['sharplib'] = None
        gaps.append(f'libs.sharplib: not loaded ({e})')
    try:
        from field import rawcrop

        lib = rawcrop._crxfast()
        if lib is None:
            libs['crxfast'] = None
            gaps.append('libs.crxfast: not loaded (the RAW is decoded with rawpy)')
        else:
            cdir = os.path.dirname(os.path.dirname(os.path.abspath(rawcrop._crx['path'])))
            libs['crxfast'] = dict(
                abi=int(lib.crxfast_abi_version()),
                version=lib.crxfast_version().decode(),
                isa=lib.crxfast_isa().decode(),
                commit=_git(['rev-parse', 'HEAD'], cdir),
            )
    except Exception as e:  # noqa: BLE001
        libs['crxfast'] = None
        gaps.append(f'libs.crxfast: unreadable ({e})')
    try:
        import rawpy

        libs['rawpy'] = dict(version=rawpy.__version__, libraw='.'.join(map(str, rawpy.libraw_version)))
    except Exception:  # noqa: BLE001 - rawpy is optional
        libs['rawpy'] = None
    libs.update(
        numpy=np.__version__, python=sys.version.split()[0], platform=platform.platform(), box_backend=box_backend
    )
    return libs, gaps


def collect_env():
    """-> dict of every MAGPIE_* environment variable: the value for a flag or a number, "<path>" for a value that is a path"""
    out = {}
    for k, v in sorted(os.environ.items()):
        if not k.startswith('MAGPIE_'):
            continue
        is_path = '/' in v or '\\' in v or (len(v) > 1 and v[1] == ':')
        out[k] = '<path>' if is_path else v
    return out


def clean_settings(cfg):
    """the viewer's config (config.json) as settings for the manifest: scalars and short lists of scalars kept, a value that
    is a path or a key that names a folder or file replaced by "<path>" or left out, so no place on this computer travels"""
    out = {}
    for k, v in sorted((cfg or {}).items()):
        if PATH_KEY.search(k):
            continue
        if isinstance(v, str) and ('/' in v or '\\' in v):
            v = '<path>'
        if isinstance(v, (bool, int, float, str)) or v is None:
            out[k] = v
        elif isinstance(v, (list, tuple)) and len(v) <= 16 and all(isinstance(x, (bool, int, float, str)) for x in v):
            out[k] = ['<path>' if isinstance(x, str) and ('/' in x or '\\' in x) else x for x in v]
        elif isinstance(v, dict) and len(v) <= 32:
            out[k] = clean_settings(v)
    return out


# ---- the target ----


def tags_clean(tags):
    """the maker-note tags of the frame without the serial, owner and GPS ones"""
    return {k: v for k, v in (tags or {}).items() if not SECRET_TAGS.search(str(k))}


def af_points(tags, img_wh=None):
    """every AF point of the maker notes -> list of dict(i, x, y, w, h, box_jpeg, in_focus): the camera's own numbers (x, y: the
    centre relative to the AF image centre, y up; w, h: size, in AF image pixels) and the box in image px of the embedded
    JPEG (field/meta.py af_boxes), one entry per valid AF point; [] when there are none"""
    t = tags or {}
    try:
        n = int(t.get('ValidAFPoints') or 0)
    except (TypeError, ValueError):
        n = 0
    if not n:
        return []
    arr = lambda k: [int(x) for x in str(t.get(k, '')).split()][:n]
    try:
        from field import frame, meta

        boxes = meta.af_boxes(t, *(img_wh or (None, None)))
        try:
            inf = set(frame._in_focus_points(t))
        except Exception:  # noqa: BLE001 - tags without the in-focus list
            inf = set()
    except Exception:  # noqa: BLE001
        boxes, inf = [], set()
    ws, hs, xs, ys = (arr(k) for k in ('AFAreaWidths', 'AFAreaHeights', 'AFAreaXPositions', 'AFAreaYPositions'))
    out = []
    for i in range(min(n, len(ws), len(hs), len(xs), len(ys))):
        b = [round(float(v), 1) for v in boxes[i]] if i < len(boxes) else None
        out.append(dict(i=i, x=xs[i], y=ys[i], w=ws[i], h=hs[i], box_jpeg=b, in_focus=i in inf))
    return out


def _parse_box(s):
    """the first 'x0,y0,x1,y1' of a ';'-separated box text as four floats, or None"""
    for part in str(s or '').split(';'):
        try:
            v = [float(x) for x in part.split(',')]
        except ValueError:
            continue
        if len(v) == 4 and v[2] > v[0] and v[3] > v[1]:
            return v
    return None


def make_target(fr, row, subject, geom, tags, mode, src, sensor_box=True):
    """target.json of the frame -> (target dict, mask array or None, overlay dict, crop region or None, gaps).
    fr, row: the scored frame row and its stored row (af_mode, af_boxes, mbox). subject: None, or the selected subject the
    page scored (dict box, mask (the packed mask text), conf, cls, how, tracker, basis, zone_box, why). geom: dict(img (W, H),
    crop (left, top, w, h), sensor (W, H)) of the CR3, or None. tags: the maker-note tags. mode, src: the page's rating mode
    and subject source (kept as asked). Boxes are RAW sensor pixels (image px + the crop offset) when geom is given, and also
    kept in image px (box_jpeg). The overlay (boxes, segments) is what images/preview.jpg draws; the crop region is the target
    box in image px, for images/target_crop.png"""
    gaps = []
    img_wh = tuple(geom['img']) if geom and geom.get('img') else (fr.get('img_w'), fr.get('img_h'))
    off = (geom['crop'][0], geom['crop'][1]) if geom and geom.get('crop') else None
    if off is None:
        gaps.append('target.coords: no RAW crop geometry (not a CR3): boxes are image px of the embedded JPEG')
    to_sensor = lambda b: (
        None
        if b is None
        else (
            [round(b[0] + off[0], 1), round(b[1] + off[1], 1), round(b[2] + off[0], 1), round(b[3] + off[1], 1)]
            if off
            else [round(v, 1) for v in b]
        )
    )
    af_mode = fr.get('af_mode') or 'none'
    cam = (
        _parse_box(fr.get('af_boxes')) if af_mode == 'single' else _parse_box((row or {}).get('mbox') or fr.get('mbox'))
    )
    mask = None
    overlay = dict(boxes=[], segments=[])
    kind, box, srcname, mask_packed, mask_origin = 'none', None, 'none', None, None
    if subject and subject.get('mask'):
        from field import subject_cpu

        u = subject_cpu.unpack_mask(subject['mask'])
        if u is not None:
            x0, y0, x1, y1, m = u
            kind, box = 'mask', [float(v) for v in (subject.get('box') or (x0, y0, x1, y1))]
            mask, mask_packed, mask_origin = m, subject['mask'], [x0, y0]
            overlay['segments'] = subject_cpu.mask_outline(subject['mask'])
            srcname = {'fusion': 'subject_fusion', 'subject_score': 'subject_score'}.get(
                subject.get('basis'), 'tracked_mask'
            )
    elif subject and subject.get('box'):
        kind, box, srcname = 'box', [float(v) for v in subject['box']], 'tracked_box'
    elif af_mode == 'single' and cam:
        kind, box, srcname = 'box', cam, 'af_box'
    if kind == 'none':
        gaps.append('target: no target (the frame has no single AF box and no selected subject); no crop and no mask')
    zone = subject.get('zone_box') if subject else None
    target = dict(
        kind=kind,
        box=to_sensor(box),
        coords='RAW sensor pixels (x0, y0, x1, y1) of the full sensor mosaic, margins included; sensor px = image px of the embedded JPEG (unrotated) + crop offset (crop_left, crop_top)'
        if off
        else 'image px of the embedded JPEG, unrotated (no RAW crop geometry)',
        box_jpeg=None if box is None else [round(v, 1) for v in box],
        cam_box=to_sensor(cam),
        cam_box_jpeg=None if cam is None else [round(v, 1) for v in cam],
        zone_box=to_sensor(list(zone)) if zone else None,
        af_mode=af_mode,
        af_points=af_points(tags, img_wh if img_wh[0] else None),
        subject_source=srcname,
        mask_file='target_mask.png' if mask is not None else None,
        mask_origin_jpeg=mask_origin,
        mask_packed=mask_packed,
        subject=None if not subject else {k: subject.get(k) for k in ('conf', 'cls', 'how', 'tracker', 'basis', 'why')},
        view=dict(mode=mode, src=src),
        image_wh=list(img_wh) if img_wh[0] else None,
        crop=list(geom['crop']) if geom and geom.get('crop') else None,
        sensor_wh=list(geom['sensor']) if geom and geom.get('sensor') else None,
        crop_scale=LUMA_SCALE,
    )
    if box is not None:
        overlay['boxes'].append((box, (255, 220, 0), 'target'))
    if cam is not None and (kind != 'box' or cam != box):
        overlay['boxes'].append((cam, (0, 220, 255), 'camera AF'))
    for p in target['af_points']:
        if p['box_jpeg'] and p['box_jpeg'] != (cam and [round(v, 1) for v in cam]):
            overlay['boxes'].append((p['box_jpeg'], (0, 160, 255), ''))
    return target, mask, overlay, box, gaps


# ---- images ----


def mask_png(mask):
    """PNG bytes of a bool mask: 8-bit grey, 255 inside"""
    b = io.BytesIO()
    Image.fromarray((np.asarray(mask, bool) * 255).astype(np.uint8)).save(b, 'PNG', compress_level=6)
    return b.getvalue()


def target_crops(path, region):
    """-> (16-bit PNG bytes, 8-bit PNG bytes, gap or None): the RAW luma of region (x0, y0, x1, y1 image px, rounded and clipped
    to the RAW crop) from the pipeline's own decode (field/rawcrop.luma: black level, white balance, Malvar-He-Cutler demosaic,
    camera matrix, linear luma), 16-bit as luma * LUMA_SCALE clipped, and the 8-bit Scoring Tone of the same crop"""
    from field import rawcrop

    try:
        inf = rawcrop.info(path, measure=False)
        cw, chh = int(inf['crop'][2]), int(inf['crop'][3])
        x0, y0, x1, y1 = (int(round(v)) for v in region)
        x0, y0, x1, y1 = (
            max(rawcrop.PAD, x0),
            max(rawcrop.PAD, y0),
            min(cw - rawcrop.PAD, x1),
            min(chh - rawcrop.PAD, y1),
        )
        if x1 - x0 < 8 or y1 - y0 < 8:
            return None, None, 'images/target_crop*: the target region is too small or outside the RAW crop'
        y = rawcrop.luma(path, (x0, y0, x1, y1))
    except Exception as e:  # noqa: BLE001 - the RAW decode is not available or the region lies off the sensor
        return None, None, f'images/target_crop*: {type(e).__name__}: {e}'
    a16 = np.clip(np.rint(y * LUMA_SCALE), 0, LUMA_SCALE).astype('<u2')
    b16, b8 = io.BytesIO(), io.BytesIO()
    Image.fromarray(a16).save(b16, 'PNG', compress_level=6)
    Image.fromarray(rawcrop.tone_m(y)).save(b8, 'PNG', compress_level=6)
    return b16.getvalue(), b8.getvalue(), None


ROT = {
    '90 cw': Image.Transpose.ROTATE_270,
    '270 cw': Image.Transpose.ROTATE_90,
    '180': Image.Transpose.ROTATE_180,
}  # EXIF Orientation text -> upright turn


def preview_jpeg(jpg, overlay, orientation=None):
    """JPEG bytes (quality PREVIEW_QUALITY) of the viewer's full frame jpg with the overlay drawn: boxes (box, rgb, label) and
    mask outline segments, in image px, then turned upright by the frame's Orientation text as the page shows it"""
    im = Image.open(io.BytesIO(jpg)).convert('RGB')
    d = ImageDraw.Draw(im)
    w = max(3, im.width // 1200)
    for box, col, label in overlay.get('boxes') or []:
        d.rectangle([box[0], box[1], box[2], box[3]], outline=col, width=w if label else max(1, w // 2))
    for s in overlay.get('segments') or []:
        d.line([(s[0], s[1]), (s[2], s[3])], fill=(60, 255, 90), width=w)
    t = str(orientation or '').lower()
    for k, v in ROT.items():
        if k in t:
            im = im.transpose(v)
            break
    out = io.BytesIO()
    im.save(out, 'JPEG', quality=PREVIEW_QUALITY, subsampling=0)
    return out.getvalue()


# ---- the zip ----


def _prune(out_dir, keep=KEEP):
    """remove half-written packages and all but the newest keep packages of out_dir"""
    try:
        names = os.listdir(out_dir)
    except OSError:
        return
    for n in names:
        if n.startswith('magpie-debug-') and n.endswith('.part'):
            try:
                if time.time() - os.path.getmtime(os.path.join(out_dir, n)) > 3600:
                    os.remove(os.path.join(out_dir, n))
            except OSError:
                pass
    zips = sorted(
        (os.path.join(out_dir, n) for n in names if n.startswith('magpie-debug-') and n.endswith('.zip')),
        key=os.path.getmtime,
        reverse=True,
    )
    for p in zips[keep:]:
        try:
            os.remove(p)
        except OSError:
            pass


def _json_bytes(obj):
    return json.dumps(clean(obj), indent=1, sort_keys=False, ensure_ascii=False, allow_nan=False).encode('utf-8')


def build(
    path,
    out_dir,
    fr,
    row,
    subject,
    geom,
    tags,
    mode,
    src,
    readings,
    burst,
    settings,
    jpg,
    orientation,
    repo,
    extra_modules=None,
    gaps0=None,
    session_log=None,
):
    """build the debug package of the CR3 at path into out_dir -> dict(path, name, size, sha256, gaps, ms).
    fr, row, subject, geom, tags, mode, src: as make_target. readings: the dict written as readings/frame.json. burst: the
    dict written as readings/burst.json. settings: dict of the viewer settings (the caller's; config is cleaned here with
    clean_settings by the caller when it passes it). jpg: the JPEG bytes of the frame as the viewer shows it. orientation: the
    frame's Orientation text. repo: the viewer's repository folder (for git). extra_modules: name -> module for the version scan; gaps0: gaps the caller already found (kept first in manifest.gaps). session_log: the path of the viewer's current session log
    (field/sessionlog.py), stored as logs/session.jsonl; a log that cannot be read is a gap"""
    t0 = time.perf_counter()
    ms = {}
    gaps = list(gaps0 or [])
    os.makedirs(out_dir, exist_ok=True)
    target, mask, overlay, region, g = make_target(fr, row, subject, geom, tags, mode, src)
    gaps += g
    readings = dict(readings)  # the frame rows carry the body and lens serial numbers (fastmeta.KEYS): kept out
    for k in ('frame_row', 'frame_row_sj', 'cache_row'):
        if isinstance(readings.get(k), dict):
            readings[k] = tags_clean(readings[k])
    versions, g = collect_versions(extra_modules)
    gaps += g
    libs, g = collect_libs((settings or {}).get('box_backend'))
    gaps += g
    ms['describe'] = round(1e3 * (time.perf_counter() - t0), 1)
    t1 = time.perf_counter()
    crop16 = crop8 = None
    if region is not None:
        crop16, crop8, g = target_crops(path, region)
        if g:
            gaps.append(g)
    ms['crops'] = round(1e3 * (time.perf_counter() - t1), 1)
    t1 = time.perf_counter()
    try:
        prev = preview_jpeg(jpg, overlay, orientation) if jpg else None
    except Exception as e:  # noqa: BLE001 - an undecodable JPEG
        prev = None
        gaps.append(f'images/preview.jpg: {type(e).__name__}: {e}')
    if jpg is None:
        gaps.append('images/preview.jpg: the viewer has no JPEG of this frame')
    ms['preview'] = round(1e3 * (time.perf_counter() - t1), 1)
    t1 = time.perf_counter()
    st = os.stat(path)
    base = os.path.basename(path)
    tmp = os.path.join(out_dir, f'magpie-debug-{os.getpid()}-{int(time.time() * 1e3)}.part')
    sha = hashlib.sha256()
    with zipfile.ZipFile(tmp, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        zi = zipfile.ZipInfo('raw/' + base, date_time=time.gmtime(st.st_mtime)[:6])
        zi.compress_type = zipfile.ZIP_STORED
        with open(path, 'rb') as f, z.open(zi, 'w', force_zip64=st.st_size > 0x7FFFFFFF) as o:  # the CR3 is only read
            while True:
                b = f.read(CHUNK)
                if not b:
                    break
                sha.update(b)
                o.write(b)
        cr3_hex = sha.hexdigest()
        ms['raw_copy'] = round(1e3 * (time.perf_counter() - t1), 1)
        name = f'magpie-debug-{package_hash(cr3_hex, target, versions)}.zip'
        if os.path.getsize(path) != st.st_size:
            gaps.append('source: the file changed size while it was copied')
        git = git_state(repo)
        if git['commit'] is None:
            gaps.append('git: no commit (not a git checkout, or git is not installed)')
        manifest = dict(
            format=FORMAT,
            created=iso_utc(),
            source=dict(name=base, size=st.st_size, sha256=cr3_hex, mtime=iso_utc(st.st_mtime)),
            git=git,
            versions=versions,
            libs=libs,
            env=collect_env(),
            settings=settings or {},
            gaps=gaps,
        )
        z.writestr('manifest.json', _json_bytes(manifest))
        z.writestr('target.json', _json_bytes(target))
        if mask is not None:
            zi = zipfile.ZipInfo('target_mask.png', date_time=time.gmtime()[:6])
            zi.compress_type = zipfile.ZIP_STORED
            z.writestr(zi, mask_png(mask))
        z.writestr('readings/frame.json', _json_bytes(readings))
        z.writestr('readings/burst.json', _json_bytes(burst))
        for arc, data in (
            ('images/preview.jpg', prev),
            ('images/target_crop.png', crop16),
            ('images/target_crop_display.png', crop8),
        ):
            if data is not None:
                zi = zipfile.ZipInfo(arc, date_time=time.gmtime()[:6])
                zi.compress_type = zipfile.ZIP_STORED  # already compressed
                z.writestr(zi, data)
        if session_log:
            try:
                z.write(session_log, 'logs/session.jsonl')
            except OSError as e:
                gaps.append(f'logs/session.jsonl: {type(e).__name__}: {e}')
        z.writestr(
            'README.txt', README.format(format=FORMAT, raw=base, q=PREVIEW_QUALITY, scale=LUMA_SCALE).encode('utf-8')
        )
    final = os.path.join(out_dir, name)
    os.replace(tmp, final)
    os.utime(final, None)  # the newest package, so _prune keeps it
    _prune(out_dir)
    ms['total'] = round(1e3 * (time.perf_counter() - t0), 1)
    return dict(path=final, name=name, size=os.path.getsize(final), sha256=cr3_hex, gaps=gaps, ms=ms)
