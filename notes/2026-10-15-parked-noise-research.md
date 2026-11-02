# Parked: noise research (2026-10-15)

> **Historical, not a current plan (2026-11-03).** The owner is not pursuing this parked effort. Noise handling has
> changed since this note; round 4 was reviewed and a round 5 followed. The remaining sensor questions are not thereby
> answered. See [current status](../docs/STATUS.md) and [round-4 review](eagle/2026-10-15-gemini-high-iso-review-4.md).

The user parked the high-ISO noise and Gemini research here; "too deep into the research weeds". State and results:
`notes/eagle/2026-10-15-aperture-ab.md`, `notes/eagle/KNOWLEDGE.md` 5y, `notes/2026-10-15-shutter-mode-noise-plan.md`,
handoff `notes/2026-10-14-handoff-noise-slope-bugs.md`. Round 4 to Gemini: `notes/eagle/2026-10-14-gemini-high-iso-brief-4.md`;
its reply (`notes/eagle/2026-10-14-gemini-high-iso-answers-4.md`) is unreviewed.

Ideas to pick up later:
- The user's pointer (source: photonstophotos): the R5 II applies denoising to the RAW regardless of ISO. It would fit: `a`
  falls 0-1.4 % short of sqrt(b ratio) and rises about 2 % per doubling of signal; lag-1 correlation and the high-band PSD
  drop at high ISO. A purely spatial linear filter would scale a and b equally, so the denoise would have to be nonlinear or
  signal-dependent. Tests: lag-1 and high-band PSD versus signal on lit flats (sessions 3 and 5), the same at ISO 100-800
  lossless, cap-on versus lit. Kill: identical at every signal and ISO.
- DPRAW controlled capture (cap-on plus lit flat pair, ISO 12800, f/4, EFC, DPRAW On/Off, 5 each) for its effect on `a`.
- Octave-1 under-statement of about 8 % at ISO 51200 (sparrow's flag).
- Brief 5 to Gemini must correct the drive-mode claim in brief 4: it is Dual Pixel RAW, not drive mode.
