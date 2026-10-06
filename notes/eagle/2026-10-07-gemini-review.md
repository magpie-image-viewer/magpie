# Review: "Direct Bayer Domain Edge Sharpness Estimation" (Gemini deep-research report, 2026-10-07)

Reviewer: eagle. Source: a PDF from Gemini supplied by the user; treated as an untrusted proposal. Checks: against the
project record (`notes/eagle/KNOWLEDGE.md` and the notes it cites) and numerically on synthetic data
(`notes/eagle/proto/2026-10-07-split-green-edge.py`, checks 7 and 8).

## Verdict

Reject the estimator; keep two ideas. The report's core reading, normalised acutance g_max / C (blur sigma =
C / (sqrt(2 pi) g_max)), is the gradient-to-contrast ratio the project already measured as e3 (AUC 0.607) and as the
Defocus Map range ratio. Its noise claims for the cross-channel structure tensor are numerically wrong (by a factor of 2
in variance, and a false-alarm rate 34 times the stated one), the tensor's estimate saturates for sharp edges, the thin-
line branch cannot be reached, and the AUC table has no measured source. Its diagnosis of why global spectra fail (area
dilution, texture energy, median pooling over bokeh) is right and matches our record. The two ideas worth keeping (an
independent-noise split of G1 and G2, and pooling by the sharpest edges) are already in the record (v2, e2) and are
used, in a form that works, in the proposal `notes/eagle/2026-10-07-raw-edge-proposal.md`.

## Claim by claim

### Already tried here (with our result)
- G1 x G2 cross products cancel noise in expectation: v2 (G1xG2 cross spectrum), AUC 0.856, -0.023 vs v1; it removes
  false sharp on noise but goes nodetail on most real frames.
- Peak gradient / step contrast as a blur measure: e3 0.607, e3q 0.640; Defocus Map range ratio (sharplib), RAW
  Defocus Map 0.65.
- Local edge profiling with a ribbon along the normal and an erf model: e2 (0.62-0.67).
- Ignore flat zones with a "no detail" state: v2 states (detail / lowsnr / nodetail), Noise Gate.
- Extreme-order pooling: e2q6 (quantile pooling) 0.665; still at the JPEG-only floor in Fusion.

### Contradicted by our data or by a numerical check
- "var of the cross product under the null is sigma^4 / 8" (per pixel, central differences on independent planes):
  measured 0.251 sigma^4, derived 1/4 (each central-difference gradient has variance sigma^2 / 2; the product of two
  independent such variables has variance 1/4 sigma^4). The trace has variance 1/2. The gate is set a factor sqrt(2)
  too low.
- "P(false alarm) = 0.0013": measured P(lambda1 > the report's gate) = 0.045 per pixel on pure noise, 34 x the claim.
  The product g1 g2 has excess kurtosis 5.9, so Gaussian 3-sigma tails do not hold. Mean lambda1 on pure noise is
  +0.126 sigma^2: the largest eigenvalue of a zero-mean random symmetric matrix is biased positive, so "lambda fluctuate
  symmetrically around zero" is false for lambda1.
- "Coherence >= 0.65 rejects noise and texture": on pure noise P(coherence >= 0.65) = 0.70, and P(coherence > 1) = 0.61
  because the cross tensor is not positive semi-definite (eigenvalues can be negative, so (l1-l2)/(l1+l2) is unbounded).
  Combined gate pass rate on pure noise 0.029 per pixel; with 16384 pixels per 128 x 128 zone that is about 475 noise
  pixels before connectivity.
- "Avoids instability of non-linear fits; erf least-squares locks onto noise": the prototype's variable-projection grid
  fit with an independent fit plane recovers sigma 0.7-4.0 sensor px within 5 % from ISO 100 to 12800 on C = 800 edges
  (proto check 1) and matches the Cramer-Rao bound within a factor of about 1.5 (check 6). The instability the report
  describes comes from fitting on the plane used for detection (selection bias), not from non-linear fitting itself.
- "Median aggregation pulls scores toward background": true, and our e2 shows it, but the report's fix (P90 of acutance,
  weighted by CNR and length) favours crisp high-contrast clutter and long edges (bokeh rims are long and high contrast),
  and P90 of a ratio that saturates (below) cannot rank sharp edges.

### Wrong (mathematics or facts)
- sigma from lambda1: the structure tensor integrates the gradient over a Gaussian window (sigma_w 1 half px in the
  report); its eigenvalue is the window-averaged squared gradient, not g_max^2. Noise-free check (contrast 1): true
  sigma 0.20 / 0.35 / 0.50 / 0.75 / 1.00 half px read 1.10 / 1.14 / 1.20 / 1.33 / 1.50 (normal 0 deg). The estimate is
  sigma_hat^2 about sigma^2 + sigma_w^2 + discretisation: it saturates at about 1.1 half px, exactly where sharp vs soft
  must be decided (0.35-0.75 half px).
- Thin-line branch: a segment is kept only if the contrast C = |I_plus - I_minus| from the ribbon margins exceeds
  3 sigma_n. For a line both margins are the same background, so C = 0 and the segment is discarded before the symmetry
  test (S_profile about 0 means "line") runs (check 8: 0.0 DN). The branch is unreachable; thin wires on sky, the
  report's headline case, are dropped. The line width formula (second moment of the background-subtracted profile)
  is also unstable under noise: the (u - u_bar)^2 weight amplifies noise in the ribbon tails.
- "W_threshold scales with the noise baseline of the frame": as written it is L_min (C_min / sigma_noise)^2 = 6 * 3^2 =
  54, a constant. Since the weights are already CNR-normalised a constant is defensible, but the stated property is false,
  and with a 0.029 per-pixel gate pass rate on noise (above) random chains of 6+ pixels can pass it (not measured).
- "In-focus sigma about 0.70 sensor px = 0.35 half px" (45 MP, f/2.8), derived from the Airy disk: the number matches
  our derived floor (0.7-0.8 sensor px), but not by the report's route. The Airy core at f/2.8 has a Gaussian sigma of
  0.42 lambda N = 0.65 um = 0.15 sensor px; the 0.70 needs the pixel aperture (0.29) and the low-pass filter (about 0.5,
  inferred), which the report never names. Right number, missing derivation; it would be wrong at f/8 or on another body.
  The report then uses sigma_0 = 0.40 (not 0.35) in S_focus = 1 / (1 + (sigma / sigma_0)^2) and says S "approaches 1.0
  under slight aliasing"; S reaches 1 only at sigma = 0. With the tensor estimate saturating at about 1.1 half px (above),
  S_focus could never exceed about 0.12 in practice.
- AUC column: values for methods never run on our frames. No source; fabricated.
- Reference 17 ("unknown_url") carries most of the mathematical claims; several other references are forum threads and
  unrelated ML papers (art style classification, cross-domain distillation).
- "Computational budget of a few microseconds per patch": the user has dropped the CPU budget (2026-10-07): results first.

### Plausible and untested
- Contrast invariance of a width measure: correct in principle for a fitted sigma (the fitted sigma does not depend on
  C); not true for g_max / C under noise or saturation. Used in the proposal.
- Coherence-like rejection of texture: a reduced chi-square test of a 1-D edge model does this job better (proto check 5:
  texture at sigma 0.8 rejected at ISO 100 and 6400, chi2r 74 and 2.2).
- Edges vs lines as separate models: correct idea; the proposal fits both an erf step and a Gaussian ridge and keeps the
  lower chi-square.

### Correct Canon and optics facts in the report
- 45 MP full-frame pitch 4.39 um (R5 / R5 Mark II, Canon specifications).
- Airy diameter 2.44 lambda N (3.76 um at f/2.8, 0.55 um).
- G1 and G2 have independent noise (shot and read noise are per photosite). Not mentioned: the R5 Mark II Dark Strip shows
  a GxRB coherence floor (pattern noise), so cross-plane independence is not exact on that body.
- In-camera NR and sharpening distort the JPEG edge (true in general; the size on Canon bodies is not given).

## What the report misses
- The low-ISO failure in our round-3 picks (**human**): RAW spectral readings call soft textured zones sharp at
  ISO < 1600 (v1 agreement 0.07, n 14). A width measure that rejects texture addresses it; the report does not mention it.
- Motion blur: any orientation-pooled width reads a motion-blurred zone sharp from edges parallel to the motion.
- Sampling: G1 and G2 samples sit one sensor px apart along the diagonal; averaging them at the same index ("L" in the
  report's step 1) biases sigma by orientation (proto check 7: 0.80 true reads 0.95 / 0.80 / 0.95 / 1.08).
