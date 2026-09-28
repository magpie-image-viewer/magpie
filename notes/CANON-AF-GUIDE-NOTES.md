# Canon AF guide vs this study's evidence

**Source:** "Canon EOS R System Autofocus Master Guide". The user's file is `~/Downloads/Canon EOS R System Autofocus Master Guide.docx`, plus a shorter summary pasted into chat.
- It is an AI-written summary of Canon USA's *Behind The Shot* AF videos (Rudy Winston, Steve Brazill) and manual excerpts, covering R5/R6/R3/R8/R7/R5 II/R1.
- **It is a secondary source.** Nothing in it has been checked against the R5 II manual. Where it is marked "consistent" below, that means our data agree with it, not that it is verified.

Reviewed 2026-09-24. Only the parts that bear on this study are kept; movie AF, MF aids, Eye Control AF, registered people and Action Priority are not relevant.

## Claims relevant to our questions

| Guide claim | Our evidence | Status |
|---|---|---|
| **Tracking sensitivity** controls how long AF stays on the subject when an obstacle passes in front (− = locked on, + = responsive). The guide lists TS −1/−2 as the "ignore obstacles" preset. | **Screen:** obstacles drawn in the bird's plane showed no TS effect (F25), which doesn't test the claim. **Park:** the lens toggles to clutter at another distance while the box stays on the bird (FIELD-PARK1-ANALYSIS §7), which is exactly the case TS is for. TS −2 vs +2 on it is being tested (field primary + lens/box analyses). | Consistent in mechanism; effect untested so far |
| **Accel./decel. tracking** + = response to sudden stops, starts and speed changes ("erratic motion" preset A/D +1/+2). | A/D −2 lags more after sharp depth reversals (F24, a lead). Equivalent on ordinary erratic flight (F23). | Consistent (lead) |
| **Flexible Zone AF** focuses on the **nearest subject with detail** inside the zone. | Jay burst 101EOSR5/R52_1170–1182 (WAT off, Flexible Zone 1): body box on the jay (~32 m), lens held steadily on a mossy branch in front (24–25.6 m) that crossed the zone. | Consistent (one burst) |
| **Whole-area tracking On:** after acquisition, tracking uses the whole frame. **Off:** only the active AF points. | Standing assumption (memory: with WAT on, the AF area only matters for first acquisition). | Consistent |
| **Spot AF** is not more accurate; it samples less, so it struggles with moving and low-contrast subjects. **1-point / Expand** sample more and cope better with low light and low texture. | Park: Spot AF in 4,082 frames, Flexible Zone 1 in 3,307. With WAT on it only affects first acquisition. Whether Spot acquires dark or low-texture birds worse is being checked in the box analysis. | Untested |
| **Padlock AF areas** (R5 II / R1): Spot, 1-point and Expand with a padlock force tracking off, so AF stays inside the box without drifting to other subjects. | Not used in any test. | Untested; a candidate for birds in clutter |
| **Case Special** (R5 II Servo characteristic): tuned for subjects behind obstacles such as nets (badminton, volleyball). | Never shot. Birds behind twigs or in bushes resemble that case. | Untested; a candidate for birds in clutter |
| **Lens drive when AF impossible = Stop focus search:** stops long lenses racking end to end when badly out of focus. | Park: set to Continue in all 7,389 files. **0 search sweeps** among 36 wide lens excursions (§7). The "pulsing" is toggling to clutter, not search. | Guide's scope (end-to-end racking) doesn't match what we saw; low-priority check |
| **Switching tracked subjects** (Locked on ↔ Responsive) is a setting separate from TS. | Park: "On Subject" in all files, so no contrast is possible. It may govern box jumps to other birds or objects. | Untested |
| **Animal detection** tracks eyes, faces and bodies. On newer bodies it falls back eye → face → head → body. | Screen: head ↔ body box flicker ~7/s (F26). Park: box class and flicker are being analysed. | Consistent in kind |
| **Servo first / second image priority** (accuracy vs speed). | Park: "Equal Priority" in all files. | Constant, untested |

## Discrepancies and cautions

- **The guide's "Case 1–4" table is from older bodies** (EOS R5 / R3 and the DSLRs). The R5 II offers Case Auto / Case Manual (TS, A/D) / Case Special, which is what the pasted summary says. The TS/A/D values in the table are still a useful reading of what each parameter is for.
- **"Registered People Priority (R3 …)":** as far as I know it arrived with the R1 / R5 II. Not relevant here.
- **The mechanism wording is loose.** For example, Spot AF "gathers less light" means it samples fewer pixels.

## What this adds to the test list

1. **Birds in clutter, TS −2 vs +2:** already the park primary. The guide's description of TS makes it the right first test.
2. **Case Special vs Case Manual (TS −2 / A/D +2), on perched birds in twigs/bushes.** Measure lens excursions away from the bird (≥ 1 DOF) with the box on it, plus blind sharpness.
3. **Padlock (tracking off) Expand AF vs whole-area tracking + detection, on perched birds in clutter.** Does keeping AF inside a small area stop the pulls to clutter? Caveat: per the Zone AF rule, a twig crossing the area can still win.
4. **Spot vs 1-point/Expand for first acquisition of dark birds (WAT on).** The box analysis is checking the existing data first.
5. **Lens drive Stop vs Continue:** low priority, predicted null.
