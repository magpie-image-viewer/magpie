# Empty Target (`tg_state`) *(proposed)*

[Index](README.md) · code: `field/emptytarget.py` (`measure`, `decide`), `field/rawgate.py` (`features`, `score_frames`, `target_state`), `field/track.py` (`measure`) · version constants `GATE_V` `g18`, `CACHE_V` `c18`, track `VERSION` `t25`

## What it measures

Whether the target (the camera AF box, the user's box, a subject zone) holds any structure at all. The two green planes G1 and G2 see the same scene half a plane pixel apart, so the structure they share is scene, and the noise of each plane is independent. The real part of the cross spectrum of the two planes (G2 shifted onto the G1 grid), summed in three bands (coarse, mid, fine, 0.008 to 0.25 cycles per sensor px, the zero-frequency lines left out), is the variance of the shared structure with no noise bias. With the Frame Noise line of the frame each band gets a 3-sd lower bound L and upper bound U of its modulation (RMS shared structure over the mean level). The design and the numbers behind the threshold are eagle's: `notes/eagle/2026-10-18-no-detail-rule.md` and `notes/eagle/KNOWLEDGE.md` section 5aj.

## Rule

Detail when the largest L is at least 1.0 %. Empty when the largest U is below 1.0 %. Otherwise undetermined (too noisy to tell). Empty and undetermined frames are unrated; they leave the burst's terms and medians.

## Where it works and fails

Figures from eagle's note, not recomputed with `analysis-scripts/pairval/validate.py`: sky boxes read L at most 0.80 % (320 boxes, ISO 100 to 25600); real AF boxes read L at least 1.23 % (288); the judged crops of the pair sets read L at least 0.88 % (869 crops, one below 1 %). It fails by design where the target is small and the ISO high: the noise bound U stays above 1 % and the frame is *undetermined* (unrated), not rated. The runtime reproduces the prototype's L and U to 1e-15 on its synthetic cases and exactly on the real frames checked (burst R52_9823 to 9832: all seven single-box frames empty, U 0.23 to 0.36 %), and the 36 frames of three pair-set windows checked stay rated (L 26 to 48 %).
