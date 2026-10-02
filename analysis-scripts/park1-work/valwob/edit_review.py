import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables

p = f'{PATHS.REPO}/AF-WOBBLE-VALIDATION.md'
s = open(p).read()
R = []
R.append(
    (
        """- **Pipeline code I did use:** from the repo's `af_bird.py`, only `read_cr3` (to read the embedded JPEG) and `apply`
  (the homography).""",
        """- **Pipeline code I did use:** from the repo's `af_bird.py`, only `read_cr3` (to read the embedded JPEG and the CR3
  header) and `apply` (the homography). The undocumented float tag 0x4058 was read the way `field/meta.py` reads it
  (word 1 as float32); `field/` was not edited.""",
    )
)
R.append(
    (
        """Strip-artefact share ≤ 7 %. Caveats: 53 % is 31–62 % over thresholds of 20–8 mm, and F1/F2 overlap, so there are 0.36 distinct events/s (`claim2.txt`, `claim2b.txt`, `artbound.txt`, `misc.txt`) |""",
        """Strip-artefact share ≤ 7 % from the bracket, and about 0 from the fine float tag 0x4058, whose own values alternate in 63 % of F1 windows vs 11 % elsewhere (section 8.1). Caveats: 53 % is 31–62 % over thresholds of 20–8 mm, and F1/F2 overlap, so there are 0.36 distinct events/s (`claim2.txt`, `claim2b.txt`, `artbound.txt`, `misc.txt`, `tagalt.txt`) |""",
    )
)
R.append(
    (
        """| 6 | EXIF FocusDistance lags the image by ~2 stills in CR3 (1 in batch 7, 0 in batch-15 JPEG); stall EXIF checks unaffected | 2-still lag **CONFIRMED**; batch-7/15 exceptions **REFUTED**; stall checks **CONFIRMED** | The lag is 2 stills in *every* batch, CR3 and JPEG M alike. The exceptions come from `exiflag.py` scoring all lags with a lag-0 fit. With the lag applied, the stall EXIF agreement stays at a median of 100 % (`lag.txt`, `samebin.txt`, `stall.txt`) |""",
        """| 6 | EXIF FocusDistance lags the image by ~2 stills in CR3 (1 in batch 7, 0 in batch-15 JPEG); stall EXIF checks unaffected | 2-still lag **CONFIRMED**; batch-7/15 exceptions **REFUTED**; stall checks **CONFIRMED** | The lag is the same in *every* batch, CR3 and JPEG M alike: 2.0 stills for the FocusDistanceLower/Upper bracket and 2.5 for the float tag 0x4058, which is sampled about half a frame later. The exceptions come from `exiflag.py` scoring all lags with a lag-0 fit. With the lag applied, the stall EXIF agreement stays at a median of 100 %; with the float tag every stall run agrees in ≥ 90 % of its stills (`lag.txt`, `samebin.txt`, `stall.txt`, `taglag.txt`, `taggain.txt`) |""",
    )
)
R.append(
    (
        """| – | Lead: EXIF timing differs between in-camera JPEG and CR3 | **REFUTED** | Same 2-still lag (`lag.txt`, `samebin.txt`) |""",
        """| – | Lead: EXIF timing differs between in-camera JPEG and CR3 | **REFUTED** | Same lag for both tags in CR3 and JPEG M (`lag.txt`, `samebin.txt`, `taglag.txt`) |
| – | 9 "demonstrable strip artefacts" (bracket FLAT although a reversal was predicted); ex3 "strip hopping" | **REFUTED** | The float tag moves 17–37 mm in every one of the 9 and alternates in 8. Ex3 zig-zags in the float by 10–14 mm; the strip roughly doubles it (`tagart.txt`) |""",
    )
)
R.append(
    (
        """  - The lens really steps back and forth on erratic flights. The lens-reported distance moves with the zig-zags
    every time it moves at all.""",
        """  - The lens really steps back and forth on erratic flights. The lens-reported distance moves with the zig-zags
    every time it moves at all.
  - A finer, undocumented lens-distance tag (0x4058) shows the same back-and-forth, at about the size of an ordinary
    tracking step.""",
    )
)
R.append(
    (
        """- **The two zig-zags:** (batch7, R52_1225…) and (batch7, R52_1482…). Their EXIF bin is constant over the whole perched
  sequence at either lag, so they are strip-only, as claimed.""",
        """- **The two zig-zags:** (batch7, R52_1225…) and (batch7, R52_1482…). Their EXIF bin is constant over the whole perched
  sequence at either lag, so they are strip-only, as claimed. The fine float tag agrees: at the lag its steps (−1, −2,
  +7, −5 mm) don't follow the strip's −11/+11/−12/+11 mm (`taggain.txt` (e)).
- **The float tag while perched:** SD 0.9–3.1 mm per sequence (median by batch), below the strip's 2.5–3.8 mm. The lens
  moves by 1–3 mm while perched, and part of the strip's SD is strip noise (`taglag.txt` (3)).""",
    )
)
R.append(
    (
        """**Ruling: CONFIRMED.** The in-flight zig-zags are lens motion, with ≤ 7 % strip artefacts. Quote the rates with their
threshold.""",
        """**The fine float tag agrees** (section 8.1):
- Its own values alternate (≥ 2 alternations of ≥ 3 mm) in 63 % [56, 72] of F1 episode windows, against 11 % in other
  box-on flight windows and 11 % perched.
- Its step size inside F1 windows is 0.57 × the strip's (median 11 vs 18 mm), the same ratio as for all 10–30 mm strip
  steps (0.62).
- It also moves 17–37 mm in each of the analyst's 9 "demonstrable strip artefacts".

**Ruling: CONFIRMED.** The in-flight zig-zags are lens motion. The strip-artefact share is ≤ 7 % from the bracket and
about 0 from the float tag. The strip does exaggerate small zig-zags on flat plateaus (ex3: about 2×). Quote the rates
with their threshold.""",
    )
)
R.append(
    (
        """- AF-BATCH13-VALIDATION §6 and AF-BATCH14-ANALYSIS §5 stand.
""",
        """- AF-BATCH13-VALIDATION §6 and AF-BATCH14-ANALYSIS §5 stand.

### 8.1 The undocumented float tag 0x4058 (coordinator's check)

`tag4058.py` → `tag4058_<batch>.json`; `taglag.py` → `taglag.txt`; `taggain.py` → `taggain.txt`; `tagalt.py` →
`tagalt.txt`; `tagart.py` → `tagart.txt`; `showtag.py`.

**Reading the tag.**
- I read word 1 of `Canon_0x4058` as a float32 (as `field/meta.py` does) for all 25,781 raws, with exiftool on the CR3
  header bytes and on the JPEG M files.
- It is present in every file.
- It lies inside the same still's FocusDistanceLower/Upper bracket in 81–93 % of stills.
- It moves in ~1 mm steps (14–31 % of still-to-still steps are exactly 0).

**Lag.** Tag at still i+k against the strip at still i. The score is the within-takeoff correlation, as the field agent
measured; residual SD and 3-still-change correlation agree.

| Tag | Batches | k = 1 | 1.5 | 2 | 2.5 | 3 | 3.5 |
|---|---|---|---|---|---|---|---|
| Float 0x4058 | 10–14 (CR3) | 0.960–0.969 | 0.979–0.983 | 0.987–0.989 | **0.992–0.994** | 0.986–0.990 | 0.978–0.986 |
| Float 0x4058 | 7 (CR3) | 0.933 | 0.970 | 0.978 | **0.985** | 0.970 | 0.956 |
| Float 0x4058 | 15 (JPEG M) | 0.971 | 0.987 | 0.992 | **0.995** | 0.989 | 0.983 |
| Bracket midpoint | 10–14 (CR3) | 0.938–0.958 | 0.962–0.980 | **0.953–0.977** | 0.961–0.980 | 0.941–0.958 | 0.943–0.958 |
| Bracket midpoint | 7 (CR3) | 0.869 | 0.933 | **0.922** | 0.944 | 0.904 | 0.908 |
| Bracket midpoint | 15 (JPEG M) | 0.947 | 0.973 | **0.967** | 0.978 | 0.961 | 0.962 |

- **Why the columns must be compared like with like.** A half-integer lag is the average of two neighbouring stills.
  That smooths the coarse bracket and raises its score for a reason unrelated to timing. So compare integers with
  integers and half-integers with half-integers.
- **Float: 2.5 stills.** Integers 2 and 3 score almost the same, and 2.5 beats both 1.5 and 3.5. This holds in every
  batch, CR3 and JPEG alike, and matches the field agent.
- **Bracket: 2.0 stills.** Integer 2 beats 1 and 3 by the same margin, and 1.5 ties with 2.5.
  - The field agent's "bracket 2.5 too" comes from testing only one half-integer lag (2.5), which gains from the
    smoothing.
  - At integers their own table also peaks at 2: r2 0.955–0.978 > r3 0.938–0.961.
- **The two tags are sampled about half a frame apart.** The float of still j is inside the bracket of still j−1 about
  as often as that of still j (0.78–0.92 vs 0.81–0.93), and less often inside that of still j+1 (0.69–0.86).
- **Which lag is right:** each tag has its own, 2.0 for the bracket and 2.5 for the float, 67–83 ms at 30 fps.
  - Both agents agree there is no CR3/JPEG difference.
  - The wobble analyst's 1 (batch 7) and 0 (batch 15) are wrong for both tags.

**Is the float a better lens trace?**
- **For slow or sustained lens behaviour, yes, clearly.** It correlates 0.99 with the strip (bracket 0.96), resolves
  ~1 mm, and is quieter than the strip while perched.
- **Stalls.** Share of stall stills at lag 2.5 where the float is closer to the strip-predicted than to the
  head-predicted value:
  - Batch 13 (4 runs): median 1.00, minimum 1.00.
  - Batch 14 (21 runs): median 1.00, minimum 0.90. With the bracket the minimum was 0.50–0.67.
  - The float puts the lens 51–86 mm (batch 13) and 37–73 mm (batch 14) behind the head's value in the runs.
  - The stall conclusions of AF-BATCH13-VALIDATION §6 and AF-BATCH14-ANALYSIS §5 are strengthened.
- **For frame-rate zig-zag, handle it with care.**
  - At its best lag of 2.5, the float's gain on F1 steps is +0.24 (+0.33 at lag 2), against +0.60 on ordinary steps.
  - Only 53 % of F1 steps are followed by ≥ 3 mm in the strip's direction, against 96 % of ordinary steps.
  - This is a sampling effect, not a missing oscillation. An F1 zig-zag alternates every still. Averaging two
    neighbouring samples, which is what the 2.5 interpolation does, cancels a period-2 signal. A sample taken half a
    frame away from the image catches the lens between positions.
  - The phase-free tests above show the oscillation is there, and at ordinary size: 63 % vs 11 % alternation, step
    ratio 0.57 vs 0.62.
  - For per-step direction the bracket, which is in step with the image (lag 2.0), is the better check: 119/119.
- **The analyst's "demonstrable strip artefacts" are real lens moves.**
  - In all 9 (bracket FLAT although the strip predicted a bin reversal), the float spans 17–37 mm, and it alternates
    in 8 of them.
  - Example (batch12, R52_2120–2123): strip 869/893/854/868 mm, float (lag 2) 933/960/924/938 mm.
  - Ex3 (batch11, R52_7181–7186), shown as "strip hopping": the float alternates three times by 10–14 mm (range 15 mm,
    against the strip's 33 mm).
  - These were real zig-zags inside one 70-mm bracket, roughly doubled by the strip.
  - So "EXIF FLAT" is not proof of an artefact. The artefact category (9 episodes, 55 stills, the X2b exclusion) is
    empty as far as the float can tell.
- **Recommendation:**
  - Use the float at lag 2.5 for trends, drift, stalls and perched steadiness.
  - For wobble, use it at integer lag 2 or with phase-free alternation counts, and keep the bracket for per-step
    direction.
  - The field tools' `fd_img` (the tag interpolated 2.5 frames later) will under-report frame-rate zig-zag for the
    same reason.
""",
    )
)
R.append(
    (
        """  5. F1 and F2 double-count 15 events.
  6. Wrong perched-window length in the report's "Not testable" list.""",
        """  5. F1 and F2 double-count 15 events.
  6. Wrong perched-window length in the report's "Not testable" list.
  7. "EXIF FLAT although a reversal was predicted" is taken as proof of a strip artefact. The fine float tag shows real
     17–37 mm lens moves in all 9 such episodes (section 8.1).
  8. Outside this report: the field tools' `fd_img` interpolates the float tag at 2.5 frames. That averages two stills
     and hides frame-rate zig-zag (section 8.1).""",
    )
)
R.append(
    (
        """  - EXIF bin reversals at the 2-still lag;""",
        """  - lens reversals in the float tag 0x4058 (lag 2.5 for drift, integer lag 2 or phase-free alternation counts for
    zig-zag), with the EXIF bracket at lag 2 as a cross-check. While perched the float's SD is 0.9–3.1 mm, so it can
    see a few-mm hunt that the bracket can't;""",
    )
)
R.append(
    (
        """python3 settings.py > settings.txt; python3 misc.py > misc.txt       # settings, old-page gain, cost, thresholds""",
        """python3 settings.py > settings.txt; python3 misc.py > misc.txt       # settings, old-page gain, cost, thresholds
python3 tag4058.py -j 4                          # float tag 0x4058 + bracket for every raw (CR3 header bytes), ~2.5 min
python3 -W ignore taglag.py > taglag.txt; python3 -W ignore taggain.py 2.5 > taggain.txt   # section 8.1
python3 -W ignore tagalt.py > tagalt.txt; python3 tagart.py > tagart.txt; python3 showtag.py BATCH FILE [before after]""",
    )
)
for a, b in R:
    assert s.count(a) == 1, a[:60]
    s = s.replace(a, b)
open(p, 'w').write(s)
print('applied', len(R))
