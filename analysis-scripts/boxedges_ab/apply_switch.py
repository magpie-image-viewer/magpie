# THROWAWAY spike helper (sparrow-boxedges-ab): insert the MAGPIE_ES_LEGACY_OFFSET0 switch into a
# sharplib kernels_impl.inl. Usage: python apply_switch.py <path to sharplib src/kernels_impl.inl>.
# The inserted block is the "-" side of sharplib a93b1e7 (offset-0 tiles for es_q50/es_q75/es_max).
import sys

p = sys.argv[1]
s = open(p).read()
a = "        /* legacy es_q50 / es_q75 / es_max: sample across overlapping grids */\n        struct LTileRec {"
b = "        f.tiles = (int)tv.size();\n        f.tiles_total = tiles_total;"
assert s.count(a) == 1 and s.count(b) == 1
new = '''        /* SPIKE SWITCH (throwaway): MAGPIE_ES_LEGACY_OFFSET0=1 restores the pre-a93b1e7 offset-0 block */
        static const bool es_legacy_offset0 = [] {
            const char *e = std::getenv("MAGPIE_ES_LEGACY_OFFSET0");
            return e && e[0] == '1';
        }();
        if (es_legacy_offset0) {
        /* legacy es_q50 / es_q75 / es_max: the tiles of grid offset 0 only (the fa4 equivalence rests on them) */
        spans(ncx, x1 - x0, 0, sx);
        spans(ncy, y1 - y0, 0, sy);
        for (const auto &ry : sy)
            for (const auto &rx : sx) {
                tiles_total++;
                const size_t nl = gather(cell_l, lk.data(), lv.data(), rx.first, rx.second, ry.first, ry.second);
#if SHARP_KERNEL_DEBUG
                /* debug: the offset-0 tile that feeds es_q50 / es_q75 / es_max, with its candidate counts and value */
                const size_t lt_i = dc->legacy.size();
                dc->legacy.push_back({x0 + rx.first * CS, y0 + ry.first * CS, std::min(x0 + rx.second * CS, x1),
                                      std::min(y0 + ry.second * CS, y1), (int)nl, 0, NAN});
#endif
                if ((int)nl < P.min_cand) continue;
                /* the strongest 10 % gradients: everything from the 90th-percentile position up */
                top_values(tk.data(), tvv.data(), nl, sel);
#if SHARP_KERNEL_DEBUG
                dc->legacy[lt_i].nsel = (int)sel.size();
#endif
                if ((int)sel.size() < P.min_edge_px) continue;
                f.edge_px += (int)sel.size();
                tv.push_back(quantile_sorted(sel, 0.5));
#if SHARP_KERNEL_DEBUG
                dc->legacy[lt_i].value = tv.back();
#endif
            }
        } else {
'''
s = s.replace(a, new + a)
s = s.replace(b, "        }\n" + b)
open(p, "w").write(s)
