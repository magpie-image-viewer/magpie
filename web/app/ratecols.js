// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/ratecols.js - written by web/tests/ref_rate.py --cols from af_viewer, field/blurscale.py and
// field/focus_abs.py: the ratings file layout and the rating values. rate_check.mjs fails when they differ.
export const RATE_COLS = ["t", "path", "dir", "file", "rating", "shown", "band", "fa_p", "fa_tile75", "fa_tiles", "fa_hf", "fa_sn", "fa_ob", "fa_obn", "iso", "box_kind", "af_boxes", "es", "es_rel", "verdict", "burst", "model", "subj_box", "fa_s_conf", "fa_s_iou", "fa_s_off", "fa_s_cov", "fa_s_mask", "fa_s_tile75", "fa_s_tiles", "fa_s_hf", "fa_s_ob", "fa_s_obn", "fa_s_ob25", "fa_s_obz", "fa_s_bb", "fa_s_bbn", "fa_z_tile75", "fa_z_tiles", "fa_z_hf", "fa_s_bf25", "fa_s_bfn", "box_backend", "scale", "bs_limits", "bs_sharp_eff", "bs_airy_px", "bs_pitch_um", "bs_pitch_src", "bs_fl", "bs_fnum", "bs_fd_m", "bs_fd_src", "bs_ref", "miss_sharp_front_mm", "miss_sharp_back_mm", "miss_slight_front_mm", "miss_slight_back_mm", "miss_soft_front_mm", "miss_soft_back_mm", "grade", "tags", "focus_x", "focus_y", "mode", "source", "band_box.yolo", "p_box.yolo", "band_sub.yolo", "p_sub.yolo", "band_mix.yolo", "p_mix.yolo", "fa_sm_es_c50_best", "fa_sm_es_n50_best", "fa_sm_ob_q25_best", "fa_sm_es_c50_all", "fa_sm_es_n50_all", "fa_sm_ob_q25_all", "fa_sm_tiles_q", "fa_sm_tiles_total", "fa_sm_zone", "fa_sm_ms", "fa_sm_es_c50_raw", "fa_sm_es_n50_raw", "fa_sm_ob_q25_raw", "fa_sm_tiles_meas", "fa_sm_tiles_rej", "fa_sm_rej", "rmode", "size", "mtime"];
export const SCALE_COLS = ["scale", "bs_limits", "bs_sharp_eff", "bs_airy_px", "bs_pitch_um", "bs_pitch_src", "bs_fl", "bs_fnum", "bs_fd_m", "bs_fd_src", "bs_ref", "miss_sharp_front_mm", "miss_sharp_back_mm", "miss_slight_front_mm", "miss_slight_back_mm", "miss_soft_front_mm", "miss_soft_back_mm"];
export const LEVEL_KEYS = ["box.yolo", "sub.yolo", "mix.yolo"];
export const SOURCES = ["yolo"];
export const GRADE_KEYS = ["sharp", "slight", "soft", "verysoft"];
export const TAGS = ["motion", "wrongpart", "nosubject"];
export const LABEL_TAG_ORDER = ["nosubject", "wrongpart", "motion"];
export const SCALE_V = "v2";
export const MODEL_FA = "fa4h";
