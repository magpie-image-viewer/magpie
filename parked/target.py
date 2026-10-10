# SPDX-License-Identifier: GPL-3.0-or-later
"""PARKED, NOT WIRED (proposed): nothing in the viewer or the server imports this module since t15. It returned a box and
no levels, its multi-anchor bridging (several user anchors in one burst) was never fixed, and the page no longer calls it.
Kept as a record of the design.

Unified 5-layer target tracking engine combining global camera pan cancellation, foreground motion energy,
semantic/geometric proposals, rigid landmark subpixel alignment, and failure-gating state machine.

Executes a hierarchical pipeline per frame:
Layer 1: Global camera pan cancellation via 2D Fourier phase correlation on 1/QS grayscale frames (from Pan Diff).
Layer 2: Foreground motion energy and connected component blobs via pan-compensated differencing.
Layer 3: Geometric object proposals combining immutable user anchors, bipartite blob tracking, and YOLO detector priors.
Layer 4: Rigid landmark alignment with subpixel patch NCC, Shi-Tomasi structure tensor, and forward-backward drift gating.
Layer 5: Failure gating state machine with graceful fallback hierarchy:
         LOCKED_FEATURE (subpixel landmark, e_fb <= 2.5 px, NCC >= 0.65, #2ee06a green)
         -> HELD_BLOB (motion blob hull following, #35d4f0 cyan; NEVER aborts on head turns/pecks)
         -> BOUND_SEMANTIC (stationary hold relative to pan-compensated background, #a352ff purple)
         -> COAST_PAN (inertial projection with camera pan, #ff9a2e orange)
         -> LOST (coasting > 5 frames, corridor search, #9aa0a8 grey)
         -> REACQUIRED (rediscovered in corridor, #ff4fd8 magenta).

Multi-anchor bridging supports bidirectional spline/linear drift smoothing between user-edited keyframes.
"""

import math
import os
import time
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from field import cppbox, imgapi, motion, tjdec

TARGET_V = 1

# Layer 5 State Machine States
LOCKED_FEATURE = 'LOCKED_FEATURE'
HELD_BLOB = 'HELD_BLOB'
BOUND_SEMANTIC = 'BOUND_SEMANTIC'
COAST_PAN = 'COAST_PAN'
LOST = 'LOST'
REACQUIRED = 'REACQUIRED'

STATES = (LOCKED_FEATURE, HELD_BLOB, BOUND_SEMANTIC, COAST_PAN, LOST, REACQUIRED)

STATE_COLORS = {
    LOCKED_FEATURE: '#2ee06a',
    HELD_BLOB: '#35d4f0',
    BOUND_SEMANTIC: '#a352ff',
    COAST_PAN: '#ff9a2e',
    LOST: '#9aa0a8',
    REACQUIRED: '#ff4fd8',
}

STATE_CONF = {
    LOCKED_FEATURE: 1.0,
    HELD_BLOB: 0.75,
    BOUND_SEMANTIC: 0.85,
    COAST_PAN: 0.40,
    LOST: 0.0,
    REACQUIRED: 0.70,
}

V_KEEP = 0.8
MAX_COAST = 5
PATCH_TPL_SZ = 64
PATCH_SEARCH_SZ = 112
SEARCH_RADIUS = 24.0


def box_area(b: Tuple[float, float, float, float]) -> float:
    """Area of box [x0, y0, x1, y1]."""
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def box_center(b: Tuple[float, float, float, float]) -> Tuple[float, float]:
    """Center (cx, cy) of box [x0, y0, x1, y1]."""
    return ((b[0] + b[2]) * 0.5, (b[1] + b[3]) * 0.5)


def box_iou(b1: Tuple[float, float, float, float], b2: Tuple[float, float, float, float]) -> float:
    """Intersection over Union between two bounding boxes."""
    ix0 = max(b1[0], b2[0])
    iy0 = max(b1[1], b2[1])
    ix1 = min(b1[2], b2[2])
    iy1 = min(b1[3], b2[3])
    iw = max(0.0, ix1 - ix0)
    ih = max(0.0, iy1 - iy0)
    inter = iw * ih
    if inter <= 0.0:
        return 0.0
    a1 = box_area(b1)
    a2 = box_area(b2)
    union = a1 + a2 - inter
    return inter / union if union > 0.0 else 0.0


def clip_box(b: Tuple[float, float, float, float], W: int, H: int) -> Tuple[float, float, float, float]:
    """Clips box to [0, 0, W, H]."""
    return (
        max(0.0, min(float(W), b[0])),
        max(0.0, min(float(H), b[1])),
        max(0.0, min(float(W), b[2])),
        max(0.0, min(float(H), b[3])),
    )


def extract_salient_landmark(jpg: bytes, box: Tuple[float, float, float, float], W: int, H: int) -> Dict[str, Any]:
    """Evaluate candidate landmark (eye glint or Shi-Tomasi feature) within a bounding box.
    Returns dict(center=(lx, ly), score=float, type=str, saliency=dict).
    """
    bx = (
        int(max(0, math.floor(box[0]))),
        int(max(0, math.floor(box[1]))),
        int(min(W, math.ceil(box[2]))),
        int(min(H, math.ceil(box[3]))),
    )
    bw, bh = bx[2] - bx[0], bx[3] - bx[1]
    if bw < 16 or bh < 16:
        cx, cy = (bx[0] + bx[2]) * 0.5, (bx[1] + bx[3]) * 0.5
        return dict(center=(cx, cy), score=0.5, type='box_center', saliency={})

    crop = tjdec.decode_gray(jpg, bx, scale=1)
    if crop is None or crop.shape[0] < 16 or crop.shape[1] < 16:
        cx, cy = (bx[0] + bx[2]) * 0.5, (bx[1] + bx[3]) * 0.5
        return dict(center=(cx, cy), score=0.5, type='box_center', saliency={})

    # Priority 1: Fast Radial Symmetry Transform eye / glint detection
    try:
        r_max = min(24.0, max(4.0, min(bw, bh) * 0.3))
        eye = cppbox.eye_detect(crop, 2.0, r_max)
        if eye is not None and eye.score >= 35.0 and eye.contrast >= 18.0:
            lx = bx[0] + float(eye.x)
            ly = bx[1] + float(eye.y)
            return dict(
                center=(lx, ly),
                score=min(1.0, eye.score / 100.0),
                type='landmark_eye',
                saliency=dict(
                    has_glint=bool(eye.has_glint),
                    contrast=round(eye.contrast, 1),
                    radius=round(eye.radius, 1),
                    score=round(eye.score, 1),
                ),
            )
    except Exception:
        pass

    # Priority 2: Shi-Tomasi corner / high-contrast patch
    cx, cy = (bx[0] + bx[2]) * 0.5, (bx[1] + bx[3]) * 0.5
    px0 = max(0, int(round(bw * 0.5 - 16)))
    py0 = max(0, int(round(bh * 0.5 - 16)))
    px1 = min(crop.shape[1], px0 + 32)
    py1 = min(crop.shape[0], py0 + 32)
    patch = crop[py0:py1, px0:px1]
    try:
        sal = cppbox.patch_saliency(patch)
        return dict(
            center=(cx, cy),
            score=min(1.0, sal.min_eigenvalue / 10.0 if sal.is_trackable else 0.4),
            type='landmark_feature',
            saliency=dict(
                lambda_min=round(sal.min_eigenvalue, 2),
                rms_contrast=round(sal.rms_contrast, 2),
                is_trackable=bool(sal.is_trackable),
            ),
        )
    except Exception:
        pass

    return dict(center=(cx, cy), score=0.5, type='box_center', saliency={})


def discover_candidates(
    jpg: bytes,
    W: int,
    H: int,
    file_name: str,
    burst_greys: Optional[List[np.ndarray]] = None,
    frame_idx: int = 0,
    af_box: Optional[Tuple[float, float, float, float]] = None,
) -> Dict[str, Any]:
    """Unified candidate discovery: combines motion blobs, detected landmarks, and priors for magnetic snapping.
    Returns dict(file=file_name, width=W, height=H, candidates=[...]).
    """
    candidates = []
    cand_id = 1

    # 1. Motion Blobs (Layer 2)
    if burst_greys and len(burst_greys) >= 2:
        try:
            m_res = motion.track(burst_greys, W, H, seeds=[])
            blobs = [b for b in (m_res.get('blobs') or []) if b[0] == frame_idx and b[6] >= 20]
            for b in blobs:
                bx = (float(b[2]), float(b[3]), float(b[4]), float(b[5]))
                cx, cy = (bx[0] + bx[2]) * 0.5, (bx[1] + bx[3]) * 0.5
                c_score = min(1.0, max(0.5, float(b[7]) / 25.0))
                candidates.append(
                    dict(
                        id=f'cand_{cand_id}',
                        type='motion_blob',
                        box=[int(round(v)) for v in bx],
                        center=[round(cx, 1), round(cy, 1)],
                        score=round(c_score, 2),
                        velocity=[round(float(b[8]), 1), round(float(b[9]), 1)],
                        area=int(b[6]),
                        motion_blob_id=int(b[1]),
                    )
                )
                cand_id += 1
        except Exception:
            pass

    # 2. AF box candidate & landmarks inside AF box
    if af_box is not None:
        lm = extract_salient_landmark(jpg, af_box, W, H)
        candidates.append(
            dict(
                id=f'cand_{cand_id}',
                type=lm['type'] if lm['type'] != 'box_center' else 'af_box',
                box=[int(round(v)) for v in af_box],
                center=[round(lm['center'][0], 1), round(lm['center'][1], 1)],
                score=round(lm['score'], 2),
                saliency=lm['saliency'],
            )
        )
        cand_id += 1

    # 3. If motion blobs found, extract fine landmark within largest motion blob
    motion_cands = [c for c in candidates if c['type'] == 'motion_blob']
    if motion_cands:
        largest = max(motion_cands, key=lambda c: (c['box'][2] - c['box'][0]) * (c['box'][3] - c['box'][1]))
        lm = extract_salient_landmark(jpg, tuple(largest['box']), W, H)
        if lm['type'] == 'landmark_eye':
            candidates.insert(
                0,
                dict(
                    id=f'cand_{cand_id}',
                    type='landmark_eye',
                    box=[int(round(v)) for v in largest['box']],
                    center=[round(lm['center'][0], 1), round(lm['center'][1], 1)],
                    score=round(lm['score'], 2),
                    saliency=lm['saliency'],
                    motion_blob_id=largest.get('motion_blob_id'),
                ),
            )
            cand_id += 1

    return dict(file=file_name, width=W, height=H, candidates=candidates)


class TargetEngine:
    """Unified 5-Layer Target Tracker orchestrator."""

    def __init__(self, W: int, H: int, options: Optional[Dict[str, Any]] = None):
        self.W = W
        self.H = H
        self.options = options or {}
        self.prefer_landmark = self.options.get('prefer_landmark', True)
        self.enable_motion_hold = self.options.get('enable_motion_hold', True)

    def track_segment(
        self,
        read: Any,
        start_idx: int,
        stop_idx: int,
        step_dir: int,
        anchor_box: Tuple[float, float, float, float],
        anchor_lm: Optional[Tuple[float, float]],
        cam_pans: List[Tuple[float, float]],
        frame_blobs: Dict[int, List[Any]],
        trajectory: Dict[int, Dict[str, Any]],
        names: List[str],
    ) -> None:
        """Track along a directed frame index sequence [start_idx, ..., stop_idx).
        step_dir: +1 for forward, -1 for backward.
        """
        W, H = self.W, self.H
        bw = anchor_box[2] - anchor_box[0]
        bh = anchor_box[3] - anchor_box[1]
        cx, cy = (anchor_box[0] + anchor_box[2]) * 0.5, (anchor_box[1] + anchor_box[3]) * 0.5
        lx, ly = anchor_lm if anchor_lm is not None else (cx, cy)
        off_x = lx - cx
        off_y = ly - cy

        # Decode reference template patch from start frame
        jpg0, _, _ = read(start_idx)
        tpl_rad = PATCH_TPL_SZ // 2
        tx0 = max(0, min(W - PATCH_TPL_SZ, int(round(lx - tpl_rad))))
        ty0 = max(0, min(H - PATCH_TPL_SZ, int(round(ly - tpl_rad))))
        ref_patch = tjdec.decode_gray(jpg0, (tx0, ty0, tx0 + PATCH_TPL_SZ, ty0 + PATCH_TPL_SZ), scale=1)

        # Record start anchor state if not already set
        if start_idx not in trajectory:
            trajectory[start_idx] = dict(
                file=names[start_idx],
                frame_idx=start_idx,
                box=tuple(int(round(v)) for v in anchor_box),
                landmark=(float(lx), float(ly)),
                state=LOCKED_FEATURE,
                confidence=1.0,
                camera_pan=(0.0, 0.0),
                subject_velocity=(0.0, 0.0),
                active_layer='anchor',
                how='seed',
                score=100.0,
                layer_metrics=dict(ncc=1.0, fb_error=0.0, psr=10.0, blob_id=None, blob_iou=1.0),
                focus_tile=clip_box((lx - 32, ly - 32, lx + 32, ly + 32), W, H),
                ms={},
            )

        cur_cx = cx
        cur_cy = cy
        cur_lx = lx
        cur_ly = ly
        vx = 0.0
        vy = 0.0
        coast_count = 0

        curr_frame = start_idx
        while (step_dir > 0 and curr_frame < stop_idx - 1) or (step_dir < 0 and curr_frame > stop_idx + 1):
            next_frame = curr_frame + step_dir
            t_step0 = time.perf_counter()
            jpg_k, _, _ = read(next_frame)

            # Layer 1: Background Pan Vector between curr_frame and next_frame
            # cam_pans[k] is the shift of background from frame k-1 to k
            if step_dir > 0:
                bg_x, bg_y = cam_pans[next_frame]
            else:
                bg_f = cam_pans[curr_frame]
                bg_x, bg_y = -bg_f[0], -bg_f[1]

            # Motion prediction
            pred_cx = cur_cx + bg_x + vx
            pred_cy = cur_cy + bg_y + vy
            pred_lx = cur_lx + bg_x + vx
            pred_ly = cur_ly + bg_y + vy
            pred_box = (pred_cx - bw * 0.5, pred_cy - bh * 0.5, pred_cx + bw * 0.5, pred_cy + bh * 0.5)

            state = LOST
            how = 'lost'
            active_layer = 'lost'
            cand_lx = pred_lx
            cand_ly = pred_ly
            ncc_val = 0.0
            fb_err_val = 99.0
            psr_val = 0.0
            match_blob_id = None
            blob_iou_val = 0.0

            # Layer 4: Rigid Landmark matching via cppbox.patch_step
            patch_success = False
            if ref_patch is not None and ref_patch.shape[0] >= 16 and ref_patch.shape[1] >= 16:
                search_rad = SEARCH_RADIUS
                crop_dim = int(PATCH_TPL_SZ + 2 * search_rad)
                sx0 = max(0, min(W - crop_dim, int(round(pred_lx - crop_dim * 0.5))))
                sy0 = max(0, min(H - crop_dim, int(round(pred_ly - crop_dim * 0.5))))
                cur_crop = tjdec.decode_gray(jpg_k, (sx0, sy0, sx0 + crop_dim, sy0 + crop_dim), scale=1)

                if cur_crop is not None and cur_crop.shape[0] >= 16 and cur_crop.shape[1] >= 16:
                    try:
                        step = cppbox.patch_step(ref_patch, cur_crop, search_rad)
                        ncc_val = float(step.ncc)
                        fb_err_val = float(step.fb_error)
                        psr_val = float(step.psr)
                        if step.is_valid and ncc_val >= 0.65 and fb_err_val <= 2.5:
                            cand_lx = sx0 + cur_crop.shape[1] * 0.5 + float(step.dx)
                            cand_ly = sy0 + cur_crop.shape[0] * 0.5 + float(step.dy)
                            patch_success = True
                            state = LOCKED_FEATURE
                            how = 'landmark'
                            active_layer = 'landmark'
                    except Exception:
                        pass

            # Layer 5 Fallback Hierarchy
            if patch_success:
                coast_count = 0
                dx = (cand_lx - cur_lx) - bg_x
                dy = (cand_ly - cur_ly) - bg_y
                vx = V_KEEP * vx + (1.0 - V_KEEP) * dx
                vy = V_KEEP * vy + (1.0 - V_KEEP) * dy
                cur_lx = cand_lx
                cur_ly = cand_ly
                cur_cx = cur_lx - off_x
                cur_cy = cur_ly - off_y

                # Slow template update on high correlation
                if ncc_val >= 0.75:
                    ntx0 = max(0, min(W - PATCH_TPL_SZ, int(round(cur_lx - tpl_rad))))
                    nty0 = max(0, min(H - PATCH_TPL_SZ, int(round(cur_ly - tpl_rad))))
                    new_tpl = tjdec.decode_gray(jpg_k, (ntx0, nty0, ntx0 + PATCH_TPL_SZ, nty0 + PATCH_TPL_SZ), scale=1)
                    if new_tpl is not None and new_tpl.shape == ref_patch.shape:
                        ref_patch = new_tpl

            elif self.enable_motion_hold:
                # Layer 2 / Layer 3: Evaluate Foreground Motion Blobs
                k_blobs = frame_blobs.get(next_frame, [])
                best_blob = None
                best_iou = 0.0

                for b in k_blobs:
                    b_box = (float(b[2]), float(b[3]), float(b[4]), float(b[5]))
                    iou = box_iou(b_box, pred_box)
                    if iou > best_iou:
                        best_iou = iou
                        best_blob = b

                if best_blob is not None and best_iou >= 0.15:
                    # HELD_BLOB state: moving blob confirms bird body position
                    match_blob_id = int(best_blob[1])
                    blob_iou_val = best_iou
                    bcx = (best_blob[2] + best_blob[4]) * 0.5
                    bcy = (best_blob[3] + best_blob[5]) * 0.5

                    # Smooth transition onto blob center
                    cur_cx = 0.6 * pred_cx + 0.4 * bcx
                    cur_cy = 0.6 * pred_cy + 0.4 * bcy
                    cur_lx = cur_cx + off_x
                    cur_ly = cur_cy + off_y

                    # Velocity from blob velocity
                    blob_vx = float(best_blob[8]) * (1.0 if step_dir > 0 else -1.0)
                    blob_vy = float(best_blob[9]) * (1.0 if step_dir > 0 else -1.0)
                    vx = 0.7 * vx + 0.3 * (blob_vx - bg_x)
                    vy = 0.7 * vy + 0.3 * (blob_vy - bg_y)

                    coast_count = 0
                    state = HELD_BLOB
                    how = 'pdiff'
                    active_layer = 'motion_blob'

                elif ncc_val >= 0.40 and fb_err_val <= 6.0:
                    # BOUND_SEMANTIC: stationary hold or partial template match
                    cur_cx = pred_cx
                    cur_cy = pred_cy
                    cur_lx = pred_lx
                    cur_ly = pred_ly
                    vx *= 0.5
                    vy *= 0.5
                    coast_count = 0
                    state = BOUND_SEMANTIC
                    how = 'semantic'
                    active_layer = 'semantic'

                else:
                    # COAST_PAN: inertial coasting with camera pan
                    coast_count += 1
                    cur_cx = pred_cx
                    cur_cy = pred_cy
                    cur_lx = pred_lx
                    cur_ly = pred_ly
                    vx *= 0.8
                    vy *= 0.8

                    if coast_count > MAX_COAST:
                        state = LOST
                        how = 'lost'
                        active_layer = 'lost'
                    else:
                        state = COAST_PAN
                        how = 'coast'
                        active_layer = 'camera_pan'

            cur_box = (cur_cx - bw * 0.5, cur_cy - bh * 0.5, cur_cx + bw * 0.5, cur_cy + bh * 0.5)
            c_box = clip_box(cur_box, W, H)
            c_box_out = tuple(int(round(v)) for v in c_box) if state != LOST else None

            trajectory[next_frame] = dict(
                file=names[next_frame],
                frame_idx=next_frame,
                box=c_box_out,
                landmark=(float(cur_lx), float(cur_ly)) if state != LOST else None,
                state=state,
                confidence=STATE_CONF.get(state, 0.0),
                camera_pan=(round(bg_x, 1), round(bg_y, 1)),
                subject_velocity=(round(vx, 1), round(vy, 1)),
                active_layer=active_layer,
                how=how,
                score=round(ncc_val * 100.0, 1) if state == LOCKED_FEATURE else 75.0 if state == HELD_BLOB else 30.0,
                layer_metrics=dict(
                    ncc=round(ncc_val, 3),
                    fb_error=round(fb_err_val, 2),
                    psr=round(psr_val, 1),
                    blob_id=match_blob_id,
                    blob_iou=round(blob_iou_val, 3),
                ),
                focus_tile=clip_box((cur_lx - 32, cur_ly - 32, cur_lx + 32, cur_ly + 32), W, H)
                if state != LOST
                else None,
                ms=dict(step=1e3 * (time.perf_counter() - t_step0)),
            )

            curr_frame = next_frame


def track_burst(
    read: Any,
    n: int,
    anchors: List[Dict[str, Any]],
    options: Optional[Dict[str, Any]] = None,
    names: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Track target across a burst of n frames using the Unified 5-Layer pipeline.
    read(k) -> (jpg, W, H).
    anchors: list of dicts with 'frame', 'box', and optional 'landmark'.
    """
    t_start = time.perf_counter()
    if not anchors:
        raise ValueError('At least one anchor is required for target tracking')

    # Read frame 0 dimensions
    _, W, H = read(0)
    frame_names = names or [f'frame_{i}' for i in range(n)]

    # Layer 1 & 2: Pan Diff Global Pan and Moving Blobs
    greys = []
    for k in range(n):
        jpg_k, _, _ = read(k)
        g_k = tjdec.decode_gray(jpg_k, None, scale=motion.QS)
        greys.append(np.ascontiguousarray(g_k, dtype=np.uint8))

    m_res = motion.track(greys, W, H, seeds=[])
    steps = m_res.get('steps') or []
    cam_pans = [tuple(s.get('pan', [0.0, 0.0])) for s in steps]
    while len(cam_pans) < n:
        cam_pans.append((0.0, 0.0))

    all_blobs = m_res.get('blobs') or []
    frame_blobs: Dict[int, List[Any]] = {}
    for b in all_blobs:
        frame_blobs.setdefault(int(b[0]), []).append(b)

    engine = TargetEngine(W, H, options=options)
    trajectory: Dict[int, Dict[str, Any]] = {}

    # Sort anchors by frame index
    sorted_anchors = sorted(anchors, key=lambda a: int(a.get('frame', 0)))

    # Track segments between consecutive anchors
    for idx, anc in enumerate(sorted_anchors):
        f_idx = int(anc.get('frame', 0))
        box = tuple(float(v) for v in anc['box'])
        lm = tuple(float(v) for v in anc['landmark']) if anc.get('landmark') else None

        # If first anchor is not frame 0, track backwards from first anchor down to 0
        if idx == 0 and f_idx > 0:
            engine.track_segment(
                read,
                f_idx,
                -1,
                -1,
                box,
                lm,
                cam_pans,
                frame_blobs,
                trajectory,
                frame_names,
            )

        # Forward tracking to next anchor or burst end
        next_anchor_idx = sorted_anchors[idx + 1]['frame'] if idx + 1 < len(sorted_anchors) else n
        engine.track_segment(
            read,
            f_idx,
            next_anchor_idx,
            1,
            box,
            lm,
            cam_pans,
            frame_blobs,
            trajectory,
            frame_names,
        )

        # Multi-anchor bridging / linear spline smoothing between anchor idx and idx+1
        if idx + 1 < len(sorted_anchors):
            f_next = sorted_anchors[idx + 1]['frame']
            target_next_box = tuple(float(v) for v in sorted_anchors[idx + 1]['box'])
            tracked_next = trajectory.get(f_next)
            if tracked_next and tracked_next.get('box'):
                tr_box = tracked_next['box']
                dx = target_next_box[0] - tr_box[0]
                dy = target_next_box[1] - tr_box[1]
                span = f_next - f_idx
                if span > 1:
                    for mid_f in range(f_idx + 1, f_next):
                        frac = float(mid_f - f_idx) / float(span)
                        mid_tr = trajectory.get(mid_f)
                        if mid_tr and mid_tr.get('box'):
                            b = mid_tr['box']
                            mid_tr['box'] = (
                                int(round(b[0] + dx * frac)),
                                int(round(b[1] + dy * frac)),
                                int(round(b[2] + dx * frac)),
                                int(round(b[3] + dy * frac)),
                            )
                            if mid_tr.get('landmark'):
                                mid_tr['landmark'] = (
                                    round(mid_tr['landmark'][0] + dx * frac, 1),
                                    round(mid_tr['landmark'][1] + dy * frac, 1),
                                )

    # Assemble ordered frames list
    frames_list = [trajectory.get(k) for k in range(n)]

    return dict(
        version=TARGET_V,
        n=n,
        width=W,
        height=H,
        anchors=sorted_anchors,
        frames=frames_list,
        ms=dict(track=1e3 * (time.perf_counter() - t_start)),
    )
