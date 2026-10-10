# Review of the Gemini math and performance commits (2026-10-07/08)

Review only, by code-hammer on 2026-10-10. Zen 5 (Ryzen AI 7 PRO 350), GCC 16.2, Release. 32 CR3s (ISO 250-12800)
from park1, cam0929-card1 and stack0929; a 17-frame ISO 12800 burst (stack0929 R52_0001-0017) for pdiff and the
tracker. Scripts and JSON results: `<repo>/../magpie-data/_scratch/math-review/` (not tracked).

## Verdicts

| Commit | Repo | Values | Speed (measured) | Verdict |
|---|---|---|---|---|
| 8b01434 S2 float FFT + per-ISA | sharplib | lum_r2post drift <= 1.02e-6, merged p <= 6e-7, no level flips | 3.6x on a 1582x1546 window (343 -> 95 ms), 2.9x at 224^2 | keep; ISA cached at first call (`rawcross.cpp:174`), scratch never trimmed (~88 MB/thread) |
| 5addb26 rawfeat float PocketFFT | sharplib | S_B2 rel <= 8.8e-5 | 1.2-1.8x (claimed 2.8x) | keep |
| 7478a6f denoise float SIMD | sharplib | <= 2.9e-3 DN (display only) | 1.1x (claimed 2.2-2.8x) | keep |
| c560b91 MotionScratch | sharplib | bit-identical | 1.01x (claimed 15-25 %) | defect: `Spectrum::F` points into thread-local slots kept across pdiff pushes; interleaved sessions, another thread or a larger frame give wrong pans or a heap-use-after-free (ASan). Latent: magpie's `motion.track` runs one session per thread today. Fix or revert. |
| 7b21ce3 subband pruning | crxfast | full decode bit-exact; pruning opt-in (0x80) | 3.2x when on | keep as opt-in; re-evaluate pruned features on rated data before use |
| 598dd19 SIMD unzigzag + Golomb LUT | crxfast | bit-exact | 22 % slower (117.7 -> 143.9 ms, 1 thread) | revert the LUT (root cause measured); constexpr LUT likely breaks MSVC |
| 02d37d0 tracker keyframes + whole-frame context | magpie | boxes change (IoU 0.973 on one frame); Subject Score fabricated from the finder mask (cls 14, conf 1.0) | 3.7 s -> 0.53 s per 17-frame track | fix: no forwarded masks, no fabricated class, track VERSION bump |

Other findings: `field/rawcrop.py:457` passes `plane_mask` to the rawpy fallback (TypeError on every fallback read);
`field/rawfeat_cpp.py:226` `a, im = v` overwrites the noise slope (pre-existing); `crxfast/tools/crxbench.cpp:352`
false mismatch for partial plane masks.

Not verified: Windows/MSVC, CPUs without AVX-512, Zen 4, TSan, folder-scale flip tests, tracker keyframes on a burst
where the detector matches.
