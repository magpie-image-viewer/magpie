#!/usr/bin/env python
"""Offline replay of the Magpie focus pipeline on one CR3 and one target, stage by stage, with the gates off.

    python tools/debug_replay.py <package.zip> --out <dir>
    python tools/debug_replay.py --cr3 <file.CR3> [--box x0,y0,x1,y1 | --mask <png>] --out <dir>

The input is a Debug package ("magpie-debug/1", the zip the viewer writes) or a CR3 with a target (the camera's single AF
box, a box in image px, or a subject mask PNG). The tool extracts into --out (never into the repository), checks the CR3's
sha256 against the manifest, compares the manifest's version constants with this checkout (one warning per mismatch), and
then runs the real field/ functions in the pipeline's order: RAW decode, Dark Strip and Frame Noise, the noise reading, the
box features (edge crispness, fine detail, Detail Contrast on the RAW Box), RAW Detail and RAW Edge Width, Absolute Focus,
the Subject Score (mask target only), the Fusion Score and the level. Nothing is reimplemented; the only code of its own is
the glue, the images and the comparison.

Gates OFF: the tool reports every score even where the runtime withholds it (the No-Edge Rule and the Noise Ceiling): the
Fusion p comes from merged.explain with the missing inputs at their medians, and the level the runtime gave (cppmodel.box_level)
is printed next to the level of that p, with the rule's reason. The inputs of the No-Edge Rule are dumped in stage 04 and drawn
over the crop (tile-heat.png). Frame Noise Noise Gate and Noise Anchor are retired in the runtime (GATE_V g8); the replay says
so and reads every frame.

Output (in --out): stages/NN-<name>.json (inputs, outputs, thresholds, timing), 8-bit PNGs (crop-display, dark-strip,
noise-residual, noise-blocks, edge-map, tile-heat, detail-map) readable with an image viewer, summary.md (one line per
reading: replay value, package value, absolute and relative difference, match flag; then the gated and ungated level) and
replay.json (everything, flat). Exit code 0 even when readings differ; nonzero only when the tool itself crashes.

Prototype / agent tool: it measures what the code does, it is not human ground truth. A single frame cannot replay what needs
the folder or the burst (the Frame Noise pool and slope steps, Green Detail x_rel, Band Ladder, Burst Ranking): the summary
marks those readings as not replayable, and a difference in a reading that depends on them is expected.
"""

import argparse
import hashlib
import json
import math
import os
import sys
import time
import zipfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # the repository root, for field/

REL_TOL = 1e-6  # a reading matches when it is equal or its relative difference is below this
FRAME_KEYS = ('readings/frame.json', 'frame.json')  # where the package keeps the frame's readings (first found)
BURST_KEYS = ('readings/burst.json', 'burst.json')

# The key table: a replay reading -> the keys that hold it in the package's readings/frame.json (or burst.json, or the file
# given with --runtime-json). The first candidate present wins; a candidate matches a flattened key ('a.b.c') exactly or by its
# last segment. The keys are the real ones of the "magpie-debug/1" frame.json: cache_row (the stored row: the RAW Box columns
# rb_*, the own Frame Noise line raw_a / raw_bg), framenoise (the Frame Noise line the score used and its step), noise_ceiling,
# score (the runtime's final p and level) and merged.term.<name> (package_terms(): the value of each Fusion Score term, taken
# from merged.view.terms). The stored folder row (frame_row) columns fa_p and fa_tile75 are NOT the RAW Box ones (its fa_p
# carries the final Fusion p and its fa_tile75 the JPEG box), so they are not candidates; the RAW Box values are the Fusion
# Score terms fa_p and fa_tile75 (the Box Edges row of the Library View)
KEY_TABLE = {
    'noise_a': ('cache_row.raw_a',),
    'noise_a_se': ('cache_row.raw_a_se',),
    'noise_b': ('cache_row.raw_bg',),
    'noise_step': ('framenoise.step',),
    'noise_a_used': ('framenoise.a',),
    'rb_noise_sigma': ('cache_row.rb_noise_sigma', 'noise_ceiling.rb_sn'),
    'rb_sn_ref': ('cache_row.rb_sn_ref', 'noise_ceiling.sn_ref'),
    'rb_es_q75': ('cache_row.rb_es_q75',),
    'rb_es_c50': ('cache_row.rb_es_c50',),
    'rb_es_n50': ('cache_row.rb_es_n50',),
    'rb_ob_q25': ('cache_row.rb_ob_q25',),
    'rb_tiles': ('cache_row.rb_tiles',),
    'rb_tiles_c': ('cache_row.rb_tiles_c',),
    'fa_p': ('merged.term.fa_p',),
    'fa_tile75': ('merged.term.fa_tile75',),
    'lum_r2post': ('merged.term.lum_r2post',),
    'lum_z2_log10': ('merged.term.lum_z2_log10',),
    'x_E': ('merged.term.x_E', 'cache_row.raw_ew_x'),
    'subject_p': ('sub_p', 'subject_p'),  # mask target: not seen in a package yet (no mask package checked)
    'fusion_p': ('score.mg_p', 'rows.p'),
    'level': ('score.level', 'rows.level'),
}
# Burst-only readings: listed in the summary as not replayable on one frame
BURST_ONLY = ('x_rel (Green Detail)', 'Band Ladder', 'Burst Ranking', 'regdetail (rgd)')


# ------------------------------------------------------------------ small helpers
def jsonable(v):
    """a JSON-safe copy of v: numpy scalars and arrays to Python, NaN and inf to None, tuples to lists, dict keys to str"""
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, np.ndarray):
        return jsonable(v.tolist())
    if isinstance(v, np.generic):
        return jsonable(v.item())
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, (bytes, bytearray)):
        return '<%d bytes>' % len(v)
    return v


def num(v):
    """v as a finite float, else None"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def sha256_of(path):
    """hex sha256 of a file, read in 1 MiB blocks"""
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for blk in iter(lambda: f.read(1 << 20), b''):
            h.update(blk)
    return h.hexdigest()


def flatten(d, prefix=''):
    """a nested dict as {'a.b.c': value} (lists stay values)"""
    out = {}
    if isinstance(d, dict):
        for k, v in d.items():
            out.update(flatten(v, prefix + str(k) + '.')) if isinstance(v, dict) else out.__setitem__(
                prefix + str(k), v
            )
    return out


def package_terms(frame):
    """{'merged.term.<name>': value} for each term of the package's merged.view.terms (a list, which flatten keeps as one value):
    the Fusion Score inputs (fa_p, fa_tile75, lum_r2post, lum_z2_log10, x_E) as the runtime used them; {} when the frame has no
    merged view (a no-edge frame, a frame with no target)"""
    view = ((frame or {}).get('merged') or {}).get('view') or {}
    return {'merged.term.' + str(t.get('name')): t.get('value') for t in view.get('terms') or [] if isinstance(t, dict)}


def find_key(flat, cands):
    """(key, value) of the first candidate in flat (exact key, else last-segment match), or (None, None)"""
    for c in cands:
        if c in flat:
            return c, flat[c]
        for k, v in flat.items():
            if k.rsplit('.', 1)[-1] == c:
                return k, v
    return None, None


def png(path, arr):
    """write a uint8 2-D or H x W x 3 array as a PNG"""
    from PIL import Image

    Image.fromarray(np.ascontiguousarray(arr)).save(path)


def fit_scale(w, target=900, cap=6):
    """integer upscale so that a w px wide picture is about target px wide (1 when already wider)"""
    return int(max(1, min(cap, round(target / max(w, 1)))))


def up(a, s):
    """nearest-neighbour upscale of a 2-D or 3-D array by the integer s"""
    return a if s == 1 else np.repeat(np.repeat(a, s, axis=0), s, axis=1)


def stretch(a, lo=None, hi=None):
    """a float array stretched to uint8 between lo and hi (default: 1 and 99 percent of the finite values)"""
    a = np.asarray(a, np.float64)
    f = a[np.isfinite(a)]
    if not f.size:
        return np.zeros(a.shape, np.uint8)
    lo = np.percentile(f, 1) if lo is None else lo
    hi = np.percentile(f, 99) if hi is None else hi
    if hi <= lo:
        hi = lo + 1.0
    return np.clip((np.nan_to_num(a, nan=lo) - lo) / (hi - lo) * 255.0 + 0.5, 0, 255).astype(np.uint8)


def heat(v):
    """RGB uint8 of values in [0, 1] (blue, cyan, yellow, red); NaN is dark grey"""
    v = np.asarray(v, np.float64)
    ok = np.isfinite(v)
    t = np.clip(np.nan_to_num(v), 0, 1)
    r = np.clip(4 * t - 2, 0, 1)
    g = np.clip(np.minimum(4 * t, 4 - 4 * t), 0, 1)
    b = np.clip(2 - 4 * t, 0, 1)
    out = (np.stack([r, g, b], -1) * 255).astype(np.uint8)
    out[~ok] = (40, 40, 40)
    return out


# ------------------------------------------------------------------ the package
def load_package(zpath, out):
    """extract the package zip into out/package (member names checked: no absolute path, no '..'), return dict(root, manifest,
    target, frame, burst, cr3, mask) with the parsed JSON files (None when absent) and the extracted CR3 / mask paths"""
    root = os.path.join(out, 'package')
    os.makedirs(root, exist_ok=True)
    with zipfile.ZipFile(zpath) as z:
        for m in z.namelist():
            if os.path.isabs(m) or '..' in m.replace('\\', '/').split('/'):
                raise ValueError('unsafe member name in the package: ' + m)
        z.extractall(root)

    def js(names):
        for n in names:
            p = os.path.join(root, n)
            if os.path.isfile(p):
                with open(p) as f:
                    return json.load(f)
        return None

    pk = dict(root=root, manifest=js(['manifest.json']), target=js(['target.json']))
    pk['frame'], pk['burst'] = js(FRAME_KEYS), js(BURST_KEYS)
    raws = (
        [os.path.join(root, 'raw', f) for f in sorted(os.listdir(os.path.join(root, 'raw')))]
        if os.path.isdir(os.path.join(root, 'raw'))
        else []
    )
    pk['cr3'] = next((p for p in raws if p.lower().endswith('.cr3')), None)
    mk = os.path.join(root, (pk['target'] or {}).get('mask_file') or 'target_mask.png')
    pk['mask'] = mk if os.path.isfile(mk) else None
    return pk


def current_versions():
    """{label: value} of this checkout's version constants (the ones the debug package's manifest carries)"""
    from field import cppmodel, focus_abs, merged, rawgate, regdetail, subject, subject_cpu, track

    v = {
        'MODEL_V.merged': merged.MODEL_V,
        'MODEL_V.cppmodel': cppmodel.MODEL_V,
        'MODEL_V.focus_abs': focus_abs.MODEL_V,
        'MODEL_V.subject': subject.MODEL_V,
        'GATE_V': rawgate.GATE_V,
        'SM_V': subject_cpu.SM_V,
        'TRACK_VERSION': track.VERSION,
        'RGD_V': regdetail.RGD_V,
    }
    try:
        import af_field

        v['CACHE_V'] = af_field.CACHE_V
    except Exception:  # noqa: BLE001 - af_field needs the entry-point environment; the table just lacks it
        pass
    try:
        from field import lensfloor

        v['CAL_V.lensfloor'] = lensfloor.CAL_V
    except Exception:  # noqa: BLE001
        pass
    return v


def compare_versions(manifest, cur):
    """warnings (list of str) for every manifest version that differs from this checkout. The manifest's versions dict is matched
    to the labels of current_versions() by key: equal, or equal after lower-casing and dropping '_', '.' and the word 'model'
    (so 'GATE_V', 'gate_v', 'merged.MODEL_V' and 'MODEL_V.merged' meet); a manifest key without a counterpart is listed as
    not comparable"""
    mv = (manifest or {}).get('versions') or {}
    if not isinstance(mv, dict):
        return ['manifest.versions is not a dict: versions not compared']
    norm = lambda s: ''.join(sorted(str(s).lower().replace('model', '').replace('_', '.').replace('-', '.').split('.')))  # noqa: E731
    byn = {norm(k): (k, x) for k, x in cur.items()}
    warn = []
    for k, pv in flatten(dict(mv)).items():
        hit = byn.get(norm(k))
        if hit is None:
            warn.append(f'version {k} = {pv!r} in the package has no counterpart in this checkout (not compared)')
        elif str(hit[1]) != str(pv):
            warn.append(f'VERSION MISMATCH {k}: package {pv!r}, this checkout {hit[1]!r} ({hit[0]})')
    return warn


# ------------------------------------------------------------------ the replay
class Stages:
    """collects the stage JSON files and their timings"""

    def __init__(self, out):
        self.dir = os.path.join(out, 'stages')
        os.makedirs(self.dir, exist_ok=True)
        self.out = out
        self.log = []

    def write(self, n, name, ms=None, **body):
        """stages/NN-name.json: stage, name, ms, and the keyword groups (inputs, outputs, thresholds, notes, error ...)"""
        d = dict(stage=n, name=name, ms=None if ms is None else round(ms, 1), **body)
        with open(os.path.join(self.dir, f'{n:02d}-{name}.json'), 'w') as f:
            json.dump(jsonable(d), f, indent=1)
        self.log.append((n, name, ms, body.get('error')))
        return d

    def img(self, name, arr):
        """an image next to summary.md, in images/"""
        os.makedirs(os.path.join(self.out, 'images'), exist_ok=True)
        p = os.path.join(self.out, 'images', name)
        png(p, arr)
        return os.path.join('images', name)


def read_target(args, pk, row):
    """(kind, box or None, mask path or None, source text): the target of the run. Order: --mask, --box, the package's target.json
    (box or mask), the camera's single AF box of the frame row"""
    t = (pk or {}).get('target') or {}
    if args.mask:
        return 'mask', None, args.mask, '--mask'
    if args.box:
        b = [int(round(float(v))) for v in args.box.split(',')]
        return 'box', b, None, '--box'
    if t.get('kind') == 'mask' and pk.get('mask'):
        return 'mask', t.get('box_jpeg') or t.get('box'), pk['mask'], 'package target.json (mask)'
    if t.get('kind') == 'box' and t.get('box'):
        # box is in sensor px; box_jpeg (image px of the embedded JPEG) is what the replay measures in
        b = t.get('box_jpeg') or t['box']
        return 'box', [int(round(float(v))) for v in b], None, 'package target.json (box)'
    if row.get('af_mode') == 'single' and row.get('af_boxes'):
        b = [int(v) for v in str(row['af_boxes']).split(';')[0].split(',')]
        return 'camera', b, None, 'the camera AF box (single AF box frame)'
    return 'none', None, None, 'no target: the frame has no single AF box and none was given (--box, --mask)'


def tiles_png(grey, tiles, box, qmin, scale):
    """RGB of the grey image with the AF Box Edges tiles drawn: green outline and tint where the tile qualified (value written),
    red where not (ncand / nsel written), the box in yellow. grey: 2-D uint8; tiles: the heatlib_box EDGE_TILE array; box:
    (x0, y0, x1, y1) in grey px"""
    from PIL import Image, ImageDraw

    base = Image.fromarray(up(np.stack([grey] * 3, -1), scale)).convert('RGBA')
    lay = Image.new('RGBA', base.size, (0, 0, 0, 0))
    dr = ImageDraw.Draw(lay)
    for t in tiles:
        ok = bool(t['qualified'])
        col = (40, 220, 60) if ok else (235, 40, 40)
        xy = [t['x0'] * scale, t['y0'] * scale, t['x1'] * scale - 1, t['y1'] * scale - 1]
        dr.rectangle(xy, fill=col + (55,), outline=col + (255,), width=2)
        txt = ('%.3f' % t['value']) if ok else 'c%d n%d' % (t['ncand'], t['nsel'])
        dr.text((xy[0] + 4, xy[1] + 3), txt, fill=(255, 255, 255, 255))
    dr.rectangle(
        [box[0] * scale, box[1] * scale, box[2] * scale - 1, box[3] * scale - 1], outline=(255, 230, 0, 255), width=2
    )
    return np.asarray(Image.alpha_composite(base, lay).convert('RGB'))


def replay(path, out, target, iso_arg, warnings, pkg_noise=None):
    """run the stages on the CR3 path with the target (kind, box, mask, source); write stages/, images/. Returns dict(readings
    (name -> value), levels (dict), notes (list), errors (list)). pkg_noise is the package's framenoise line (a, b, step): when
    the frame's own noise line fails here (step none, or a NaN), the replay uses it, as the runtime did, and says so"""
    from field import boxbackend, cppbox, cppmodel, diffraction, framenoise, heatlib_box, merged, rawcrop, rawgate
    from field import librows

    st = Stages(out)
    R = dict(readings={}, levels={}, notes=[], errors=[])
    rd_ = R['readings']

    # --- 00 the frame row: metadata (the camera's AF box and ISO, the aperture the Diffraction Correction needs)
    t0 = time.perf_counter()
    row = boxbackend.analyse(path, raw=False, blur=False)
    if 'error' in row:
        st.write(0, 'frame-row', error=str(row['error']))
        R['errors'].append('frame row: ' + str(row['error']))
        return R
    kind, box, mask, tsrc = target
    if iso_arg:
        row['iso'] = iso_arg
    if kind in ('box', 'mask') and box:
        row.update(af_mode='single', af_boxes='%d,%d,%d,%d' % tuple(box))
    st.write(
        0,
        'frame-row',
        ms=1e3 * (time.perf_counter() - t0),
        inputs=dict(cr3=os.path.basename(path), target_kind=kind, target_source=tsrc, target_box=box),
        outputs={
            k: row.get(k)
            for k in (
                'iso',
                'fnum',
                'fl',
                'Model',
                'LensModel',
                'img_w',
                'img_h',
                'af_mode',
                'af_boxes',
                'cam_box',
                'exp_s',
            )
        },
        notes=[
            'the JPEG box measurement of this row is not used: the Fusion Score reads the RAW Box (merged.MODEL_V, RAW only)'
        ],
    )
    if kind == 'none' or not box:
        R['notes'].append(tsrc)
        R['levels'] = dict(gated=None, ungated=None, why=tsrc)
        return R
    iso = num(row.get('iso')) or 0.0

    # --- 01 RAW decode, black and white levels
    t0 = time.perf_counter()
    inf = rawcrop.info(path, measure=False)
    st.write(
        1,
        'raw-decode',
        ms=1e3 * (time.perf_counter() - t0),
        inputs=dict(cr3=os.path.basename(path)),
        outputs=dict(
            decoder=inf.get('backend'),
            sensor_px=inf.get('sensor'),
            crop_x0_y0_w_h=inf.get('crop'),
            bayer_phase=inf.get('ph'),
            black_from_tag=inf.get('black'),
            white=inf.get('white'),
            nbits=inf.get('nbits'),
            margins_top_left=(inf.get('ob_extra') or {}).get('margins'),
        ),
        notes=['black here is the tag value; stage 02 measures the frame\'s own black on the Dark Strip'],
    )
    cw, ch = inf['crop'][2], inf['crop'][3]

    # --- 02 Dark Strip and Frame Noise: the replay's own read for the images, the runtime path (add_to_row) for the values
    t0 = time.perf_counter()
    try:
        rdn = rawgate._noise_read(path, row, box_read=True)
    except rawgate.Unavailable as e:
        st.write(2, 'dark-strip-noise', error=f'no RAW reading: {e}')
        R['errors'].append(f'stage 02: {e}')
        return R
    inf2, est, obv, win = rdn['inf'], rdn['est'], rdn['obv'], rdn['win']
    sx0, sy0, sx1, sy1 = rdn['window']
    lm = int(inf2['ob_extra']['margins'][1])
    y0s = sy0 & ~1
    y1s = min(y0s + 256, int(inf2['sensor'][1]))
    strip = rawcrop.sensor(path, 0, y0s, lm, y1s).astype(np.float64)
    med = float(np.median(strip))
    sd = float(1.4826 * np.median(np.abs(strip - med))) or 1.0
    ds_png = st.img('dark-strip.png', up(stretch(strip, med - 5 * sd, med + 5 * sd), 3))
    own = dict(
        iso=iso,
        a=est['a'],
        a_se=est['a_se'],
        n_bins=est['n_bins'],
        m_w=math.nan,
        b_g=est['b_g'],
        contam=est['contam'],
    )
    a_ok = bool(est['a'] is not None and np.isfinite(est['a']) and est['a'] > 0)
    st.write(
        2,
        'dark-strip-noise',
        ms=rdn['ms_decode'] + rdn['ms_noise'],
        inputs=dict(window_sensor_px=rdn['window'], strip_columns=[0, lm], strip_rows=[y0s, y1s]),
        outputs=dict(
            black_measured=inf2['black'],
            read_noise_variance_R_G1_G2_B=list(obv),
            frame_noise_a=est['a'],
            frame_noise_a_se=est['a_se'],
            frame_noise_bins=est['n_bins'],
            frame_noise_b_g=est['b_g'],
            frame_noise_contam=est['contam'],
            a_per_iso=(est['a'] / iso) if a_ok and iso else None,
            own_ok=framenoise.own_ok(dict(own, m_w=1.0)),
            strip_median_dn=med,
            strip_robust_sigma_dn=sd,
        ),
        thresholds=dict(MIN_BINS=framenoise.MIN_BINS, CONTAM_MIN=framenoise.CONTAM_MIN, SE_MAX=framenoise.SE_MAX),
        images=[ds_png],
        notes=[
            'dark-strip.png: left margin columns of the window rows, stretched to the strip median +- 5 robust sigma, 3x wide',
            'a replay from one frame has only the frame\'s own estimate (step "frame"); the folder pool / slope steps need the folder',
        ],
    )
    rd_['noise_a'], rd_['noise_a_se'], rd_['noise_b'] = est['a'], est['a_se'], est['b_g']

    # --- the runtime path: add_to_row decodes again and fills every rb_* / lum_* / raw_* column
    t0 = time.perf_counter()
    rawgate.add_to_row(path, row)
    ms_add = 1e3 * (time.perf_counter() - t0)
    rawf = None
    if row.get('raw_gate') == 'on':
        a, stp = rawgate.noise_of(row)
        pa, pst = num((pkg_noise or {}).get('a')), num((pkg_noise or {}).get('step'))
        if not np.isfinite(a) and pa is not None and pa > 0 and pst in (framenoise.STEP_POOL, framenoise.STEP_SLOPE):
            # the runtime filled this frame from the folder (pool or slope); one frame cannot, so take the package's line
            a, stp = pa, pst
            R['noise_fallback'] = (
                "the frame's own noise line failed here (no usable own slope); using the package's framenoise "
                'a=%.6g, b=%s, step=%d (%s)'
                % (pa, fmt((pkg_noise or {}).get('b')), int(pst), framenoise.STEP_NAMES.get(int(pst)))
            )
        row['raw_a_used'], row['raw_step'] = float(a), int(stp)
        rawf, _ = rawgate.stored(row)
        if (
            R.get('noise_fallback') and rawf
        ):  # add_to_row leaves lum_* NaN without a usable own slope; stored() computed them
            row.update(lum_r2post=rawf['lum_r2post'], lum_z2_log10=rawf['lum_z2_log10'])
    rd_['noise_step'], rd_['noise_a_used'] = row.get('raw_step'), row.get('raw_a_used')
    if row.get('raw_gate') != 'on':
        R['errors'].append('RAW step: ' + str(row.get('raw_why')))

    # --- 03 noise reading: the retired gate, the Noise Ceiling
    sn = num(row.get('rb_noise_sigma'))
    sref = num(row.get('rb_sn_ref'))
    if sref is None:  # the stored row has the Frame Noise line the frame's score read; the chain's value is rb_sn_ref
        sref = num(rawgate.row_sn_ref(row))
    nmax = merged.noise_max()
    gate_on, gate_why = rawgate.gate(row)
    st.write(
        3,
        'noise-reading',
        inputs=dict(
            rb_noise_sigma=sn, rb_sn_ref=sref, frame_noise_step=framenoise.STEP_NAMES.get(row.get('raw_step'), None)
        ),
        outputs=dict(
            raw_gate=row.get('raw_gate'),
            raw_why=row.get('raw_why'),
            gate_function=dict(on=gate_on, why=gate_why),
            noise_ceiling=nmax,
            rb_sn_ref_over_ceiling=(sref / nmax) if sref else None,
            over_noise=merged.over_noise(dict(sn_ref=sref)),
        ),
        thresholds=dict(
            noise_ceiling_sn_ref=nmax,
            note='Noise Gate and Noise Anchor are retired since GATE_V g8: every CR3 frame is read',
        ),
        notes=[
            'gates OFF: the Noise Ceiling decides only the label of a no-edge frame (overnoise instead of noedge); it never changes a score'
        ],
    )
    rd_['rb_noise_sigma'] = sn
    rd_['rb_sn_ref'] = sref

    # --- 04 box features on the RAW Box: the library's debug call and the AF Box Edges tiles (the No-Edge Rule's inputs)
    t0 = time.perf_counter()
    reg = rawgate.box_region(tuple(box), cw, ch)
    if reg is None:
        st.write(4, 'box-features', error='the box is under 32 px a side after clipping to the crop')
        R['errors'].append('stage 04: box under 32 px')
        return R
    Rd, ib, bx = reg
    shr = rawgate.shrink_plan(est, obv, rdn['box_read'])
    img = rawcrop.box_grey(path, Rd, black=inf2['black'], shrink=shr)
    rc, f, dbg = cppbox.measure_debug_u8(img, bx, iso)
    em = heatlib_box.edge_map(img, bx, iso) if heatlib_box.available() else None
    tiles = em['tiles'] if em else np.zeros(0, heatlib_box.EDGE_TILE)
    qual = int(np.count_nonzero(tiles['qualified'])) if em else None
    fa_tile75 = num(diffraction.tile75(row, 'rb_es_q75'))
    weak = librows.WEAK_EDGE_TILE
    same = {
        k: (num(row.get('rb_' + k)), num(f.as_dict().get(k)))
        for k in ('es_q75', 'es_c50', 'es_n50', 'ob_q25', 'noise_sigma')
    }
    bitwise = all((a == b) or (a is None and b is None) for a, b in same.values())
    # the images
    sc = fit_scale(img.shape[1])
    crop_png = st.img('crop-display.png', up(img, sc))
    res = img.astype(np.float64)
    k5 = np.ones(5) / 5.0
    blur = np.apply_along_axis(lambda v: np.convolve(v, k5, 'same'), 1, res)
    blur = np.apply_along_axis(lambda v: np.convolve(v, k5, 'same'), 0, blur)
    resid = (res - blur)[2:-2, 2:-2]
    rs = float(resid.std()) or 1.0
    nr_png = st.img('noise-residual.png', up(stretch(resid, -4 * rs, 4 * rs), sc))
    th_png = st.img('tile-heat.png', tiles_png(img, tiles, bx, em['min_cand'] if em else 0, sc)) if em else None
    edge_png = None
    if dbg is not None:
        ec = stretch(dbg['edge_c'].astype(np.float64), 0, max(1, float(dbg['edge_c'].max())))
        en = stretch(dbg['edge_n'].astype(np.float64), 0, max(1, float(dbg['edge_n'].max())))
        edge_png = st.img(
            'edge-map.png',
            up(np.concatenate([ec, np.full((ec.shape[0], 4), 255, np.uint8), en], 1), fit_scale(2 * ec.shape[1])),
        )
    nm = heatlib_box.noise_map(img, bx, iso) if heatlib_box.available() else None
    nb_png = None
    if nm:
        bl = nm['blocks']
        gx, gy = nm['blocks_x'], nm['blocks_y']
        sg = np.full((gy, gx), np.nan)
        for b in bl:
            ix, iy = (b['x0'] - nm['origin'][0]) // 16, (b['y0'] - nm['origin'][1]) // 16
            if 0 <= ix < gx and 0 <= iy < gy:
                sg[iy, ix] = b['sigma'] if b['used'] else np.nan
        hv = heat(stretch(sg, None, None) / 255.0)
        nb_png = st.img('noise-blocks.png', up(hv, max(4, fit_scale(gx * 16) * 4)))
    tl = [
        dict(
            x0=int(t['x0']), y0=int(t['y0']), x1=int(t['x1']), y1=int(t['y1']),
            candidates=int(t['ncand']), top10_pixels=int(t['nsel']), qualified=bool(t['qualified']),
            value=num(t['value']),
        )
        for t in tiles
    ]  # fmt: skip
    st.write(
        4,
        'box-features',
        ms=1e3 * (time.perf_counter() - t0),
        inputs=dict(
            box_image_px=list(ib),
            decode_region_Rd=list(Rd),
            box_in_crop=list(bx),
            iso=iso,
            grey='RAW Box (Scoring Tone), shrink %s' % ('on' if shr else 'off (no usable noise slope)'),
        ),  # fmt: skip
        outputs=dict(
            rb={k: num(row.get('rb_' + k)) for k in ('rc',) + tuple(rawgate.RB_KEYS)},
            library_debug_equal_to_row=bitwise,
            no_edge_rule=dict(
                decision='no_edge = fa_tile75 missing = no AF Box Edges tile qualified on the offset-0 grid (es_q75 undefined)',
                tiles_total=em['tile_px'] and len(tl) if em else None,
                tiles_qualified=qual,
                tile_px=em['tile_px'] if em else None,
                es_q50=num(em['es_q50']) if em else None,
                es_q75=num(em['es_q75']) if em else None,
                es_q75_scored=num(em['scored']['es_q75']) if em else None,
                fa_tile75_diffraction_corrected=fa_tile75,
                no_edge=fa_tile75 is None,
                weak_edge_tile_warning=(fa_tile75 is not None and fa_tile75 <= weak),
                best_grid_tiles_c=num(row.get('rb_tiles_c')),
                texture_fallback=int(dbg['tex_fallback']) if dbg else None,
                tx_ok=num(row.get('rb_tx_ok')),
                p_tex=num(row.get('rb_p_tex')),
                tile_test='a tile qualifies with >= min_candidates gated candidate px and >= min_top10_px px in its strongest 10 percent',
            ),
            tiles=tl,
        ),
        thresholds=dict(
            min_candidates=em['min_cand'] if em else None,
            min_top10_pixels=em['min_edge_px'] if em else None,
            WEAK_EDGE_TILE=weak,
            note='WEAK_EDGE_TILE (fa_tile75 <= 0.16) is a display warning, not the no-edge decision',
        ),
        images=[p for p in (crop_png, nr_png, th_png, edge_png, nb_png) if p],
        notes=[
            'tile-heat.png: green = qualified (value), red = not (c = candidates, n = top-10 percent pixels); yellow = the box',
            'edge-map.png: the fine-gate edge pixels (left) and the coarse ones (right) of the analysed region',
            'noise-residual.png: grey minus its 5x5 mean (display only), stretched +- 4 sigma',
        ],
    )
    for k in ('es_q75', 'es_c50', 'es_n50', 'ob_q25', 'tiles', 'tiles_c'):
        rd_['rb_' + k] = num(row.get('rb_' + k))
    rd_['fa_tile75'] = fa_tile75

    # --- 05 Detail Contrast p of the RAW Box, RAW Detail, RAW Edge Width
    t0 = time.perf_counter()
    lp, lb, tile, sn2 = cppmodel.scoring_box(row)
    forced = None
    try:  # ungated: the p the contrast model would give if a tile had qualified (NaN when es_c50 is missing)
        r2 = diffraction.lib_row(row, cppmodel.RAW_PREFIX)
        if num(r2.get('rb_tiles_c')) == 0:
            r2 = dict(r2, rb_tiles_c=1)
            forced = cppmodel.classify(r2, prefix=cppmodel.RAW_PREFIX)
    except Exception as e:  # noqa: BLE001
        forced = ('error', str(e))
    dm = None
    if rawf and em is not None and a_ok:
        try:
            dm = heatlib_box.detail_map(win, inf2['ph'], (sx0, sy0), inf2['black'], obv, est['a'])
        except Exception as e:  # noqa: BLE001
            R['notes'].append('detail map: ' + str(e))
    dpng = None
    if dm:
        v = np.array([t['s_b2'] for t in dm['tiles']]).reshape(dm['n_ty'], dm['n_tx'])
        m = float(np.max(np.abs(v))) or 1.0
        dpng = st.img('detail-map.png', up(heat(0.5 + 0.5 * v / m), 12))
    st.write(
        5,
        'detail-contrast-raw-detail',
        ms=ms_add,
        inputs=dict(frame_noise_a_used=row.get('raw_a_used'), step=framenoise.STEP_NAMES.get(row.get('raw_step'))),
        outputs=dict(
            fa_p_box_only=num(lp),
            box_level=lb,
            fa_p_forced_if_a_tile_qualified=(
                None if forced is None else (num(forced[0]) if forced[0] != 'error' else forced)
            ),
            lum_r2post=num(row.get('lum_r2post')),
            lum_z2_log10=num(row.get('lum_z2_log10')),
            raw_edge_width=dict(
                x_E=num(row.get('raw_ew_x')),
                s=num(row.get('raw_ew_s')),
                se=num(row.get('raw_ew_se')),
                state=row.get('raw_ew_state'),
                core=num(row.get('raw_ew_core')),
                share=num(row.get('raw_ew_share')),
            ),  # fmt: skip
            detail_map_sums=None
            if not dm
            else dict(s_b2=dm['s_b2'], s_ref=dm['s_ref'], z_b2=dm['z_b2'], z_ref=dm['z_ref'], n_tiles=len(dm['tiles'])),
        ),
        thresholds=dict(level_cuts_box_model=[cppmodel.T_SHARP, cppmodel.T_LIKELY]),
        images=[dpng] if dpng else [],
        notes=['detail-map.png: the B2 cross-spectrum sum per 64 px sensor tile, centred grey, red = positive; 12x'],
    )
    for k, c in (('lum_r2post', 'lum_r2post'), ('lum_z2_log10', 'lum_z2_log10'), ('x_E', 'raw_ew_x')):
        rd_[k] = num(row.get(c))
    rd_['fa_p'] = num(lp)

    # --- 06 Absolute Focus and the burst terms
    st.write(
        6,
        'absolute-focus',
        outputs=dict(fa_p=num(lp), fa_tile75=fa_tile75, level_of_box_p=lb, rb_noise_sigma=num(sn2)),
        notes=[
            'Absolute Focus here = the box-only p and tile75 of the RAW Box (the Fusion Score\'s fa_p and fa_tile75 inputs)',
            'not replayable on one frame (need the burst and its registration): ' + ', '.join(BURST_ONLY),
        ],
    )

    # --- 07 Subject Score (mask target only)
    sub = None
    if kind == 'mask' and mask:
        sub = subject_stage(path, row, mask, box, cw, ch, iso, st, R)
    else:
        st.write(7, 'subject-score', notes=['skipped: the target is a box, there is no subject mask'])

    # --- 08 Fusion Score
    t0 = time.perf_counter()
    feats, rawf2, why = rawgate.merged_inputs(row, rawf=rawf)
    ex = merged.explain(feats)
    p = num(ex['p'])
    st.write(
        8,
        'fusion-score',
        ms=1e3 * (time.perf_counter() - t0),
        inputs={k: (None if v is None else num(v)) for k, v in feats.items()},
        outputs=dict(model=ex['model'], p=p, logit=num(ex['logit']), why=why, terms=ex['terms'], noise=ex.get('noise')),
        thresholds=dict(
            levels=list(merged.LEVELS),
            no_edge_inputs_at_medians='fa_p, fa_tile75 missing -> training medians (indicative p)',
        ),
        notes=[
            'a single frame: the burst-centred terms (Green Detail, Band Ladder, centring) are 0, the folder score adds them in the burst'
        ],
    )
    rd_['fusion_p'] = p

    # --- 09 the level: the runtime's (gated) and the ungated
    row['mg_p'] = p if p is not None else math.nan
    row['mg_level'] = ex['level']
    gp, glevel = cppmodel.box_level(row)
    # merged12: the frame alone (a burst of one, C = 0); a no-edge or over-noise frame is capped at likely, never withheld
    withheld = False
    ungated = (
        merged.LEVELS[int(merged.level_index([ex['uhat']], [ex['airy']], [False])[0])]
        if ex['uhat'] is not None
        else ex['level']
    )
    over = merged.over_noise(dict(sn_ref=sref))
    why_rule = ex['capped'] or None
    R['levels'] = dict(gated=glevel, ungated=ungated, withheld=withheld, why=why_rule, p=p, runtime_p=num(gp))
    rd_['level'] = glevel
    st.write(
        9,
        'level',
        inputs=dict(fusion_p=p, fa_tile75=fa_tile75, rb_sn_ref=sref, noise_ceiling=nmax),
        outputs=dict(
            level_runtime_gated=glevel,
            level_gates_off=ungated,
            runtime_withheld=withheld,
            rule=('overnoise' if over and ex['capped'] else 'noedge' if ex['capped'] else None),
            rule_reason=why_rule,
            subject=sub,
        ),
        thresholds=dict(sharp_ge=merged.LEVELS[0], likely_ge=merged.LEVELS[1], noise_ceiling=nmax),
        notes=[
            'level_gates_off is the level without the likely cap (inputs missing at their medians): agent measurement, not human ground truth'
        ],
    )
    return R


def subject_stage(path, row, mask, box, cw, ch, iso, st, R):
    """stage 07 for a mask target: the Subject-mode features on the RAW grey of the mask's region (field/libview.analyse_subject's
    path) and the Subject Score (cppmodel.classify_subject). mask: a PNG, either as large as the image or the crop of the target
    box (origin = box top-left); non-zero = subject. Returns a small dict for the level stage; writes stages/07-subject-score.json"""
    from PIL import Image

    from field import cppmodel, diffraction, rawcrop, subject_cpu

    t0 = time.perf_counter()
    try:
        m = np.asarray(Image.open(mask).convert('L')) > 0
        ox, oy = (0, 0) if m.shape == (ch, cw) else (int(box[0]), int(box[1]))
        ys, xs = np.nonzero(m)
        if not xs.size:
            raise ValueError('the mask is empty')
        x0, x1, y0, y1 = xs.min() + ox, xs.max() + 1 + ox, ys.min() + oy, ys.max() + 1 + oy
        u = (int(x0), int(y0), int(x1), int(y1), m[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1])
        Rg = subject_cpu.sm_region(u, cw, ch)
        crop = rawcrop.box_grey(path, Rg)
        sm, dbg = subject_cpu.mask_features(crop, Rg[:2], u, iso, debug=True)
        src = 'yolo'
        v = '_' + cppmodel.SUBJECT_VARIANT
        pre = cppmodel._PREFIX[src]
        r = {pre[3] + n + v: sm['sm_' + n + v] for n in ('es_c50', 'es_n50', 'ob_q25')}
        r.update({pre[0] + 'conf': 1.0, pre[2]: 'x', pre[3] + 'tiles_q': sm['sm_tiles_q']})
        r.update({q: row.get(q) for q in diffraction.INPUTS})
        p, lvl = cppmodel.classify_subject(r, src)
        out = dict(p=num(p), level=lvl, features={k: (num(x) if not isinstance(x, str) else x) for k, x in sm.items()})
        crop_png = st.img('subject-crop.png', crop)
        st.write(
            7,
            'subject-score',
            ms=1e3 * (time.perf_counter() - t0),
            inputs=dict(mask=os.path.basename(mask), mask_bbox=list(u[:4]), region=list(Rg)),
            outputs=out,
            images=[crop_png],
        )
        R['readings']['subject_p'] = num(p)
        return dict(p=num(p), level=lvl)
    except Exception as e:  # noqa: BLE001
        st.write(7, 'subject-score', error=f'{type(e).__name__}: {e}')
        R['errors'].append(f'stage 07: {e}')
        return None


# ------------------------------------------------------------------ the summary
def summarise(out, R, pkg_vals, warnings, sha_line, target, path):
    """summary.md and replay.json; returns the number of mismatches"""
    lines = [
        '# debug replay',
        '',
        f'- cr3: {os.path.basename(path)}',
        f'- target: {target[0]} ({target[3]})' + (f' box {target[1]}' if target[1] else ''),
    ]
    lines += [f'- {sha_line}'] if sha_line else []
    lines += [f'- WARNING {w}' for w in warnings] or ['- versions: no mismatch found (or no manifest)']
    lines += [f'- error: {e}' for e in R['errors']]
    lines += [f'- NOISE FALLBACK {R["noise_fallback"]}'] if R.get('noise_fallback') else []
    lines += [
        '',
        '## readings (replay vs package)',
        '',
        '| reading | replay | package | abs diff | rel diff | match | package key |',
        '|---|---|---|---|---|---|---|',
    ]
    nbad = 0
    flat = flatten(pkg_vals) if pkg_vals else {}
    for name, cands in KEY_TABLE.items():
        v = R['readings'].get(name)
        if name == 'level':
            v = R['levels'].get('gated') if R['levels'] else v
        k, pv = find_key(flat, cands) if flat else (None, None)
        if name not in R['readings'] and not (name == 'level' and R['levels'].get('gated')):
            lines.append(f'| {name} | not replayed | {pv if k else "-"} | | | | {k or "-"} |')
            continue
        if k is None:
            lines.append(f'| {name} | {fmt(v)} | no package value | | | | - |')
            continue
        a, b = num(v), num(pv)
        if a is not None and b is not None:
            d = abs(a - b)
            rel = d / max(abs(a), abs(b), 1e-300)
            ok = d == 0 or rel < REL_TOL
            lines.append(
                f'| {name} | {fmt(v)} | {fmt(pv)} | {d:.3g} | {rel:.3g} | {"exact" if d == 0 else "ok" if ok else "MISMATCH"} | {k} |'
            )
        else:
            ok = (v == pv) or (a is None and b is None)
            lines.append(f'| {name} | {fmt(v)} | {fmt(pv)} | | | {"exact" if ok else "MISMATCH"} | {k} |')
        nbad += 0 if ok else 1
    lv = R['levels'] or {}
    lines += ['', '## level, gated vs gates off', '']
    lines += [
        f'- runtime level (No-Edge Rule and Noise Ceiling on): {lv.get("gated")}',
        f'- level with both rules ignored (no likely cap, p {fmt(lv.get("p"))}): {lv.get("ungated")}',
        f'- capped at likely: {bool(lv.get("why"))}' + (f'; reason: {lv.get("why")}' if lv.get('why') else ''),
    ]
    lines += ['', '## not replayable on one frame', ''] + [f'- {b}' for b in BURST_ONLY]
    lines += ['', '## stages', ''] + [
        f'- stages/{n:02d}-{nm}.json' + (f' ({ms:.0f} ms)' if ms else '') + (f' ERROR {er}' if er else '')
        for n, nm, ms, er in R.get('stage_log', [])
    ]
    lines += ['', f'mismatches: {nbad}']
    with open(os.path.join(out, 'summary.md'), 'w') as f:
        f.write('\n'.join(lines) + '\n')
    with open(os.path.join(out, 'replay.json'), 'w') as f:
        json.dump(
            jsonable(dict(readings=R['readings'], levels=R['levels'], warnings=warnings, errors=R['errors'])),
            f,
            indent=1,
        )
    return nbad


def fmt(v):
    """a reading for the table"""
    f = num(v)
    return ('%.9g' % f) if f is not None else ('-' if v is None else str(v))


def main(argv=None):
    ap = argparse.ArgumentParser(
        description='Offline replay of the focus pipeline, gates off (see the module docstring).'
    )
    ap.add_argument('package', nargs='?', help='a magpie-debug zip')
    ap.add_argument('--cr3', help='a CR3 file instead of a package (read only)')
    ap.add_argument('--box', help='target box x0,y0,x1,y1 in image px (default: the camera AF box)')
    ap.add_argument('--mask', help='target subject mask PNG (full image size, or the crop of --box)')
    ap.add_argument(
        '--runtime-json', help='a JSON of runtime readings to compare with (flat or nested; keys as KEY_TABLE)'
    )
    ap.add_argument('--out', required=True, help='output folder (never inside the repository)')
    args = ap.parse_args(argv)
    out = os.path.abspath(args.out)
    repo = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if out == repo or out.startswith(repo + os.sep):
        sys.exit('--out must be outside the repository')
    os.makedirs(out, exist_ok=True)
    if not (args.package or args.cr3):
        ap.error('give a package zip or --cr3')

    warnings, sha_line, pk = [], '', None
    path, vals = args.cr3, None
    if args.package:
        pk = load_package(args.package, out)
        path = path or pk['cr3']
        if not path:
            sys.exit('the package has no raw/*.CR3')
        mf = pk['manifest'] or {}
        want = (mf.get('source') or {}).get('sha256')
        got = sha256_of(path)
        sha_line = (
            'cr3 sha256 ' + ('matches the manifest' if want == got else f'MISMATCH: manifest {want}, file {got}')
            if want
            else f'cr3 sha256 {got} (the manifest has none)'
        )
        if want and want != got:
            warnings.append('cr3 sha256 differs from the manifest')
        vals = dict(flatten(pk['frame'] or {}), **flatten(pk['burst'] or {}))
        vals.update(package_terms(pk['frame']))
        warnings += compare_versions(mf, current_versions())
    if args.runtime_json:
        with open(args.runtime_json) as f:
            vals = dict(vals or {}, **flatten(json.load(f)))
    for w in warnings:
        print('WARNING', w)
    if not os.path.isfile(path):
        sys.exit('no such CR3: ' + str(path))
    from field import boxbackend

    boxrow = boxbackend.analyse(path, raw=False, blur=False)
    target = read_target(args, pk, boxrow)
    print('target:', target[0], target[1], '-', target[3])
    R = replay(path, out, target, None, warnings, (pk['frame'] or {}).get('framenoise') if pk else None)
    st_dir = os.path.join(out, 'stages')
    R['stage_log'] = (
        sorted(
            (
                int(n[:2]),
                n[3:-5],
                json.load(open(os.path.join(st_dir, n))).get('ms'),
                json.load(open(os.path.join(st_dir, n))).get('error'),
            )
            for n in os.listdir(st_dir)
        )
        if os.path.isdir(st_dir)
        else []
    )
    nbad = summarise(out, R, vals, warnings, sha_line, target, path)
    print(open(os.path.join(out, 'summary.md')).read())
    print('mismatches:', nbad, '-> exit 0')
    return 0


if __name__ == '__main__':
    sys.exit(main())
