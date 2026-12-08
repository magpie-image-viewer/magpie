// SPDX-License-Identifier: LGPL-2.1-only
// web/engine/mw.cpp - the browser engine of Magpie: a thin C shim over crxfast for the WebAssembly build.
// It links crxfast (LGPL-2.1-only), so this file is LGPL-2.1-only too; the page that loads the module is not.
// Each call works on a file the worker mounted (WORKERFS in a browser, NODEFS in the Node check).
#include "crxfast/crxfast.h"
#include "crxfast/meta.h"
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

extern "C" {

// the open handle of a path, or null (crxfast_last_error says why)
crxfast_handle *mw_open(const char *path)
{
    crxfast_handle *h = nullptr;
    return crxfast_open(path, &h) == IC_OK ? h : nullptr;
}

void mw_close(crxfast_handle *h) { crxfast_close(h); }

const char *mw_last_error(void) { return crxfast_last_error(); }

// the crxfast_info of h as JSON text (malloc'd, the caller frees it with free), null on failure
char *mw_info_json(crxfast_handle *h)
{
    crxfast_info i;
    if (crxfast_get_info(h, &i) != IC_OK)
        return nullptr;
    char *s = (char *)malloc(2048);
    snprintf(s, 2048,
             "{\"raw_width\":%d,\"raw_height\":%d,\"cleft\":%d,\"ctop\":%d,\"cwidth\":%d,\"cheight\":%d,"
             "\"left_margin\":%d,\"top_margin\":%d,\"nbits\":%d,\"maximum\":%d,\"cfa_layout\":%d,"
             "\"canon_black\":[%d,%d,%d,%d],\"canon_white\":%d,\"cam_mul\":[%.9g,%.9g,%.9g,%.9g],"
             "\"cam_xyz\":[[%.9g,%.9g,%.9g],[%.9g,%.9g,%.9g],[%.9g,%.9g,%.9g]],\"iso\":%d,\"nplanes\":%d,"
             "\"tiles_x\":%d,\"tiles_y\":%d}",
             i.raw_width, i.raw_height, i.cleft, i.ctop, i.cwidth, i.cheight, i.left_margin, i.top_margin, i.nbits,
             i.maximum, i.cfa_layout, i.canon_black[0], i.canon_black[1], i.canon_black[2], i.canon_black[3],
             i.canon_white, i.cam_mul[0], i.cam_mul[1], i.cam_mul[2], i.cam_mul[3], i.cam_xyz[0][0], i.cam_xyz[0][1],
             i.cam_xyz[0][2], i.cam_xyz[1][0], i.cam_xyz[1][1], i.cam_xyz[1][2], i.cam_xyz[2][0], i.cam_xyz[2][1],
             i.cam_xyz[2][2], i.iso, i.nplanes, i.tiles_x, i.tiles_y);
    return s;
}

// the metadata JSON of crxfast_read_meta (flags: CRXFAST_META_PARTIAL | CRXFAST_META_MORE); *status gets the
// crxfast status (0 ok, 2 unsupported); malloc'd text or null
char *mw_meta_json(crxfast_handle *h, int flags, int *status)
{
    int32_t n = 0;
    int st = crxfast_read_meta(h, flags, nullptr, 0, &n);
    if (st != IC_E_SMALL && st != IC_OK && st != CRXFAST_META_UNSUPPORTED) {
        *status = st;
        return nullptr;
    }
    char *s = (char *)malloc((size_t)n + 1);
    *status = crxfast_read_meta(h, flags, s, n + 1, &n);
    if (*status != IC_OK && *status != CRXFAST_META_UNSUPPORTED) {
        free(s);
        return nullptr;
    }
    return s;
}

// the metadata JSON read from the file's header alone (crxfast_read_meta_path, as field/fastmeta.py): for a file
// crxfast_open refuses (a frame geometry it does not decode), so the frame still has its metadata. Status as above.
char *mw_meta_path_json(const char *path, int flags, int *status)
{
    int32_t n = 0;
    int st = crxfast_read_meta_path(path, flags, nullptr, 0, &n);
    if (st != IC_E_SMALL && st != IC_OK && st != CRXFAST_META_UNSUPPORTED) {
        *status = st;
        return nullptr;
    }
    char *s = (char *)malloc((size_t)n + 1);
    *status = crxfast_read_meta_path(path, flags, s, n + 1, &n);
    if (*status != IC_OK && *status != CRXFAST_META_UNSUPPORTED) {
        free(s);
        return nullptr;
    }
    return s;
}

// renders the box (x0, y0, x1, y1) of h into rgba (w * h * 4 bytes, alpha 255) with the given levels, white balance,
// matrix and tone LUT (CRXFAST_RENDER_LUT_N entries); prune: skip the Level 0 high-frequency subbands. Returns the
// crxfast status.
int mw_render_rgba(crxfast_handle *h, int x0, int y0, int x1, int y1, int prune, const float *black, float white,
                   const float *wb, const float *rgb_cam, const uint8_t *lut, uint8_t *rgba)
{
    crxfast_render_params p;
    memset(&p, 0, sizeof p);
    p.plane_mask = 15 | (prune ? CRXFAST_PRUNE_HF : 0);
    p.threads = 1;
    for (int k = 0; k < 4; k++)
        p.black[k] = black[k];
    p.white = white;
    for (int k = 0; k < 3; k++)
        p.wb[k] = wb[k];
    for (int k = 0; k < 9; k++)
        p.rgb_cam[k] = rgb_cam[k];
    p.lut = lut;
    int w = x1 - x0, hh = y1 - y0;
    // RGB8 into the last 3 w h bytes of the RGBA buffer, then spread forward to RGBA: pixel i is written to
    // [4i, 4i + 4), which stays below the next unread RGB byte w h + 3 (i + 1), so nothing is overwritten early
    uint8_t *rgb = rgba + (size_t)w * hh;
    ic_box box = { x0, y0, x1, y1 };
    ic_image out = { rgb, w, hh, (ptrdiff_t)w * 3, IC_U8, IC_RGB8 };
    int st = crxfast_render(h, &box, &p, &out);
    if (st != IC_OK)
        return st;
    size_t n = (size_t)w * hh;
    for (size_t i = 0; i < n; i++) {
        rgba[4 * i] = rgb[3 * i];
        rgba[4 * i + 1] = rgb[3 * i + 1];
        rgba[4 * i + 2] = rgb[3 * i + 2];
        rgba[4 * i + 3] = 255;
    }
    return IC_OK;
}

int mw_abi(void) { return crxfast_abi_version(); }
}
