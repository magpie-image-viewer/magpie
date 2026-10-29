# SPDX-License-Identifier: GPL-3.0-or-later
"""Grey crops of a CR3 frame made from the RAW sensor data instead of the embedded JPEG (the library view's RAW
decode, field/libview.py).

grey(path, R, ref) -> uint8 array: the luma of the RAW over the JPEG-pixel region R = (x0, y0, x1, y1), with the
grey levels of ref (the embedded JPEG's grey crop of the same region), so the C++ library's grey-level gates and
noise model read it on the same scale while the detail, and the grain, come from the sensor:

  1. the Bayer mosaic of R (plus 2 px for the demosaic), from the RAW's sensor crop: a JPEG pixel (x, y) is the
     sensor pixel (x + crop_left, y + crop_top), checked on park1 frames by correlation;
  2. black level subtracted, camera white balance applied, Malvar-He-Cutler demosaic (5 x 5 linear filters),
     the camera-to-sRGB matrix, linear luma Y = 0.299 R + 0.587 G + 0.114 B;
  3. a tone curve fitted on the frame itself: the median JPEG grey of 4 x 4 block means per block-mean luma bin
     (64 equal-count bins, made monotonic), so the curve is the camera's rendering of this region and not a
     generic gamma. Block means keep the grain out of the fit (a fit on single noisy pixels would flatten the
     curve), and the curve is then applied to the single pixels, so the grain and the fine detail stay the RAW's.

The lower-level calls:
  info(path) -> dict: iso; black (4 floats, per CFA plane R, G1, G2, B, where G1 is the green of the red rows);
      white; nbits (bits per sample of the coded RAW: crxfast's decoder field; with rawpy int(white_level).bit_length()); ph (2 x 2 colour index 0 R, 1 G, 2 B of the sensor pixel (x, y) at ph[y % 2, x % 2]); crop (left, top,
      width, height of the JPEG's area on the sensor); ob (x0, x1: columns of the left dark strip, measured by rawfeat.measure_frame on the first rows below the top margin,
      or None when the strip is narrower than rawfeat.OB_MIN_W); ob_note (why the measurement fell back to the tags, '' when it
      succeeded); ob_extra (edge: first lit column; tag_dev: measured minus tag black; black_cols: columns the black comes from);
      wb (camera white balance R, G, B, green = 1); rgb_cam (3 x 3, white-balanced camera RGB -> linear sRGB);
      sensor (width, height of the full sensor); backend ('crxfast' or 'rawpy').
  sensor(path, sx0, sy0, sx1, sy1) -> uint16 Bayer mosaic of the sensor window [sx0, sx1) x [sy0, sy1), in sensor
      coordinates (the full sensor, margins included).

Backends, first available:
  crxfast  the windowed CR3 decoder of the crxfast checkout, through ctypes (the library is found by
           field/paths.py crxfast_candidates(): MAGPIE_CANON_CRXFAST, else ../crxfast/build). It decodes only the
           sensor rows down to the bottom of the window, on several threads, with the same pixels as LibRaw
           (median 12 ms to open a frame and 35 ms to decode an AF box region on a Zen 5 with 8 threads); the
           open files of the last few frames are kept.
  rawpy    LibRaw: unpacks the whole frame (grey() of a new frame takes a median 370 ms, against 59 ms with
           crxfast) and keeps the last frame, so the box and subject views of one frame decode it once. Also used
           for a file crxfast cannot read.
The pixels and the white balance, colour matrix, crop and white level are the same from both. The black level in info()
comes from the measured dark strip with both backends, so the two agree (rawfeat.measure_frame, lazily on the first info() or
luma(); rawgate.features instead calls info(measure=False) and rawfeat.measure_rows on its own read, at no extra decode); the tag black
(crxfast: Canon ChannelBlackLevel; LibRaw: the mean of its optical-black strip) is only the fallback, with a logged reason.
Before that change the tags differed: On 765 R5 II frames the two agree on 701
and differ by 1 DN in one or two channels on 64 (8 %); there grey() differs by at most 1 grey level on at most
0.5 % of the pixels, and the library's p_sharp by at most 0.010 (level unchanged on all 765).
"""

import ctypes as C
import logging
import os
import threading
from collections import OrderedDict

import numpy as np

from field import cppbox, cpus, imgapi, native, paths

log = logging.getLogger(__name__)

try:
    import rawpy
except ImportError:  # optional: the switch then says why it cannot decode
    rawpy = None

PAD = 2  # demosaic margin (the Malvar-He-Cutler filters are 5 x 5)
BINS = 64  # tone-curve bins
BLOCK = 4  # block size of the tone-curve fit
THREADS = min(8, cpus.usable())  # crxfast threads per window decode
KEEP = 4  # open crxfast frames kept (a rawpy frame, a whole mosaic, is kept alone)
CRX_ABI = 2  # crxfast_abi_version() this binding is written for
PRUNE_HF = 0x80  # crxfast plane_mask flag: skip Level 0 high-frequency subbands (bands 7, 8, 9) for ~3x faster decode
CRX_SHRINK_PARAMS_V = 1  # CRXFAST_SHRINK_PARAMS_VERSION of crxfast.h
SHRINK_MARGIN = 16  # sensor px decoded around a region that is shrunk, so the transform's edge effect stays outside it


# the shipped strength of the RAW Box shrink (the Wiener gain): the Fusion Score (merged11) is fitted on it
SHRINK_K = 1.0


def _shrink_strength():
    """the strength k of the RAW Box shrink from MAGPIE_RAW_BOX_SHRINK: unset or empty is SHRINK_K (on, as shipped); 0 is
    off (the pruned decode); another positive number is that k (a study switch). Any value other than SHRINK_K puts the RAW
    Box on another scale than the Fusion Score was fitted on; rawgate.GATE_V and af_field.CACHE_V then carry a suffix
    (shrink_tag), so such rows never mix with the shipped ones. Not a number: SHRINK_K"""
    v = os.environ.get('MAGPIE_RAW_BOX_SHRINK', '').strip()
    try:
        k = float(v) if v else SHRINK_K
    except ValueError:
        return SHRINK_K
    return k if 0 <= k < float('inf') else SHRINK_K


# RAW Box shrink: k > 0 = shrink of the finest wavelet level (SHRINK_K by default); 0 = the pruned decode (study switch)
BOX_SHRINK = _shrink_strength()


def shrink_tag():
    """'' for the shipped RAW Box shrink (BOX_SHRINK == SHRINK_K), else '+k<k>' (k 0: the pruned decode): the suffix of
    rawgate.GATE_V and af_field.CACHE_V"""
    return '' if BOX_SHRINK == SHRINK_K else f'+k{BOX_SHRINK:g}'


class Unavailable(Exception):
    """the RAW crop cannot be made; str() says why"""


class _CrxFail(Exception):
    """crxfast cannot read this file; rawpy may"""


# ---- the crxfast library (crxfast, include/crxfast.h) ----


class _CrxInfo(C.Structure):
    """crxfast_info of crxfast.h: the field order and types must match"""

    _fields_ = [
        ('raw_width', C.c_int),
        ('raw_height', C.c_int),
        ('plane_width', C.c_int),
        ('plane_height', C.c_int),
        ('cleft', C.c_int),
        ('ctop', C.c_int),
        ('cwidth', C.c_int),
        ('cheight', C.c_int),
        ('left_margin', C.c_int),
        ('top_margin', C.c_int),
        ('width', C.c_int),
        ('height', C.c_int),
        ('nbits', C.c_int),
        ('maximum', C.c_int),
        ('cfa_layout', C.c_int),
        ('filters', C.c_uint),
        ('black', C.c_int),
        ('cblack', C.c_int * 4),
        ('canon_black', C.c_int * 4),
        ('canon_white', C.c_int),
        ('cam_mul', C.c_float * 4),
        ('pre_mul', C.c_float * 4),
        ('rgb_cam', (C.c_float * 4) * 3),
        ('cam_xyz', (C.c_float * 3) * 4),
        ('levels', C.c_int),
        ('nplanes', C.c_int),
        ('iso', C.c_int),
        ('shutter', C.c_float),
        ('aperture', C.c_float),
        ('focal_len', C.c_float),
        ('cr3_version', C.c_int),
        ('enc_type', C.c_int),
        ('tiles_x', C.c_int),
        ('tiles_y', C.c_int),
    ]


class _CrxShrinkParams(C.Structure):
    """crxfast_shrink_params of crxfast.h: the field order and types must match"""

    _fields_ = [
        ('version', C.c_int32),
        ('cfa_layout', C.c_int32),
        ('origin_x', C.c_int32),
        ('origin_y', C.c_int32),
        ('threads', C.c_int32),
        ('reserved', C.c_int32),
        ('black', C.c_float * 4),
        ('read_var', C.c_float * 4),
        ('slope', C.c_float),
        ('strength', C.c_float),
    ]


# colour index (0 R, 1 G, 2 B) of the 2 x 2 sensor phases per CRX cfa_layout (planes R, G1, G2, B)
_CRX_PH = {0: ((0, 1), (1, 2)), 1: ((1, 0), (2, 1)), 2: ((1, 2), (0, 1)), 3: ((2, 1), (1, 0))}

_crx = dict(tried=False, lib=None, path=None, why='', shrink=False, edge=False)
_crx_lock = threading.Lock()


def _crxfast():
    """the loaded crxfast library, or None (the first call decides, for the life of the process)"""
    with _crx_lock:
        if _crx['tried']:
            return _crx['lib']
        _crx['tried'] = True
        try:
            cands = paths.crxfast_candidates()
        except ValueError as e:  # MAGPIE_CANON_CRXFAST=0
            _crx['why'] = str(e)
            return None
        errs = []
        for p in cands:
            if not p.is_file():
                continue
            try:
                lib = C.CDLL(str(p))
                lib.crxfast_abi_version.restype = C.c_int
                abi = lib.crxfast_abi_version()
            except (OSError, AttributeError) as e:
                errs.append(f'{p}: {e}')
                continue
            if abi != CRX_ABI:
                errs.append(f'{p}: crxfast ABI {abi}, this viewer needs ABI {CRX_ABI}; rebuild crxfast')
                continue
            try:
                imgapi.check_struct(lib, 'crxfast', 1, _CrxInfo)  # CRXFAST_STRUCT_INFO
            except imgapi.ImgError as e:
                errs.append(f'{p}: {e}; rebuild crxfast')
                continue
            if hasattr(lib, 'crxfast_check_cpu'):  # a build for a newer ISA than this CPU: its message, not a SIGILL
                lib.crxfast_last_error.restype = C.c_char_p
                lib.crxfast_check_cpu.restype = C.c_int32
                if lib.crxfast_check_cpu() < 0:
                    msg = (lib.crxfast_last_error() or b'').decode(errors='replace')
                    log.warning('crxfast %s unusable: %s', p, msg)
                    errs.append(f'{p}: {msg}')
                    continue
            lib.crxfast_open.argtypes = [C.c_char_p, C.POINTER(C.c_void_p)]
            lib.crxfast_close.restype = None
            lib.crxfast_close.argtypes = [C.c_void_p]
            lib.crxfast_get_info.argtypes = [C.c_void_p, C.POINTER(_CrxInfo)]
            lib.crxfast_decode_window.argtypes = [
                C.c_void_p,
                C.POINTER(imgapi.IcBox),
                C.c_int32,
                C.c_int32,
                C.c_int32,
                C.POINTER(imgapi.IcImage),
            ]
            for name in ('crxfast_last_error', 'crxfast_version', 'crxfast_isa'):
                getattr(lib, name).restype = C.c_char_p
            shrink = hasattr(lib, 'crxfast_shrink_hf')  # an older build of ABI 2 has no shrink export
            if shrink:
                try:
                    imgapi.check_struct(lib, 'crxfast', 4, _CrxShrinkParams)  # CRXFAST_STRUCT_SHRINK_PARAMS
                    lib.crxfast_shrink_hf.restype = C.c_int32
                    lib.crxfast_shrink_hf.argtypes = [
                        C.POINTER(imgapi.IcImage),
                        C.POINTER(_CrxShrinkParams),
                        C.POINTER(imgapi.IcImage),
                    ]
                except imgapi.ImgError as e:
                    log.warning('crxfast shrink export unusable (%s); the RAW Box keeps the pruned decode', e)
                    shrink = False
            edge = hasattr(
                lib, 'crxfast_edge_marker'
            )  # an older build of ABI 2 has none: edge_marker reads two windows
            if edge:
                lib.crxfast_edge_marker.restype = C.c_int32
                lib.crxfast_edge_marker.argtypes = [
                    C.c_void_p,
                    C.c_int32,
                    C.POINTER(C.c_float),
                    C.POINTER(C.c_float),
                    C.POINTER(C.c_float),
                ]
            _crx.update(lib=lib, path=str(p), shrink=shrink, edge=edge)
            return lib
        _crx['why'] = (
            '; '.join(errs)
            if errs
            else 'crxfast library not found ('
            + ', '.join(map(str, cands))
            + '; build crxfast or set MAGPIE_CANON_CRXFAST)'
        )
        return None


def _crx_err(lib):
    return (lib.crxfast_last_error() or b'').decode(errors='replace')


def available():
    """(ok, message): whether a RAW backend loads, and which one"""
    lib = _crxfast()
    if lib is not None:
        return True, (
            f'{lib.crxfast_version().decode()} ({lib.crxfast_isa().decode()}, {THREADS} threads) from {_crx["path"]}'
        )
    if rawpy is None:
        return (
            False,
            f'the RAW decode needs the crxfast library or the rawpy package (pip install rawpy); {_crx["why"]}',
        )
    return True, (f'rawpy {rawpy.__version__} (LibRaw {".".join(map(str, rawpy.libraw_version))}); {_crx["why"]}')


XYZ_RGB = np.array(
    [[0.412453, 0.357580, 0.180423], [0.212671, 0.715160, 0.072169], [0.019334, 0.119193, 0.950227]]
)  # linear sRGB (D65) -> XYZ


def _rgb_cam(cam_xyz):
    """camera RGB (white balanced) -> linear sRGB, from the camera's XYZ -> camera matrix, as LibRaw builds it
    (rows of camera <- sRGB normalised to 1, so white stays white); identity when the matrix is missing"""
    cam_rgb = cam_xyz @ XYZ_RGB
    s = cam_rgb.sum(1, keepdims=True)
    if not np.all(np.abs(s) > 1e-6):
        return np.eye(3, dtype=np.float32)
    return np.linalg.inv(cam_rgb / s).astype(np.float32)


def _measure_ob(read, path, lm, tm, raw_h, ph, tag):
    """(ob, black, note, extra) of a frame, see rawfeat.measure_frame; read(sx0, sy0, sx1, sy1) gives the mosaic"""
    from field import rawfeat

    return rawfeat.measure_frame(read, path, lm, tm, raw_h, ph, tag)


def _meta(
    backend, iso, black, white, ph, crop, left_margin, wb, cam_xyz, size, ob=None, note='', extra=None, nbits=None
):
    """the frame metadata both backends share. black: 4 values in LibRaw colour order R, G, B, G2 (the luma
    formula indexes it by colour 0..2); wb: 4 camera multipliers; ob, note, extra: _measure_ob; nbits: bits per sample of the coded RAW
    (None when unknown)"""
    wb = np.asarray(wb, np.float32)
    if not np.all(wb[:3] > 0):
        wb = np.array([2.0, 1.0, 1.5, 1.0], np.float32)
    return dict(
        backend=backend,
        iso=iso,
        black=np.asarray(black, np.float32),
        white=float(white),
        nbits=None if nbits is None else int(nbits),
        ph=ph,
        crop=tuple(int(v) for v in crop),
        ob=ob,
        ob_note=note,
        ob_extra=extra or {},
        wb=wb[:3] / wb[1],
        rgb_cam=_rgb_cam(np.asarray(cam_xyz, np.float64)[:3]),
        size=tuple(int(v) for v in size),
    )


def _measure(f):
    """measure the dark strip and the black level of frame f once (rawfeat.measure_frame, on the rows below the top
    margin) and put them into f.meta; callers that have their own read of the margin rows use rawfeat.measure_rows"""
    with _lock_measure:
        if not f.measured:
            ob, black, note, extra = _measure_ob(f.window, f.path, f.lm, f.tm, f.raw_h, f.meta['ph'], f.tag)
            f.meta.update(
                ob=ob,
                black=np.asarray(black, np.float32),
                ob_note=note,
                ob_extra=dict(extra, tag_black=list(f.tag), margins=(f.tm, f.lm)),
            )
            f.measured = True
    return f.meta


_lock_measure = threading.RLock()


class _CrxFrame:
    """an open crxfast handle and its metadata; the handle closes when the last user lets go of the frame"""

    def __init__(self, lib, path):
        self.lib, self.h = lib, None
        hp = C.c_void_p()
        if lib.crxfast_open(os.fsencode(path), C.byref(hp)):
            raise _CrxFail(_crx_err(lib))
        self.h = h = hp.value
        i = _CrxInfo()
        if lib.crxfast_get_info(h, C.byref(i)):
            raise _CrxFail(_crx_err(lib))
        if i.nplanes != 4 or i.tiles_x * i.tiles_y != 1 or i.cfa_layout not in _CRX_PH:
            raise _CrxFail(f'unsupported CRX layout ({i.nplanes} planes, {i.tiles_x} x {i.tiles_y} tiles)')
        if not i.cwidth or not i.cheight:
            raise Unavailable('the RAW has no sensor crop for the JPEG (not an R5 II CR3?)')
        self.dec = threading.Lock()
        ph = np.array(_CRX_PH[i.cfa_layout], np.int8)
        self.path, self.lm, self.tm, self.raw_h, self.tag = (
            path,
            i.left_margin,
            i.top_margin,
            i.raw_height,
            list(i.canon_black),
        )
        self.meta = _meta(
            'crxfast',
            i.iso,
            self.tag,
            i.maximum,
            ph,
            (i.cleft, i.ctop, i.cwidth, i.cheight),
            i.left_margin,
            list(i.cam_mul),
            [list(r) for r in i.cam_xyz],
            (i.raw_width, i.raw_height),
            None,
            'not measured yet',
            dict(tag_black=self.tag, margins=(self.tm, self.lm)),
            nbits=i.nbits,
        )
        self.measured = False

    def window(self, sx0, sy0, sx1, sy1, plane_mask=15):
        ex0, ey0, ex1, ey1 = sx0 & ~1, sy0 & ~1, (sx1 + 1) & ~1, (sy1 + 1) & ~1  # the decoder wants even edges
        out = np.empty((ey1 - ey0, ex1 - ex0), np.uint16)
        with self.dec:  # one decode per handle at a time
            im, _ = imgapi.view(out, imgapi.IC_CFA_RGGB)
            r = self.lib.crxfast_decode_window(
                self.h, C.byref(imgapi.box(ex0, ey0, ex1, ey1)), plane_mask, THREADS, 0, C.byref(im)
            )
            if r:
                raise _CrxFail(_crx_err(self.lib))
        return out[sy0 - ey0 : sy1 - ey0, sx0 - ex0 : sx1 - ex0]

    def __del__(self):
        if self.h:
            self.lib.crxfast_close(self.h)
            self.h = None


class _RawpyFrame:
    """the whole unpacked mosaic (rawpy) and its metadata"""

    def __init__(self, path):
        if rawpy is None:
            raise Unavailable('the RAW decode needs the crxfast library or the rawpy package (pip install rawpy)')
        try:
            with rawpy.imread(path) as r:
                s = r.sizes
                self.raw = r.raw_image.copy()
                pat = np.asarray(r.raw_pattern)
                desc = r.color_desc.decode()
                black = np.asarray(r.black_level_per_channel, np.float32)
                wb = np.asarray(r.camera_whitebalance, np.float32)
                cam_xyz = np.asarray(r.rgb_xyz_matrix, np.float64)
                white = float(r.white_level)
                other = getattr(r, 'other', None)
                iso = int(round(other.iso_speed)) if other is not None and other.iso_speed else None
        except Exception as e:  # rawpy raises its own LibRaw error types
            raise Unavailable(f'the RAW could not be decoded ({type(e).__name__}: {e})')
        if not s.crop_width or not s.crop_height:
            raise Unavailable('the RAW has no sensor crop for the JPEG (not an R5 II CR3?)')
        # colour of each 2 x 2 phase: raw_pattern is given from the visible area's origin
        ph = np.empty((2, 2), np.int8)
        for y in range(2):
            for x in range(2):
                ph[(y + s.top_margin) % 2, (x + s.left_margin) % 2] = (
                    'RGBG'.index(desc[pat[y, x]]) if desc[pat[y, x]] in 'RGB' else -1
                )
        if sorted(ph.ravel().tolist()) != [0, 1, 1, 2]:
            raise Unavailable(f'unexpected colour filter pattern {desc} {pat.tolist()}')
        self.path, self.lm, self.tm, self.raw_h, self.tag = (
            path,
            s.left_margin,
            s.top_margin,
            s.raw_height,
            black.tolist(),
        )
        self.meta = _meta(
            'rawpy',
            iso,
            black,
            white,
            ph,
            (s.crop_left_margin, s.crop_top_margin, s.crop_width, s.crop_height),
            s.left_margin,
            wb,
            cam_xyz,
            (s.raw_width, s.raw_height),
            None,
            'not measured yet',
            dict(tag_black=self.tag, margins=(self.tm, self.lm)),
            nbits=int(white).bit_length(),
        )
        self.measured = False

    def window(self, sx0, sy0, sx1, sy1, plane_mask=15):
        """the window of the full mosaic; plane_mask is accepted for the crxfast frame's call and ignored (rawpy decodes everything)"""
        return self.raw[sy0:sy1, sx0:sx1]


_lock = threading.Lock()
_frames = OrderedDict()  # key (path, mtime_ns, size) -> _CrxFrame or _RawpyFrame, most recent last


def _frame(path, no_crx=False):
    """the open frame of path (cached): crxfast when the library loads and reads the file, else rawpy"""
    st = os.stat(path)
    key = (path, st.st_mtime_ns, st.st_size)
    with _lock:
        f = _frames.get(key)
        if f is not None and not (no_crx and isinstance(f, _CrxFrame)):
            _frames.move_to_end(key)
            return f
        f, why = None, ''
        lib = None if no_crx else _crxfast()
        if lib is not None:
            try:
                f = _CrxFrame(lib, path)
            except _CrxFail as e:
                why = f'crxfast: {e}; '
        if f is None:
            try:
                f = _RawpyFrame(path)
            except Unavailable as e:
                raise Unavailable(f'{why}{e}')
            for k in [k for k, v in _frames.items() if isinstance(v, _RawpyFrame)]:
                del _frames[k]  # one whole mosaic in memory is enough
        _frames[key] = f
        _frames.move_to_end(key)
        while len(_frames) > KEEP:
            _frames.popitem(last=False)
        return f


def info(path, measure=True):
    """the frame's metadata (see the module docstring). measure=False leaves the dark strip unmeasured (ob None, ob_note
    'not measured yet', black the decoder's tag): for a caller that reads the margin rows itself and measures them
    with rawfeat.measure_rows, which costs no extra decode."""
    f = _frame(path)
    m = _measure(f) if measure else f.meta
    b = m['black']
    return dict(
        iso=m['iso'],
        black=(float(b[0]), float(b[1]), float(b[3]), float(b[2])),
        white=m['white'],
        nbits=m['nbits'],
        ph=m['ph'].copy(),
        crop=m['crop'],
        ob=m['ob'],
        ob_note=m['ob_note'],
        ob_extra=dict(m['ob_extra']),
        wb=m['wb'].copy(),
        rgb_cam=m['rgb_cam'].copy(),
        sensor=m['size'],
        backend=m['backend'],
    )


def _window(path, sx0, sy0, sx1, sy1, plane_mask=15):
    """(frame, mosaic window); the window may be a view into a cached array: do not write to it"""
    f = _frame(path)
    W, H = f.meta['size']
    if not (0 <= sx0 < sx1 <= W and 0 <= sy0 < sy1 <= H):
        raise Unavailable(f'the window {(sx0, sy0, sx1, sy1)} lies outside the sensor {W} x {H}')
    try:
        return f, f.window(sx0, sy0, sx1, sy1, plane_mask=plane_mask)
    except _CrxFail:
        f = _frame(path, no_crx=True)
        return f, f.window(sx0, sy0, sx1, sy1)  # full decode: the plane mask does not apply


def sensor(path, sx0, sy0, sx1, sy1, plane_mask=15):
    """uint16 Bayer mosaic of the sensor window [sx0, sx1) x [sy0, sy1) (sensor coordinates, margins included).
    plane_mask: crxfast plane_mask (default 15 = all 4 planes, full decode). OR with PRUNE_HF (0x80) to skip
    Level 0 high-frequency subbands for ~3x faster decode at the cost of attenuated fine-band energy."""
    f, w = _window(path, int(sx0), int(sy0), int(sx1), int(sy1), plane_mask=plane_mask)
    # a crxfast window is a fresh array of its own (no copy needed); a rawpy one is a view of the cached mosaic
    return w if isinstance(f, _CrxFrame) else np.array(w, np.uint16)


# Diagnostic readout-mode evidence only; field.readout decides whether it applies.
EDGE_COLS = 8  # last sensor columns read (px), CRXFAST_EDGE_COLS
EDGE_ROWS = 200  # rows 0 .. EDGE_ROWS of those columns (px), CRXFAST_EDGE_ROWS
EDGE_Q = 0.5  # the marker fires when q, the columns' median placed between black (0) and white (1), is above this


def edge_marker(path):
    """the readout edge marker of a CR3 frame: dict(q, fires, backend). q = (median of the last EDGE_COLS sensor columns
    over rows 0 .. EDGE_ROWS - black) / (white - black), black the median of the top optical-black strip (columns
    left margin + 8 .. width - 16, rows 2 .. max(top margin, 8) - 2), white the coded maximum; fires = q > EDGE_Q. The
    crxfast export crxfast_edge_marker computes it in one decode; a build without the export, and a file whose pixels
    crxfast cannot decode (the R8 RAW Burst roll files, CSI_*.CR3, go to rawpy), read the same two windows here with the
    same medians. Raises Unavailable when neither backend reads the file."""
    f = _frame(os.fspath(path))
    W, H = f.meta['size']
    if H < EDGE_ROWS or f.tm < 8 or f.lm + 8 >= W - 16 or f.tm - 2 > H:
        raise Unavailable('insufficient sensor margins for the readout edge measurement')
    if isinstance(f, _CrxFrame) and _crx['edge']:
        q, med, blk = C.c_float(), C.c_float(), C.c_float()
        with f.dec:
            r = f.lib.crxfast_edge_marker(f.h, THREADS, C.byref(q), C.byref(med), C.byref(blk))
        if not r:
            if not all(np.isfinite(v.value) for v in (q, med, blk)):
                raise Unavailable('non-finite native readout edge measurement')
            return dict(q=float(q.value), fires=bool(q.value > EDGE_Q), backend='crxfast')
        log.warning('native readout edge measurement failed (%s); retrying with rawpy', r)
        f = _frame(os.fspath(path), no_crx=True)

    def read(f):
        W = f.meta['size'][0]
        return f.window(W - EDGE_COLS, 0, W, EDGE_ROWS), f.window(f.lm + 8, 2, W - 16, max(f.tm, 8) - 2)

    try:
        e, ob = read(f)
    except _CrxFail:
        f = _frame(os.fspath(path), no_crx=True)
        e, ob = read(f)
    black, white = float(np.median(ob)), float(f.meta['white'])
    if not np.isfinite(black) or not np.isfinite(white) or white <= black:
        raise Unavailable('black level at or above the white level')
    q = (float(np.median(e)) - black) / (white - black)
    return dict(q=q, fires=bool(q > EDGE_Q), backend=f.meta['backend'])


def _conv(a, taps):
    """sum of w * a shifted by (dy, dx) over taps ((dy, dx, w), ...), on the interior (PAD cut off each side)"""
    h, w = a.shape[0] - 2 * PAD, a.shape[1] - 2 * PAD
    out = np.zeros((h, w), np.float32)
    for dy, dx, wt in taps:
        out += wt * a[PAD + dy : PAD + dy + h, PAD + dx : PAD + dx + w]
    return out


# Malvar, He, Cutler (2004), weights / 8. G at R or B; R at G in an R row (and B at G in a B row); R at G in a
# B row (and B at G in an R row); R at B (and B at R).
_P4 = ((-1, 0), (1, 0), (0, -1), (0, 1))
_P4D = ((-1, -1), (-1, 1), (1, -1), (1, 1))
_G_AT_RB = [(0, 0, 4 / 8)] + [(dy, dx, 2 / 8) for dy, dx in _P4] + [(2 * dy, 2 * dx, -1 / 8) for dy, dx in _P4]
_C_AT_G_ROW = [
    (0, 0, 5 / 8),
    (0, -1, 4 / 8),
    (0, 1, 4 / 8),
    (0, -2, -1 / 8),
    (0, 2, -1 / 8),
    (-2, 0, 0.5 / 8),
    (2, 0, 0.5 / 8),
] + [(dy, dx, -1 / 8) for dy, dx in _P4D]
_C_AT_G_COL = [(dx, dy, w) for dy, dx, w in _C_AT_G_ROW]
_C_AT_C = [(0, 0, 6 / 8)] + [(dy, dx, 2 / 8) for dy, dx in _P4D] + [(2 * dy, 2 * dx, -1.5 / 8) for dy, dx in _P4]


def _conv_ph(a, taps, py, px, h, w):
    """_conv on the sites (py + 2 i, px + 2 j) of the interior only: same float32 operations in the same tap order"""
    na, nb = len(range(py, h, 2)), len(range(px, w, 2))
    out = np.zeros((na, nb), np.float32)
    for dy, dx, wt in taps:
        y, x = PAD + dy + py, PAD + dx + px
        out += wt * a[y : y + 2 * na - 1 : 2, x : x + 2 * nb - 1 : 2]
    return out


def _demosaic(m, cfa):
    """Malvar-He-Cutler demosaic of the white-balanced mosaic m (h + 2 PAD, w + 2 PAD) with colour index cfa
    (0 R, 1 G, 2 B, same shape) -> (R, G, B) float32 arrays of the interior. Each filter runs only on the sites
    of the 2 x 2 phases that use it"""
    c = cfa[PAD:-PAD, PAD:-PAD]
    h, w = c.shape
    ri = np.any(cfa == 0, axis=1)[PAD:-PAD]  # rows that hold red
    R, G, B = (np.empty((h, w), np.float32) for _ in range(3))
    for py in range(min(2, h)):
        for px in range(min(2, w)):
            k = c[py, px]
            sl = (slice(py, None, 2), slice(px, None, 2))
            ctr = m[PAD:-PAD, PAD:-PAD][sl]
            if k == 1:
                G[sl] = ctr
                row = _conv_ph(m, _C_AT_G_ROW, py, px, h, w)
                col = _conv_ph(m, _C_AT_G_COL, py, px, h, w)
                R[sl], B[sl] = (row, col) if ri[py] else (col, row)
            else:
                G[sl] = _conv_ph(m, _G_AT_RB, py, px, h, w)
                cc = _conv_ph(m, _C_AT_C, py, px, h, w)
                R[sl], B[sl] = (ctr, cc) if k == 0 else (cc, ctr)
    return R, G, B


def demosaic(m, cfa):
    """_demosaic(m, cfa) through the compiled kernel (native.demosaic, the same float32 operations: bit-identical) when it
    is built and cfa is 2 x 2 periodic, else the numpy one. -> (R, G, B) float32 arrays of the interior"""
    if native.check() and m.shape[0] >= 5 and m.shape[1] >= 5:
        cw = cfa[:2, :2]
        if all((cfa[i::2, j::2] == cw[i, j]).all() for i in (0, 1) for j in (0, 1)):
            out = native.demosaic(m, cw)
            if out is not None:
                return out[0], out[1], out[2]
    return _demosaic(m, cfa)


def shrink_available():
    """True when the crxfast library exports the noise-model shrink (crxfast_shrink_hf)"""
    return _crxfast() is not None and bool(_crx['shrink'])


def shrink_box(R, crop, size):
    """the sensor window (X0, Y0, X1, Y1) that the shrunk grey of the JPEG-pixel region R reads: R plus the demosaic pad and
    SHRINK_MARGIN, clipped to the sensor, origin on a multiple of 4 (an even plane index for the 5/3 pairs). crop:
    info()['crop']; size: info()['sensor']"""
    cl, ct = crop[0], crop[1]
    W, H = size
    m = PAD + SHRINK_MARGIN
    return (
        max(0, R[0] + cl - m) & ~3,
        max(0, R[1] + ct - m) & ~3,
        min(W & ~1, (R[2] + cl + m + 1) & ~1),
        min(H & ~1, (R[3] + ct + m + 1) & ~1),
    )


def _cfa_layout(ph):
    """crxfast's cfa_layout of the 2 x 2 colour index ph (the key of _CRX_PH)"""
    for k, v in _CRX_PH.items():
        if np.array_equal(np.asarray(v), np.asarray(ph)):
            return k
    raise Unavailable('the CFA phase is not one of crxfast\'s layouts')


def shrink_mosaic(mosaic, origin, ph, black, read_var, slope, strength, threads=None):
    """the mosaic with the finest wavelet level of every CRX plane shrunk by the noise model (crxfast_shrink_hf): a new
    uint16 array. mosaic: the full decode of a window whose pixel (0, 0) is the sensor pixel origin (x, y); ph: info()['ph'];
    black, read_var: the 4 black levels and Dark Strip read variances in plane order R, G1, G2, B; slope: the frame's
    shot-noise slope a; strength: k. Raises Unavailable when the library has no shrink"""
    lib = _crxfast()
    if lib is None or not _crx['shrink']:
        raise Unavailable('this crxfast build has no crxfast_shrink_hf')
    src = np.ascontiguousarray(mosaic, np.uint16)
    out = np.empty_like(src)
    p = _CrxShrinkParams()
    p.version, p.cfa_layout = CRX_SHRINK_PARAMS_V, _cfa_layout(ph)
    p.origin_x, p.origin_y, p.threads = int(origin[0]), int(origin[1]), THREADS if threads is None else int(threads)
    p.black[:] = [float(v) for v in black]
    p.read_var[:] = [float(v) for v in read_var]
    p.slope, p.strength = float(slope), float(strength)
    im_in, _ = imgapi.view(src, imgapi.IC_CFA_RGGB)
    im_out, _ = imgapi.view(out, imgapi.IC_CFA_RGGB)
    imgapi.check(
        lib, 'crxfast', lib.crxfast_shrink_hf(C.byref(im_in), C.byref(p), C.byref(im_out)), 'crxfast_shrink_hf'
    )
    return out


def luma(path, R, plane_mask=15, black=None, mosaic=None):
    """linear luma (float32, about 0..1) of the RAW over the JPEG-pixel region R = (x0, y0, x1, y1). plane_mask: the
    crxfast plane mask (15: full decode; 15 | PRUNE_HF: the pruned decode, about 3 x faster, used by box_grey). black:
    the frame's four black levels in info() order (R, G1, G2, B) when the caller measured them on its own read of the
    margin rows (rawfeat.measure_rows); None: the dark strip is measured here (one more decode of the margin rows).
    mosaic: (array, (X0, Y0)), a mosaic the caller already decoded (and perhaps shrunk) that covers the region and its
    pad, its pixel (0, 0) being the sensor pixel (X0, Y0); no decode is made then"""
    f0 = _frame(path)
    m0 = f0.meta if black is not None else _measure(f0)
    cl, ct, cw, chh = m0['crop']
    x0, y0, x1, y1 = R
    if not (0 <= x0 < x1 <= cw and 0 <= y0 < y1 <= chh):
        raise Unavailable(f'the region {R} lies outside the RAW crop {cw} x {chh}')
    sx0, sy0, sx1, sy1 = x0 + cl - PAD, y0 + ct - PAD, x1 + cl + PAD, y1 + ct + PAD
    W, H = m0['size']
    if sx0 < 0 or sy0 < 0 or sx1 > W or sy1 > H:
        raise Unavailable('the region reaches the edge of the sensor data')
    if mosaic is not None:
        arr, (X0, Y0) = mosaic
        if X0 > sx0 or Y0 > sy0 or X0 + arr.shape[1] < sx1 or Y0 + arr.shape[0] < sy1:
            raise Unavailable('the given mosaic does not cover the region')
        f, win = f0, arr[sy0 - Y0 : sy1 - Y0, sx0 - X0 : sx1 - X0]
    else:
        f, win = _window(path, sx0, sy0, sx1, sy1, plane_mask=plane_mask)
    meta = f.meta if black is not None else _measure(f)  # the backend that decoded the window
    bl = meta['black'] if black is None else np.array([black[0], black[1], black[3], black[2]], np.float32)
    cw = np.asarray(meta['ph'])[
        np.arange(sy0, sy0 + 2)[:, None] % 2, np.arange(sx0, sx0 + 2)[None, :] % 2
    ]  # colour index by window parity
    bk = bl[:3]  # per-colour black (the two greens share one here)
    gain = (meta['wb'] / (meta['white'] - bl.mean())).astype(np.float32)
    wy = np.array([0.299, 0.587, 0.114], np.float32) @ meta['rgb_cam']  # luma weights of camera RGB via sRGB
    if native.check():
        y = native.luma(win, cw, bk, gain, wy)
        if y is not None:
            return y
    return _luma_np(win, cw, bk, gain, wy)


def _luma_np(win, cw, bk, gain, wy):
    """the numpy luma of the uint16 window win (h + 2 PAD, w + 2 PAD): black subtract, clamp and gain per colour,
    demosaic, luma weights. cw: 2 x 2 colour index by window parity; bk, gain: float32 per colour; wy: luma weights"""
    ys, xs = np.arange(win.shape[0]) % 2, np.arange(win.shape[1]) % 2
    cfa = cw[ys[:, None], xs[None, :]]
    m = win.astype(np.float32)
    m = np.maximum(m - bk[cfa], 0) * gain[cfa]
    r, g, b = _demosaic(m, cfa)
    return wy[0] * r + wy[1] * g + wy[2] * b


def tone_curve(y, ref):
    """monotonic (xp, fp) mapping linear luma y onto the grey levels of ref (same shape), fitted on BLOCK x BLOCK
    block means per equal-count luma bin"""
    h, w = (y.shape[0] // BLOCK) * BLOCK, (y.shape[1] // BLOCK) * BLOCK
    if h == 0 or w == 0:
        raise Unavailable('the region is too small for the tone fit')
    yb = y[:h, :w].reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK).mean((1, 3)).ravel()
    jb = ref[:h, :w].astype(np.float32).reshape(h // BLOCK, BLOCK, w // BLOCK, BLOCK).mean((1, 3)).ravel()
    o = np.argsort(yb, kind='stable')
    yb, jb = yb[o], jb[o]
    n = len(yb)
    k = max(1, min(BINS, n // 8))
    edges = np.linspace(0, n, k + 1).astype(int)
    xp = np.array([np.median(yb[a:b]) for a, b in zip(edges[:-1], edges[1:])], np.float64)
    fp = np.array([np.median(jb[a:b]) for a, b in zip(edges[:-1], edges[1:])], np.float64)
    fp = np.maximum.accumulate(fp)
    xp = np.maximum.accumulate(xp) + np.arange(k) * 1e-9  # strictly increasing for np.interp
    return xp, fp


def grey(path, R, ref):
    """uint8 grey crop of the RAW over the JPEG-pixel region R, on the grey scale of ref (the JPEG's grey crop of
    R, same shape)"""
    y = luma(path, R)
    if y.shape != ref.shape:
        raise Unavailable(f'the RAW crop is {y.shape}, the JPEG crop {ref.shape}')
    xp, fp = tone_curve(y, ref)
    return np.clip(np.rint(np.interp(y, xp, fp)), 0, 255).astype(np.uint8)


TONE_MID = 0.18  # linear luma the median of the window is moved to before the sRGB gamma (tone_m)
TONE_TOP = 0.98  # display only: linear luma the 99.9th percentile of the window may reach at most after the gain (tone_m cap=True)
TONE_TOP_Q = 99.9  # display only: percentile of the window the TONE_TOP cap reads


native_tone = (
    True  # tone_m runs in libsharp when it has sharp_tone_m (table gamma: one level off on rounding-boundary pixels)
)


def tone_m(y, cap=False, with_gain=False):
    """uint8 grey of linear luma y without any JPEG: a gain that puts the median of y at TONE_MID, then the sRGB
    gamma, rounded to 0..255 (the Scoring Tone, variant M of the raw-first spike). The gain is per window, so the
    grey scale of a frame does not depend on its exposure. cap (display only, the Library View image): the gain is also
    capped so that the TONE_TOP_Q percentile of the window lands at TONE_TOP at most, so a bright subject in a dark box
    does not clip to 255; the scoring grey (cap False) is unchanged. with_gain: (grey, gain) instead of the grey, gain the
    linear factor applied to y before the gamma (noise_range_floor reads it)"""
    r = cppbox.tone_m(y, TONE_MID, cap, TONE_TOP, TONE_TOP_Q, with_gain=with_gain) if native_tone else None
    if r is not None:
        return r
    # in place, one float32 buffer per branch: the same values as clip / where / power / rint / clip in float32
    gain = TONE_MID / max(float(np.median(y)), 1e-6)
    if cap:
        gain = min(gain, TONE_TOP / max(float(np.percentile(y, TONE_TOP_Q)), 1e-6))
    v = y * gain
    np.maximum(v, 0.0, out=v)
    np.minimum(v, 1.0, out=v)
    lin = v <= 0.0031308
    g = np.power(v, 1 / 2.4)
    g *= 1.055
    g -= 0.055
    v *= 12.92
    np.copyto(g, v, where=lin)
    g *= 255
    np.rint(g, out=g)
    np.maximum(g, 0, out=g)
    np.minimum(g, 255, out=g)
    return (g.astype(np.uint8), gain) if with_gain else g.astype(np.uint8)


NOTCH_SD = 0.04  # cycles / px: sd of the Gaussian notches at the Bayer frequencies (bayer_notch)
NOTCH_PAD = 32  # px of mirror padding around the window for the notch FFT (the notch rings over about 3 / (2 pi NOTCH_SD) = 12 px)
_NOTCH_GAIN = OrderedDict()  # (rows, cols) -> notch gain on the rfft2 grid


def _notch_gain(h, w):
    """float32 gain on the rfft2 grid of an h x w array: the product over the Bayer frequencies (0.5, 0), (0, 0.5), (0.5, 0.5)
    of 1 - exp(-d^2 / (2 NOTCH_SD^2)), d the distance of (|fx|, |fy|) from the frequency; cached by shape"""
    g = _NOTCH_GAIN.get((h, w))
    if g is None:
        fy = np.abs(np.fft.fftfreq(h))[:, None]
        fx = np.fft.rfftfreq(w)[None, :]
        g = np.ones((h, w // 2 + 1), np.float64)
        for cx, cy in ((0.5, 0.0), (0.0, 0.5), (0.5, 0.5)):
            g *= 1 - np.exp(-0.5 * ((fx - cx) ** 2 + (fy - cy) ** 2) / NOTCH_SD**2)
        g = g.astype(np.float32)
        _NOTCH_GAIN[(h, w)] = g
        while len(_NOTCH_GAIN) > 16:
            _NOTCH_GAIN.popitem(last=False)
    return g


def bayer_notch(y):
    """float32 copy of the linear luma y (2-D) with Gaussian notches (sd NOTCH_SD cycles / px) at the Bayer carriers
    (+-0.5, 0), (0, +-0.5) and (+-0.5, +-0.5). The Box Shrink denoises each Bayer plane on its own, so the planes keep
    independent residual noise; the full-resolution demosaic turns the plane differences into a 2-px crosshatch at those
    carriers (the moire-like texture of the Library View image at high ISO). Every frequency below about 0.4 cycles / px is kept.
    The window is mirror-padded by NOTCH_PAD px, filtered with a real FFT and cropped back"""
    h, w = y.shape
    pad = min(NOTCH_PAD, h - 1, w - 1)
    a = np.pad(np.asarray(y, np.float32), pad, mode='reflect')
    out = np.fft.irfft2(np.fft.rfft2(a) * _notch_gain(*a.shape), s=a.shape)
    return np.ascontiguousarray(out[pad : pad + h, pad : pad + w], np.float32)


def box_luma(path, R, black=None, shrink=None):
    """float32 linear luma of the RAW over the JPEG-pixel region R, from the pruned decode (PRUNE_HF), a full-resolution
    Malvar-He-Cutler demosaic and the camera-matrix luma (box_grey and box_grey_pair add the tone). No JPEG is read. black as in luma().
    shrink: None keeps the pruned decode. A dict(a, obv, k, read) replaces it with the noise-model shrink of the finest
    wavelet level (RAW Box shrink, proposed): a, the frame's shot-noise slope; obv, the 4 Dark Strip read variances (R, G1,
    G2, B); k, the strength; read, optional (array, (X0, Y0)) the full decode of the window shrink_box(R, ...) that the
    caller already has (it is not written to), else it is decoded here. black is then required"""
    if shrink is None:
        return luma(path, R, plane_mask=15 | PRUNE_HF, black=black)
    if black is None:
        raise ValueError('box_grey: the shrink needs the frame black levels')
    f0 = _frame(path)
    m0 = f0.meta
    X0, Y0, X1, Y1 = shrink_box(R, m0['crop'], m0['size'])
    read = shrink.get('read')
    if read is None:
        read = (sensor(path, X0, Y0, X1, Y1), (X0, Y0))
    arr, (rx0, ry0) = read
    if rx0 > X0 or ry0 > Y0 or rx0 + arr.shape[1] < X1 or ry0 + arr.shape[0] < Y1:
        raise Unavailable('the shared read does not cover the shrink window')
    win = arr[Y0 - ry0 : Y1 - ry0, X0 - rx0 : X1 - rx0]
    sh = shrink_mosaic(win, (X0, Y0), m0['ph'], black, shrink['obv'], shrink['a'], shrink['k'])
    return luma(path, R, black=black, mosaic=(sh, (X0, Y0)))


def box_grey(path, R, black=None, shrink=None, display=False):
    """uint8 grey crop of the RAW over the JPEG-pixel region R (box_luma) with the Scoring Tone: what the library measures
    for the RAW box features (rawgate.box_features). No JPEG is read. black, shrink as in box_luma. display False (the
    default, every scoring and measurement caller): the grey exactly as the score reads it. display True (the Library
    View image only): the Carrier Notch (bayer_notch) and the capped tone (tone_m cap=True), never fed to a score"""
    y = box_luma(path, R, black=black, shrink=shrink)
    return tone_m(bayer_notch(y), cap=True) if display else tone_m(y)


def box_grey_gain(path, R, black, shrink):
    """(scoring grey, tone gain) of the RAW Box: box_grey with display False, and the linear gain of its Scoring Tone (the
    gain noise_range_floor reads)"""
    return tone_m(box_luma(path, R, black=black, shrink=shrink), with_gain=True)


NRF_K = 8.0  # Noise Range Floor: multiple of the binned grey noise sd; the 11 x 11 half-res local range of pure synthetic noise through the box pipeline stays below it in about 99 % of the windows (pooled q99 7.5, per-level q99 up to 8.4; label-free). The synthetic sd reads real noise 15-25 % low on lossless RAW and up to 1.8x high on tone-lifted C-RAW boxes (eagle's real-frame check, notes/2026-10-27-box-edges-noise-floor.md)
NRF_V = (
    0.002,
    0.005,
    0.01,
    0.02,
    0.05,
    0.1,
    0.2,
    0.4,
    0.8,
)  # linear levels after the tone gain (0..1) of the synthetic flat patches
NRF_PATCH = 128  # sensor px a side of one synthetic flat patch
NRF_EDGE = 24  # sensor px of each patch left out of the noise measure (the shrink transform and the demosaic reach)
NRF_SEED = 20261027  # fixed seed of the synthetic noise: the floor of a frame is reproducible


def noise_patches(path, black, shrink, gain, levels=NRF_V, side=NRF_PATCH, edge=NRF_EDGE, seed=NRF_SEED):
    """the 2 x 2 binned scoring grey (float64, grey levels) of synthetic flat patches that carry only the frame's own noise:
    a list of arrays, one per linear level v of levels (after the tone gain). Each patch is a neutral grey (every plane at its
    white-balance share of the luma v / gain) with Gaussian noise of variance a D + read_var (DN^2, D the DN above black: the
    frame's noise line, shrink['a'] and shrink['obv']), put through the steps of the RAW Box grey: shrink_mosaic with
    shrink['k'], the luma demosaic, the Scoring Tone with the box's gain (sRGB gamma, rounding), then a 2 x 2 bin as the
    library's half-res grid; edge px of each side are left out. black: the frame's 4 black levels (R, G1, G2, B); shrink:
    rawgate.shrink_plan(); gain: the tone gain of the box (tone_m with_gain)"""
    from field import rawfeat

    m = _frame(path).meta
    ph = m['ph']
    bl = np.array([black[0], black[1], black[3], black[2]], np.float64)  # luma order (R, G, B, G2)
    wbg = np.asarray(m['wb'], np.float64)[:3] / (float(m['white']) - bl.mean())  # luma per DN above black, per colour
    offs = rawfeat.plane_offsets(ph, (0, 0))
    colour = (0, 1, 1, 2)  # R, G1, G2, B -> colour of wbg
    P, E, n = int(side), int(edge), len(levels)
    rng = np.random.default_rng(seed)
    a = float(shrink['a'])
    obv = [float(v) for v in shrink['obv']]
    mos = np.empty((P, P * n), np.float64)
    for i, v in enumerate(levels):
        y = float(v) / max(float(gain), 1e-9)
        sub = mos[:, i * P : (i + 1) * P]
        for p, (r, c) in enumerate(offs):
            d = y / wbg[colour[p]]  # DN above black of plane p for a neutral luma y
            sd = np.sqrt(max(a * d + obv[p], 0.0))
            sub[r::2, c::2] = float(black[p]) + d + rng.standard_normal(sub[r::2, c::2].shape, np.float32) * sd
    mos16 = np.clip(np.rint(mos), 0, 65535).astype(np.uint16)
    sh16 = shrink_mosaic(mos16, (0, 0), ph, black, obv, a, shrink['k'])
    cw = np.asarray(ph)[np.arange(2)[:, None], np.arange(2)[None, :]]
    bk = bl[:3].astype(np.float32)
    wy = np.array([0.299, 0.587, 0.114], np.float32) @ m['rgb_cam']
    lum = native.luma(sh16, cw, bk, wbg.astype(np.float32), wy) if native.check() else None
    if lum is None:
        lum = _luma_np(sh16, cw, bk, wbg.astype(np.float32), wy)
    v = np.clip(lum.astype(np.float64) * float(gain), 0.0, 1.0)  # the Scoring Tone (tone_m) with the box's gain
    g = np.where(v <= 0.0031308, v * 12.92, 1.055 * np.power(v, 1 / 2.4) - 0.055)
    g = np.clip(np.rint(g * 255.0), 0, 255)
    out = []
    for i in range(n):  # g pixel (0, 0) is mosaic pixel (2, 2)
        q = g[E - 2 : P - E - 2, i * P + E - 2 : (i + 1) * P - E - 2]
        h, w = (q.shape[0] // 2) * 2, (q.shape[1] // 2) * 2
        out.append(q[:h, :w].reshape(h // 2, 2, w // 2, 2).mean((1, 3)))
    return out


def noise_range_floor(path, black, shrink, gain):
    """float32[256] Noise Range Floor of a RAW Box grey (box_grey with shrink), grey levels by binned grey g: NRF_K times the
    noise sd that the frame's own noise line leaves in the 2 x 2 binned scoring grey at g, the local range a Box Edges
    candidate pixel must reach (cppbox.measure_u8_2p range_floor). The sd is measured on noise_patches (mean grey and sd of
    each patch), linearly interpolated in grey and held flat past the darkest and the brightest patch. Arguments as
    noise_patches"""
    pts = sorted((float(b.mean()), float(b.std())) for b in noise_patches(path, black, shrink, gain))
    gm = np.maximum.accumulate(np.array([p[0] for p in pts])) + np.arange(len(pts)) * 1e-9
    sd = np.array([p[1] for p in pts])
    return (NRF_K * np.interp(np.arange(256, dtype=np.float64), gm, sd)).astype(np.float32)


def box_grey_pair(path, R, black=None, shrink=None):
    """(scoring grey, display grey) of one decode: box_grey with display False and True, sharing the luma"""
    y = box_luma(path, R, black=black, shrink=shrink)
    return tone_m(y), tone_m(bayer_notch(y), cap=True)
