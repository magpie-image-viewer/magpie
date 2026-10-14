# Plan: noise by shutter mode (mechanical, EFC, full electronic) (parked 2026-10-15)

Why: the user finds a possible noise penalty for electronic first curtain (EFC) "immensely interesting" and wants all three modes compared. EXIF ShutterMode: 0 mechanical, 1 EFC, 2 electronic.

Update (eagle, second session, `notes/eagle/2026-10-15-aperture-ab.md`): the penalty is on full electronic, not EFC. Image read variance b: electronic / EFC = 1.683, electronic / mechanical = 1.66, EFC / mechanical = 0.994 (ISO 12800-25600, same lens, aperture, shutter speed, CI +-0.001, all C-RAW, cap-on). The RF 70-200 gives electronic / mechanical 1.66 too. The earlier ladder claim 'EFC b +10 % over electronic' is CONTRADICTED; the ladder's electronic b matches this session, but its EFC b (9663) is 1.9x this session's EFC (about 5020). Check the ladder EFC frames' ShutterMode and drive tags before reusing that number.

What was known before (superseded):
- Earlier ladder cards: at f/2, EFC b about +9-10 % over full electronic (one night, one lens). `notes/eagle/KNOWLEDGE.md` 5w.
- The Frame Noise pool key already contains the shutter mode.
- First aperture A/B session (`notes/eagle/2026-10-15-aperture-ab.md`, KNOWLEDGE 5y): mechanical at ISO 6400/12800, electronic at 25600/51200, no EFC. Never compare across modes from that data.

Data for the check (read only, second SSD): the second aperture session, 411 frames, RF 50 f/1.4L VCM at 1/160 s, ISO 100/800/6400/12800/25600. ISO 12800 has EFC and electronic; ISO 25600 has all three modes. Eagle is analysing it (b per mode and ISO).

Still open: whether `a` shows the same factor (needs lit lossless frames); the ladder EFC tags; other bodies; ISO dependence below 800 (strip only).

Questions:
1. b (and the dark offset) per mode at each ISO, same lens, aperture and shutter speed. Is the EFC penalty constant, ISO dependent, or aperture dependent?
2. Mechanical vs electronic: separate from EFC.
3. Does a change too (needs flat-field lossless frames)?
4. Does the pool key already cover it, or do any readings (Band Ladder, Alias Map, Noise Gate) still assume one noise level across modes in a folder?

Needed captures (camera owner): lossless flat field and cap-on at ISO 12800 in all three modes, same aperture (f/2 and f/4), alternating order, 10 frames per cell; repeat on a second body if possible.

Decision it feeds: whether the pool key's shutter-mode part is enough, and whether a per-mode step is needed in the step-3 slope (a/ISO) fallback.
