# Parked: Burst Smear (owner, 2026-10-25)

> **Historical, not a current plan (2026-11-03).** The owner is not pursuing this parked burst-relative detector.
> The shipped single-frame smear cap remains in place. The observations below are retained as historical evidence,
> not proof that the underlying motion problem is solved. See [current status](../docs/STATUS.md).

Owner: "Park the burst smear for now. We'll revisit it later, let's get the sharpness nailed down."

State when parked:
- Design and prototype: `notes/eagle/2026-10-25-burst-smear-design.md`, `notes/eagle/proto/2026-10-25-burst-smear.py`
  (commit ba172a2). Owner allows a burst-relative smear detector (2026-10-25); the sharpness level stays one-shot.
- Card3 check: 8/8 owner-tagged smears, 1 false flag in 14 (2834, 1/8 s pan along bars), direction 9/9.
- Owner decisions already made: smeared frames never Sharp; the Soft edge is calibrated from owner grades, not the
  1.155 L conversion. Evidence so far: L_min about 8-12 px, L_soft not identified.
- Missing test: card2 full bursts (EOS_DIGITAL1 101EOSR5 / 102EOSR5 neighbours of the 55 graded picks), above all the 7
  eyes the box smear rule false-caps. Remount the card and copy the neighbours into a testset.
- Interim: the shipped box smear rule stays until this lands (it false-caps eyes; Blur Meter >= 40 px was the better
  one-frame detector on card2).

Restart steps: copy card2 neighbours; run eagle's prototype on them (pre-registered kill: > 2 false caps on owner-sharp
frames, or fewer hits than the Blur Meter on the same frames); then a sparrow build with the C++ port (tjdec DCT 1/8,
track.bg_shift, regdetail.register_frame, sharplib klt_core phase correlation).
