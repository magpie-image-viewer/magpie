# Pre-capture and the Press Mark (2026-10-04)

Goal: show which frames of a burst were buffered before the full shutter press (Canon R5 Mark II, pre-capture on).

## Evidence and rule

- Pre-capture state: Custom Functions 2 (maker-note tag 0x0099), record 0x010c, fourth value. 768 = on, -3840 = off.
- Press marker counter gap g: the CameraInfo block (maker-note tag 0x000d, 4608 bytes) sits in the CTMD timed-metadata sample of the CR3, after the header that `field/cr3.py` reads. g = (u16 at byte 6 minus u16 at byte 4) mod 65536, as a signed number. Check: R52_2500 gives 4387 and 4450, g = 63.
- Mark = first index i >= 1 of a press with g[i] > g[0] and g[j] > g[0] for every j >= i.
- Press frame = max(0, mark - 3) for High+ and High, max(0, mark - 1) for Low. Uncertainty +-1 frame.
- Press split: gap to the previous frame above 2.5 times the burst's median interval (and at least 150 ms), or ContinuousDrive or the 0x010c value changes.
- Drive modes other than High+, High and Low have no measured offset: no press frame, the page shows "PRE" only.

## Marks per mode

Source of the first table: the job brief, from three cards (about 700 frames). Not re-measured here.

- Pre-capture on, long holds: High+ mark 19, High 18-19, Low 17.
- Pre-capture off: High and High+ mark 3, Low mark 1 (these presses carry no buffer).
- Quick presses: marks 2-5.
- Jolt check on High long holds: marks 15-17 (the gap rises later when the camera is jolted, which is why the rule uses the last drop below g[0]).

Measured here on one card (316 frames, 24 bursts), by group:

- High, pre-capture off: mark 3.
- Low, off: mark 1.
- High+, off: mark 3.
- High, on: 19 (long holds), 5 (quick presses).
- Low, on: 12 / 1 / 1 / 3.

Page check: R52_2500 press_idx 16, R52_2548 press_idx 16, quick press 2; R52_2341 (pre-capture off) has no indicator.

## Cost and cache

- `precap.read` does about 2 small preads per frame (first 16 KB of the CTMD sample, then 4 bytes if the IFD points further). No decode.
- `CACHE_V` f21 -> f22 (port onto main): rows gain `pc_on` and `pm_gap`, so the first load of every folder re-analyses everything (accepted by the user).

## Unverified

- Only one card was available here, not the brief's three.
- The Windows read path (lseek fallback when `os.pread` is missing) is untested.
- ORF and JPG files get no values and no indicator.
- The offsets (3 for High and High+, 1 for Low) are +-1 frame.
