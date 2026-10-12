# Plan for after the Pair Rating set (2026-10-13)

The user is rating the Pair Rating set (`magpie-data/pair-sets/rate-2026-10.json`). The work below waits until that set
is done; the full list of open items is in `notes/BACKLOG.md`.

## Decided by the user

- Stricter level cuts: yes. Ship them together with a weights refit of the fusion model on the Pair Rating picks
  (proposed defaults 0.75 / 0.45 / 0.10, strict preset 0.82; the current cuts are 0.67 / 0.34 / 0.10). Show each cut
  in px through the Blur Estimate. Bump MODEL_V and CACHE_V.

## Order after the set is rated

1. Re-rate burst 34 under the current Pair Rating build (pr6), at the end of the set.
2. Eagle check of the full pick set: the px scale, the discrimination step, and the sharp/slight boundary refit.
3. Weights refit plus the stricter cuts (above), with the subject veto switch.
4. Controlled capture session (`notes/2026-10-12-capture-protocol.md`), then analyse it; delete stack0929 after that.
5. Motion penalty in the fusion score: a policy choice for the user.
6. Detector recall on RAW renders (gate for the RAW-first plan).
7. Defocus Map revisit for subject masking.
8. RAW view speed: overlap the decode with the render and encode; overlap the dark-strip measure with the decode.
9. Future: Pair Rating in the main viewer, with the split compare merged into it.
