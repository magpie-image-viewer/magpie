# Handoff: RAW Edge Research, Spike S1 (Split-Green Steepness), and Findings

**Date**: 2026-10-07  
**Author**: Magpie / Eagle / Sparrow team  
**Status**: Spike S1 complete; Kill condition triggered; S2 (Edge Gated Cross) queued for next chat session.

---

## 1. Executive Summary

1. **Second Gemini Deep Research Report Triaged**:
   - The report's central recommendation—parametric edge width fitting via VARPRO with background slope, a-contrario orientation tests, and modal clustering—**failed completely** when probed on real Canon EOS R5 Mark II frames.
   - 95% of informative edges ($t \ge 60$) reject erf profiles ($\chi_r^2 > 1.6$, median $\chi_r^2 = 6.4$). Natural bird edges are not erf steps.
   - Parametric edge width does not rank burst frames (pair accuracy 0.53–0.78 vs **0.92** for $v1$ and **0.935** for JPEG).
   - **Salvaged ideas**:
     - Edge-gated cross-spectral power ($R_{\text{edge}}$ / masked $v1$).
     - A-contrario detection thresholding calibrated against sensor noise null ($z \ge 5$).
     - Camera maker-note verification (lens corrections Off in camera files).

2. **Spike S1 (Split-Green Steepness) Implemented & Benchmarked**:
   - Implemented in C++ PocketFFT within `sharplib` and wrapped in Python.
   - Evaluated over the full 839 graded frames of the 854 benchmark study (5,472 burst pairs) using 4 workers in 48.1 s (57.3 ms/frame).
   - **Verdict**: At ISO $\ge 6400$, burst pair accuracy dropped to **0.667** (matching $e1$'s collapse at 0.667–0.700, and far below $v1$'s **0.894**).
   - **Kill condition triggered**: Eagle's protocol required within-burst accuracy $\ge 0.80$ at ISO $\ge 6400$. S1 is rejected for burst ranking.
   - **Cause**: While the cross product $\nabla G1 \cdot \nabla G2s$ has zero noise expectation, per-pixel variance at ISO 6400–12800 swamps weak edge signals over sparse edge piece masks.

---

## 2. Benchmark Measurement Numbers (854 Study Dataset)

Dataset: 839 graded frames with user HUMAN grades, 47 bursts, 5,472 within-burst pairs.  
Output artifacts saved on scratch SSD: `/home/yaro/magpie-data/_scratch/rawnoise/es_steep/feat_steep854.csv`.

| Metric / Subset | Pairs / Frames | v1 (Cross-Band Ratio) | e1 (JPEG Steepness) | es_steep (Split-Green Arm A) | Naive Steep ($|\nabla L|^2$) |
|:---|:---:|:---:|:---:|:---:|:---:|
| **All ISO (Pair Acc)** | 5,472 pairs | **0.900** | 0.848 | **0.802** | 0.804 |
| **All ISO (AUC)** | 835 frames | **0.882** | 0.820 | **0.675** | 0.677 |
| **ISO 1600–5000 (Pair Acc)** | 4,570 pairs | **0.902** | 0.876 | **0.827** | 0.828 |
| **ISO 1600–5000 (AUC)** | 601 frames | **0.889** | 0.869 | **0.780** | 0.792 |
| **ISO $\ge$ 6400 (Pair Acc)** | 889 pairs | **0.894** | 0.700 | **0.667** | 0.679 |
| **ISO $\ge$ 6400 (AUC)** | 184 frames | **0.889** | 0.576 | **0.574** | 0.528 |

---

## 3. Code & Repository Changes Made

### In `sharplib/`
- **`include/sharp/rawsteep.h`**:
  Declared `sharp_rawsteep` struct, low-level `sharp_raw_split_green_steepness`, and Bayer mosaic convenience wrapper `sharp_raw_mosaic_split_green_steepness`.
- **`include/sharp.h`**: Included `sharp/rawsteep.h`.
- **`src/rawsteep.cpp`**:
  - 2D PocketFFT with reflect padding.
  - Fourier subpixel phase ramp shift of G2 onto G1 sensor coords ($\Delta r = -0.5, \Delta c = +0.5$ half-res px).
  - Exact Gaussian derivative filtering ($s_f = 0.7, s_c = 2.0$ half-res px).
  - Zero-noise-bias cross-gradient accumulation $Q_k = \nabla G1_k \cdot \nabla G2s_k$, naive comparisons, and $\sigma_{eq}$ recovery.
- **`tests/rawsteep_test.cpp`**: Added unit tests; verified noise-free step and low-contrast high-noise synthetic edges.
- **`CMakeLists.txt`**: Added `src/rawsteep.cpp` and test target. All 30 `ctest` passed (100%).
- **`python/sharplib.py`**:
  - Bound `sharp_raw_split_green_steepness` and `sharp_raw_mosaic_split_green_steepness` in `load()`.
  - Added `raw_split_green_steepness` and `raw_split_green_planes_steepness` Python wrappers.
  - Parity check vs Eagle reference script passed ($\Delta < 0.002$ px, 0.82 ms kernel time).

### In `magpie/`
- **`magpie/notes/eagle/proto/2026-10-07-spike-es-steep.py`**:
  End-to-end benchmark script executing S1 over 854 study dataset. Configured for bounded thread execution (4 workers).
- **Import isolation verified**: `python magpie/tools/check_imports.py` -> OK.

---

## 4. Permissions & Configuration Resolution

To unblock directory listing (`ls`, `find`) and avoid interactive permission prompts on restart, add the following to `~/.gemini/antigravity-cli/settings.json` (or `~/.gemini/config/config.json`):

```json
{
  "permissions": {
    "allow": [
      "run_command",
      "command(ls)",
      "command(find)",
      "command(python3)",
      "command(magpie/.venv/bin/python)",
      "command(git)",
      "command(cmake)",
      "command(ctest)"
    ]
  }
}
```

Or enable workspace command auto-approval:
```json
{
  "autoApprove": [
    "run_command",
    "view_file"
  ]
}
```

---

## 5. Subagents & Delegation Mandate for Next Session

- **Subagents defined** in `.agents/subagents/`:
  - `magpie`: Orchestrator (coordinates, reviews diffs, writes no production code).
  - `eagle`: Optics & sensor physics scientist (derives noise models, reviews KNOWLEDGE.md).
  - `sparrow`: Main developer (writes production/test code on branches, reports diffstats).
  - `woodpecker`: QA engineer (runs browser DevTools and HTTP regression tests).
  - `jay`: Architectural coherence validator.
- **Delegation rule**: Next session must strictly offload tasks to `sparrow` and `eagle` instead of running implementations in the main chat loop.

---

## 6. Recommended Next Step: Spike S2 (Edge Gated Cross)

Since S1 demonstrated that local gradient steepness cannot survive noise at ISO $\ge 6400$, the remaining viable candidate is **Spike S2 (Edge Gated Cross, `v1_edge`)**:
- **Concept**: Use $v1$'s Fourier cross-spectral band ratio ($S_{B2} / S_{REF}$ between G1 and G2s), but gate the spatial integration to pixels near edges ($z \ge 5$ dilated mask).
- **Why it solves the problem**: Gating only near edges cures flat-background dilution (where $v1$ scores soft on sharp birds against empty sky), while retaining $v1$'s massive spectral averaging that prevents high-ISO collapse.
- **Brief for next session**:
  1. Have **eagle** verify the band-masking formulation to avoid spatial Fourier leakage (band-pass in frequency domain first, mask in spatial domain second).
  2. Have **sparrow** implement the gated cross-spectrum in `sharplib` and run the 854 benchmark.
