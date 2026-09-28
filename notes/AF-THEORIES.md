# Theories for the bird takeoff test

These are the predictions to check once the CR3s from the bird-sim series arrive. They were written before seeing the data. They come from a brainstorm by a Fable agent, filtered by me.

The TS/A/D descriptions below are what the agent says Canon documents. I haven't checked them against the manual. A second, independent secondary source (a summary of Canon's own AF videos) agrees; `CANON-AF-GUIDE-NOTES.md` maps its claims onto this study's evidence.

## Background

- **TS (tracking sensitivity), per Canon:** − ("Locked on") keeps focus on the current subject when an obstacle crosses or the subject strays; + ("Responsive") lets AF jump to a new subject, or to one that moves suddenly.
- **A/D (accel./decel. tracking), per Canon:** + is for subjects that start, stop or change speed abruptly, at the cost of stability.
- **Both are described in terms of focus distance.** Neither is documented as controlling the detection box.
- **Speculative:** that TS also gates which subject the box goes to, and that A/D predicts sideways motion.

## Series and comparisons

| # | Setting |
|---|---|
| 1 | M TS −1 / A/D +1 |
| 2 | M TS +1 / A/D +2 |
| 3 | M 0 / 0 |
| 4 | M TS −1 / A/D +2 |
| 5 | M TS +1 / A/D +1 |
| 6 | Case Auto Standard |
| 7 | M TS +2 / A/D +2 |
| 8 | M TS −2 / A/D 0 |

- **1 vs 5:** only TS differs.
- **1 vs 4:** only A/D differs.

## Theories

| ID | Claim | Test | Prediction | Refuted if |
|---|---|---|---|---|
| T1 | **Null.** On a flat screen, TS and A/D change nothing. | 3 vs all; 1 vs 5; 1 vs 4 | Box on the bird about 100%, lag about 25 ms, focus distance constant in every series | Any series differs beyond run-to-run noise |
| T2 | **TS + lets the box switch** when the bird is weak (eye hidden, behind twigs). | {2, 5, 7} vs {1, 4, 8} | More "→ other bird" or "→ off" at TS +, at 150–300 ms and in takeoff types 4 and 5 | Second-bird rate equal, or higher at TS − |
| T3 | **TS − parks the box.** It holds the last position through the twigs, then snaps back. | Same as T2 | At TS −, lag spikes above 60 ms or box "off" at 150–300 ms, recovered by 350 ms | Lag during occlusion the same across TS |
| T4 | **A/D changes box timing**, if it predicts sideways motion. | 1 vs 4; 5 vs 2 | A/D +2 cuts lag by 1 frame or more in fast takeoffs, with more jitter (box ahead of the head, more head/body flicker) | Lag and jitter the same (which supports the distance-only reading) |
| T5 | **"Erratic" at TS +1 / A/D +2 is focus hunting**, not the box wandering. | {2, 7} vs {1, 8} | More focus-distance changes and soft frames, with the box still on the bird | Sharpness and focus distance flat |
| T6 | **Case Auto Standard behaves like Manual 0/0.** | 6 vs 3 | Indistinguishable | Auto differs |
| T7 | **Subject detection matters more than the case.** Head vs body box is driven by eye visibility alone. | All series | Head-box share and switch timing the same in every series | Any series changes the head/body split |
| T8 | **The extremes bracket the effects.** | 7, 8 vs the rest | 7 has the most switching and jitter; 8 holds best but recovers slowest after the twigs | Extremes match the middle |

## Why the old advice may fail outdoors but not here

A real bird takes off with a depth component, and the branch and twigs sit at a different distance. TS −1 treats the sudden defocus as an obstacle and holds, while A/D +1 underestimates a launch that reaches full speed in about 100 ms. The box can stay on the bird while the frames go soft.

On the screen, the bird, twigs and second bird are all at the same distance, so this can't happen.

## What this setup cannot show

- Depth prediction, lens drive speed, and obstacles at a different distance.
- **Sample size:** two takeoffs per type per series, so compare whole series (10 vs 10). Claims about a single takeoff type need several series pooled.
- **Drift:** shoot 0/0 first and last to check for it.

## Best-guess ranking (agent, low to moderate confidence)

- **This setup:** probably all within noise. If anything differs, TS −1 / A/D +1, 0/0 and Case Auto do best on avoiding the second bird, and TS +1 / A/D +2 and TS +2 / A/D +2 do worst.
- **Real takeoffs:**
  1. 0/0 or Case Auto Standard
  2. TS 0 / A/D +2
  3. TS −1 / A/D +1
  4. TS +1 / A/D +2
  5. The extremes

## Results: batch 2 (`cr3/batch2`, 3,640 stills, 164 takeoffs on the new scene)

**Scene:** second bird hopping and turning, foreground twigs, leafy background. **AF area:** Spot AF with whole-area tracking, Animals, eye Auto.

**Settings shot:**
- M TS −2 with A/D 0, +1 and +2;
- M TS −1 with A/D +1 and +2;
- M TS 0 with A/D +1 and +2;
- M TS +1 with A/D +1 and +2;
- M TS +2 / A/D −1;
- Case Auto Locked-on and Responsive.

Neither M 0/0 nor Case Auto Standard was shot on the new scene, so T6 is untested.

**Failure mode:** in every setting the box keeps following the bird, but falls behind.
- Before the twigs it trails the head by about 19 ms, the same as the first, easy run.
- From the first frame where twigs hide at least 30% of the bird, the lag jumps to about 74 ms. It keeps growing to 110–150 ms even after the bird is clear.
- At the same moment the box switches from head size (about 0.5 body heights) to body size (about 1.2).
- **First departures from the bird:** 114 were the box trailing, about 40 elsewhere, and 5 to the second bird. These counts include the Flexible Zone and batch 1 lines.
- The box stops overlapping the bird at a median of about 145 ms for fast takeoffs, 170 ms for medium, and 245 ms for slow.

**By tracking sensitivity** (first loss is the mean first moment with less than 25% of the box on the bird, with 95% bootstrap interval):

| Group | Takeoffs | First loss (ms) | Box ever on second bird | Of those, while main bird on screen |
|---|---|---|---|---|
| TS − (−2, −1, Auto Locked-on) | 89 | 193 [176–213] | 17 (19%) | 5 |
| TS 0 | 28 | 202 [167–250] | 5 (18%) | 1 |
| TS + (+1, +2, Auto Responsive) | 47 | 177 [161–201] | 10 (21%) | 4 |

**By accel/decel:**

| Group | Takeoffs | First loss (ms) |
|---|---|---|
| A/D ≤ 0 | 19 | 225 [170–293] |
| A/D +1 | 56 | 192 [172–218] |
| A/D +2 | 50 | 181 [166–202] |

**Second bird:** 32 of 164 takeoffs had the box land on it at some point. The median first hit was about 390 ms, mostly after the main bird had left the frame; only 10 were while the main bird was still on screen.

**Verdicts:**

| Theory | Verdict | Why |
|---|---|---|
| T1 (null) | Mostly holds | All group differences are within the intervals. TS + loses about 15 ms earlier than TS −, and A/D ≤ 0 holds about 40 ms longer than A/D +2. Both are suggestive, not significant. |
| T2 (TS + switches to the other bird) | Not supported | Second-bird rates are 18–21% in every TS group |
| T3 (TS − parks the box behind the twigs) | Not supported | Every setting behaves the same at the twigs: lag jumps and the box switches from head to body |
| T4 (A/D changes box timing) | Not supported | Lag at 200–300 ms is 105–108 ms in every A/D group |
| T5 (focus hunting) | Untestable here | Focus distance reads 5.41 m on every frame, and screen sharpness is 0.9–1.0 in every series |
| T6 (Case Auto Standard = 0/0) | Untested | Neither was shot on the new scene |
| T7 (subject detection dominates) | Supported | The head-to-body switch and lag jump come from the twigs in every setting. Head-box share before takeoff is about 80% everywhere, possibly lower at TS +1 (68–73%). |
| T8 (extremes bracket the effects) | Not supported | TS −2 and TS +2 fall inside the spread of the others |

**AF area:** batch 1 used Flexible Zone AF 2 and batch 2 used Spot AF. This isn't a confound: with whole-area tracking on, the AF area only decides the first acquisition, and tracking then uses the whole frame. The difference from batch 1 comes from the scene (twigs, second bird, busy background).

## Results: batch 3 (R52_4860–6525, M 0/0 and Case Auto Standard)

These two series were shot with the **second bird pinned** next to the main bird (the default page since batch 3). The files confirm it: the second bird's box position spread was about 340 px, against about 1,480 px before (5th–95th percentile).

| Series | Takeoffs | First loss (ms, 95% interval) | Lag 100–200 ms | Lag 200–300 ms | Box on the second bird |
|---|---|---|---|---|---|
| M 0/0 | 27 | 223 [182–267] | 45 | 129 | 78% (14 while the main bird was on screen) |
| Case Auto Standard | 35 | 218 [204–236] | 47 | 135 | 86% (16) |

- **T6 is supported:** Case Auto Standard behaves like 0/0.
- **These are the longest holds so far.** Batch 2 ranged from 161 ms (TS +1) to 181 ms (TS −1 / A/D +1).
- **The pinned second bird changed the scene.** Its capture rate rose from about 20% to about 80%, with most captures after 300 ms as the main bird leaves.
- **So the comparison with batch 2 is confounded.** Re-shoot TS −1 / A/D +1 and TS +1 / A/D +2 on the pinned-bird scene, 25–30 takeoffs each, before ranking the presets.

## Results: batch 4 (`cr3/batch3`, R52_6526–8710): four presets on the same pinned-bird scene

The old and current advice were re-shot on the same pinned-bird scene as 0/0 and Case Auto Standard. All 2,185 files decoded.

| Preset | Takeoffs | First loss (ms, 95% interval) | Lag 100–200 ms | Lag 200–300 ms | Box on the second bird | Median first second-bird hit |
|---|---|---|---|---|---|---|
| TS −1 / A/D +1 (old advice) | 40 | 224 [214–239] | 42 | 131 | 85% | 254 ms |
| M 0/0 | 27 | 223 [182–267] | 45 | 129 | 78% | 212 ms |
| Case Auto Standard | 35 | 218 [204–236] | 47 | 135 | 86% | 260 ms |
| TS +1 / A/D +2 (current advice) | 35 | 212 [207–218] | 41 | 132 | 89% | 296 ms |

**Old minus current advice:** +12 ms [−0, +28], less than half a frame at 30 fps. The gap comes from the slow (320 vs 302 ms) and looks-away (214 vs 200 ms) takeoffs. Fast takeoffs are identical (172 ms).

**"Erratic":** the current advice is not more erratic here.

| Preset | Box jitter while perched (body heights per frame) | Head/body box flips per takeoff |
|---|---|---|
| TS +1 / A/D +2 | 0.007 | 1.20 |
| TS −1 / A/D +1 | 0.022 | 1.48 |
| Case Auto Standard | 0.015 | 1.37 |
| M 0/0 | 0.004 | 1.15 |

**Verdicts, final for this setup:**

| Theory | Verdict | Why |
|---|---|---|
| T1 (null) | Holds | On one scene, the four presets are within 12 ms (under half a frame) on loss time. Lag and second-bird capture rate are the same. The batch 2 vs 3 gap was the scene change, not the settings. |
| T2 (TS + grabs the other bird) | Not supported | The capture rate is the same. The current advice actually takes the second bird *later* (median 296 ms vs 254). |
| T5 ("erratic" is focus or depth behaviour) | Indirectly supported | The box is no more erratic at TS +1 / A/D +2 on a flat target. Whatever makes it feel erratic in the field isn't the box tracking on a flat target. That points at depth prediction, which this setup can't exercise. |
| T6 (Case Auto Standard = 0/0) | Supported | – |
| T7 (subject detection dominates) | Supported | The twigs set the failure point: the box switches from head to body and the lag jumps, in every preset. |

**Bottom line:** on a flat screen, none of the Servo presets change how the camera tracks sideways. The difference between the old and current advice in the field must come from how they handle distance changes, which needs a real, moving subject.

## Results: turned-monitor trial (`cr3/batch_tmp_displaytilt`, 1,516 stills, 55 takeoffs)

**Setup:** the old flat layout (no focus strip), with the monitor turned about 27° (left side farther) and shot with an RF 50 mm f/1.4 at about 0.9 m. The bird flew up-right, so it approached the camera. Its head went from about 880 mm to 800 mm, against a depth of field of about 30 mm.

**Decoding:** the far-side corner squares were small, soft and dim. With the old absolute magenta test, 395 stills failed. A relative test decodes 1,480 of 1,516, with no change on the flat batches.

**On-screen speed** (fitted from the flight path; reads 1.00 ± 0.02 on batch 3): most takeoffs ran at about 0.8. Only 6 were at about 0.35, all at TS +2 / A/D +2.

**New finding: the box freezes.**
- In about 90% of takeoffs, from about 100–280 ms after takeoff, the AF box stays pixel-identical in every still while the bird flies on. The camera has lost the bird and left the box where it last had it.
- This happens in every batch: batch 3 (flat screen) shows 85–91% of takeoffs, at a median of 210–244 ms.
- So much of the growing "trailing lag" in the earlier batches (to 100–150 ms) was the box frozen, not following slowly. The analyser now reports frozen boxes separately and leaves them out of the lag.
- **It isn't tied to the full press.** Takeoff lands at about frame 5 of each burst and the full press at about frame 15 (15-frame pre-capture window). The freeze comes at frames 8–12, inside the pre-capture buffer.
- **Even at speed 0.35** the box froze in 4 of 6 takeoffs, at 100–230 ms.
- **Focus follows the box, not the bird.** Once the box freezes, the lens-reported distance stays at the freeze spot (for example 0.92–0.97 m) while the head closes to about 810 mm, well outside the depth of field.

**Correction (after batch 4):** the first version of the "frozen" rule also counted a box that was merely one frame late in the first stills of the flight. The rule now needs the box unchanged for at least two stills after takeoff, with the bird at least half a body length away from where the box last moved. With that rule, batch 3 shows 68–77% of takeoffs freezing, at a median of 240–276 ms. The 90% figure above used the old rule.

## Results: batch 5 (`cr3/batch4`, 2,486 stills, 89 takeoffs): turned monitor, current layout

**Setup:**
- The current layout: birds on the left, horizontal takeoff, twigs off, focus strip.
- Monitor turned −25° (right side nearer), so the bird **approached** the camera, about 950 mm → 850 mm while crossing.
- RF 50 mm at f/1.4–1.6, depth of field about 30–35 mm.
- On-screen speed 1.02 for every series. All stills decoded, and the focus strip read in every still with a bird.
- AF area varied (Spot, Expansion, Flexible Zone 1) with whole-area tracking on, so it isn't a factor.
- 11 Case Auto Standard takeoffs were flown with folded wings (R52_0602–0909), listed separately. The user ruled flight pose irrelevant: the camera has to track whatever the bird does.

| Preset | Takeoffs | Box off the bird (ms, 95%) | Box lag 100–300 ms | Box froze | First out of focus (ms, 95%) | In focus 0–300 ms | Focus lag |
|---|---|---|---|---|---|---|---|
| TS +1 / A/D +2 (current advice) | 14 | 305 [236–355] | 48 ms | 57% (median 244 ms) | 214 [152–267] | 58% | 42 ms |
| Case Auto Standard, folded wings | 11 | 287 [199–334] | 50–55 ms | 82% (372 ms) | 146 [118–167] | 68% | 45 ms |
| Case Auto Standard | 31 | 277 [253–300] | 50–58 ms | 48% (332 ms) | 180 [144–217] | 64% | 39 ms |
| TS −1 / A/D +1 (old advice) | 33 | 274 [251–295] | 37–53 ms | 58% (264 ms) | 218 [180–254] | 64% | 47 ms |

- **The second bird no longer takes the box** (1 of 89 takeoffs). It sits behind the takeoff now, at the perch distance.
- **The box follows the bird with a 40–55 ms lag**, then freezes late in the crossing in about half the takeoffs.
- **The lens focuses where the box is, not where the bird is.** From 150 to 300 ms, focus minus box distance has a median of 0 to −3 mm (typical size 6–7 mm). Focus minus head distance is +14 to +18 mm, and box minus head is +19 to +20 mm. So the focus error is the box's lag: the box sits on a part of the path the approaching bird has already left, and the lens puts focus exactly there.
- **So the bird goes soft because of the box, not the lens drive.** Focus is behind the bird (it's approaching) by about +2 depths of field at 200–300 ms.
- **Old vs current advice:** out of focus first at 218 vs 214 ms, in focus 64% vs 58%, focus lag 47 vs 42 ms. All within the intervals: no difference.

**Verdicts with real depth (approaching bird):**

| Theory | Verdict | Why |
|---|---|---|
| T1 (null) | Holds, now with depth | No preset changes loss time, box lag, focus lag or share in focus beyond the intervals |
| T4 (A/D changes timing) | Not supported | Box lag and focus lag are the same at A/D +1 and +2 |
| T5 ("erratic" is focus or depth behaviour) | Not supported here | The lens follows the box within a few mm in every preset. Nothing erratic in focus. |
| New | Supported | The limit is how fast subject tracking moves the box (40–55 ms behind), not focus prediction. TS and A/D act on focus, and focus already does what the box tells it. |

**Not yet shot:** the bird flying away (monitor turned the other way), and more TS +1 / A/D +2 takeoffs (only 14).

## Results: bird flying away (`cr3/batch4` R52_2714–3816, and `cr3/batch4_more_tilt`)

The scene was mirrored (`x`), so with the monitor unchanged the bird flew **away** from the camera. Only Case Auto Standard was shot. All stills decoded, including 258 at a steeper 38° turn.

| Case Auto Standard | Takeoffs | Head distance, perched → 250–300 ms | Box lag 100–300 ms | Focus − box | Focus − head | In focus 200–300 ms | First out of focus | Focus lag |
|---|---|---|---|---|---|---|---|---|
| Towards the camera, −25° | 31 | 978 → 904 mm | 50–58 ms | −2 mm | +18 mm (behind) | 41% | 180 ms | 39 ms |
| Away, −25° | 41 | 865 → 945 mm | 24–39 ms | −6 mm | −23 mm (in front) | 19% | 200 ms | 52 ms |
| Away, −38° | 10 | 870 → 990 mm | 27–46 ms | −8 mm | −31 mm (in front) | 10% | 148 ms | 47 ms |

- **The error changes sign with direction,** as the box-lag explanation predicts: behind an approaching bird, in front of a receding one.
- **Receding is worse even though the box lags less.** The lens also stops short of the box (−6 to −8 mm, against 0 to −3 when approaching), so the two errors add up.
- **The time lag stays about the same (40–50 ms), while the error in mm grows with how fast the distance changes.** At 38° the bird recedes 1.5× faster, and the error grows from −23 to −31 mm. A fixed delay turns a faster change of distance into a bigger miss.
- **Setup:** the 38° turn decodes as reliably as 25° and gives a bigger distance change. Use it for the preset comparison.

**Next:** TS −1 / A/D +1 and TS +1 / A/D +2 flying away at 38°. Receding is where the lens falls short of the box, and that's A/D's job.

## Results: presets flying away (`cr3/batch5`, 1,332 stills, 49 takeoffs)

The old and current advice flying away (mirrored scene, monitor about −26°, f/1.4, speed 1.02). All stills decoded. Compared with the Case Auto Standard takeoffs flying away at −25° in `cr3/batch4`.

| Flying away | Takeoffs | Box off the bird (ms) | Box lag 100–300 ms | Focus − box | Focus − head, 150–300 ms | In focus 200–400 ms | First out of focus (ms) | Focus lag |
|---|---|---|---|---|---|---|---|---|
| TS −1 / A/D +1 (old advice) | 25 | 295 [272–312] | 24–40 ms | −7 mm | −28 mm | 15% | 183 [166–209] | 58 ms |
| TS +1 / A/D +2 (current advice) | 24 | 307 [277–332] | 30–40 ms | −6 mm | −22 mm | 31% | 180 [162–199] | 52 ms |
| Case Auto Standard | 41 | 308 [291–325] | 24–39 ms | −6 mm | −23 mm | 27% | 200 [180–220] | 52 ms |

Per-takeoff differences in the share in focus at 200–400 ms (bootstrap over takeoffs):
- current − old: **+16 points [0, +31]**, borderline;
- Case Auto − old: +12 [−4, +26];
- current − Case Auto: +4 [−12, +20].

The median focus error differences are within the intervals (current − old +0.6 DOF [−0.6, +1.8]).

- **Box tracking is the same in all three.** They lose the bird at the same time with the same lag. The first frame out of focus is at the same time, about 180–200 ms.
- **The difference is in how well focus recovers later in the flight.** At 300–400 ms, 60% of stills are in focus with the current advice, against 20% with the old. The old advice falls furthest in front of the receding bird and stays there.
- **Approaching, the three presets were the same.** Flying away is where the old advice starts to lag. That matches its field reputation for losing a bird that launches away.
- **Can't separate TS from A/D:** the old and current advice differ in both. TS −1 / A/D +2 flying away would show whether A/D +2 alone closes the gap.

**Bottom line so far:**
- Every preset is limited by the box lagging the bird by 40–55 ms, which focus copies. That puts the bird soft from about 180–220 ms after takeoff whatever the setting.
- Flying away, TS −1 / A/D +1 recovers worst (borderline significant). TS +1 / A/D +2 and Case Auto Standard do equally well.
- Nothing seen here supports the current advice being "erratic": box jitter, head/body flips and focus behaviour were no worse than the other presets.

## Results: TS −1 / A/D +2 flying away (`cr3/batch6`, 584 stills, 21 takeoffs)

Same setup as batch 5 (mirrored, monitor about −27°, f/1.4, speed 1.01). All stills decoded. This setting differs from the old advice only in A/D, and from the current advice only in TS.

| Flying away | Takeoffs | Box off the bird (ms) | First out of focus (ms) | In focus 100–200 / 200–300 / 300–400 ms | In focus 200–400 ms | Focus − head, 150–300 ms | Focus lag |
|---|---|---|---|---|---|---|---|
| TS −1 / A/D +1 (old advice) | 25 | 295 [272–312] | 183 [166–209] | 46% / 13% / 20% | 15% | −28 mm | 58 ms |
| **TS −1 / A/D +2** | 21 | 320 [303–342] | 181 [173–192] | 54% / 16% / 53% | 26% | −21 mm | 47 ms |
| TS +1 / A/D +2 (current advice) | 24 | 307 [277–332] | 180 [162–199] | 54% / 23% / 60% | 31% | −22 mm | 52 ms |
| Case Auto Standard | 41 | 308 [291–325] | 200 [180–220] | 57% / 19% / 53% | 27% | −23 mm | 52 ms |

Share in focus at 200–400 ms, per-takeoff bootstrap:
- **A/D +1 → +2 (at TS −1): +11 points [−3, +25]**;
- TS −1 → +1 (at A/D +2): +5 [−11, +21];
- TS −1 / A/D +2 vs Case Auto Standard: 0 [−16, +15].

- **Most of the old advice's deficit when flying away comes from A/D +1, not TS −1.** Raising only A/D to +2 recovers late focus (300–400 ms: 20% → 53%) and brings the focus error and lag in line with the current advice and Case Auto. Changing TS from −1 to +1 after that adds little.
- **Neither step is significant on its own,** but the direction is consistent: the old advice's focus lags furthest behind the receding bird, and A/D +2 fixes most of it.
- **Box tracking is the same for all four:** loss time, box lag and the first soft frame (about 180–200 ms) don't change.

**Overall conclusions (turned monitor, approaching and receding):**
1. **The limit is subject tracking.** The box trails the bird by 40–55 ms and focus copies the box, so the bird goes soft about 180–220 ms after takeoff whatever the Servo setting.
2. **Approaching:** no difference between presets.
3. **Receding:** A/D +1 lags and recovers worst. A/D +2, at TS −1 or +1, and Case Auto Standard do equally well. The best-supported advice from this test: **A/D +2, with TS −1 or +1 as you prefer (or just Case Auto Standard).**
4. **"Erratic":** not seen with TS +1 / A/D +2 in any measure (box jitter, head/body flips, focus). If it happens in the field, it's probably something this screen can't reproduce, such as real backgrounds at other distances pulling focus.

## Results: A/D sweep and TS with twigs (`cr3/batch7`, 2,947 stills, 112 takeoffs)

All flying away (mirrored, monitor −25° to −30°), 50 mm f/1.4 (the first 17 A/D −2 takeoffs at f/1.6; the in-focus measure scales with depth of field, so this barely matters). All stills decoded. Two parts:
- **A/D sweep:** TS 0 with A/D −2, 0 and +2, no twigs.
- **TS sweep:** A/D 0 with TS −2, 0 and +2, twigs on. The clean TS 0 / A/D 0 run is the no-twig control.

### A/D: no effect over the full range

| TS 0, no twigs | Takeoffs | In focus 100–200 / 200–300 / 300–400 ms | In focus 200–400 ms | Focus − head | Focus − box | Focus lag |
|---|---|---|---|---|---|---|
| A/D −2 | 24 | 56% / 23% / 39% | 26% | −28 mm | −5 mm | 55 ms |
| A/D 0 | 27 | 60% / 10% / 34% | 16% | −30 mm | −3 mm | 54 ms |
| A/D +2 | 11 | 58% / 27% / 39% | 30% | −25 mm | −6 mm | 53 ms |

Depths are medians over 100–300 ms.

- **A/D +2 − A/D −2, in focus 200–400 ms: +4 points [−22, +32].** Focus lag differs by −2 ms [−10, +7].
- **The result isn't monotonic:** A/D 0 does worst, and the two extremes are equal.
- **Focus lag, the most direct measure of how far the lens anticipates depth, is the same at every A/D level (53–55 ms).**
- **Consequence: the batch 6 A/D result (+1 → +2 gave +11 points [−3, +25]) was most likely noise.** Clean runs vary by about ±10 points between sessions: TS 0 / A/D 0 here is as low as the old advice was in batch 5. **Conclusion 3 above is withdrawn:** this test gives no grounds to prefer any A/D value.

### Focus follows the box in every setting

In all nine flying-away series (batches 5–7), the lens sits within 0–6 mm of the box's depth. The whole focus error, 25–39 mm in front of the head, is the box trailing the bird along the path. Neither TS nor A/D changes how the lens follows the box. What these settings could change is only which subject the box is on.

### TS: higher TS lets go at a twig

Crossings count as any part of the bird behind a twig, starting with the box on the bird (`af_compare.py`; `--twig-occl 0.4` for the old flat layout).

| A/D 0, twigs | Takeoffs | Crossings | Box on bird while at the twig | Box on bird right after the twig | Box on bird 200–300 / 300–400 ms |
|---|---|---|---|---|---|
| TS −2 | 14 | 16 | 64% | **38%** (6/16) | 38% / 38% |
| TS 0 | 16 | 18 | 73% | 22% (4/18) | 37% / 26% |
| TS +2 | 15 | 16 | 56% | **0%** (0/16) | 32% / 22% |
| TS 0, no twigs (control) | 27 | – | – | – | 45% / 46% |

- **TS −2 vs +2, box on bird right after the twig: 6/16 vs 0/16, Fisher p = 0.018.** TS −2 vs 0 and TS 0 vs +2 aren't significant on their own (p = 0.46 and 0.11), but the ordering is monotonic.
- **The old flat-screen twig data agree:** TS −1: 75%, TS +1: 67%, TS +2: 44%. Pooled, TS ≤ −1 vs TS +2 gives p = 0.009.
- **Once the box leaves the bird at a twig, it never comes back, at any TS.** It freezes where it lost the bird.
- **Twigs cost tracking at TS 0:** box on bird at 300–400 ms drops from 46% without twigs to 26% with them.
- **Caveat:** the twigs cross the path at about 150–300 ms, which overlaps the ordinary loss at about 260–300 ms. The TS comparison is fair because every TS run had the same twigs, but "right after the twig" includes some ordinary losses.

### What each setting does (this test)

- **Tracking sensitivity** decides whether the box holds the bird when something passes in front of it. **Lower TS holds on; +2 let go at every twig crossing.** This matches Canon's description. In clean takeoffs with nothing crossing, TS makes no difference.
- **Accel/decel tracking:** no measurable effect from −2 to +2 on focus lag, focus error or box tracking when the bird accelerates away in depth. Two possible reasons: A/D may matter only for larger, real-world speed changes in depth (the screen gives tens of millimetres, not metres), or it may not matter here because focus is dictated by the box.
- **The limit stays subject tracking.** The box trails the bird and the lens copies the box.

**Revised advice for takeoffs:** use **low TS (−1 or −2)** when there are branches or leaves between you and the bird. A/D doesn't matter in this test, so leave it where you like it. Case Auto Standard is equivalent in clean takeoffs; it wasn't tested with twigs.

## Validation (2026-09-23)

An independent re-analysis of all folders is in `AF-VALIDATION.md`, and the revised findings are in `AF-FINDINGS.md`. Main corrections to these notes:
- **The batch 7 TS twig result** is significant within its session, but the session was shot in TS order. It shows only in slow and medium takeoffs. The pooled p = 0.009 reused batch 7 data.
- **Focus-error mm figures above leave out frozen stills.** With every still included, the misses are about 30–50% larger.
- **The focus strip has a measurement floor of about ±5 mm,** so the "lens stops short of the box when receding" (−6 vs −2 mm) is within it.
- **`cr3/batch3` holds only TS −1/A/D +1 and TS +1/A/D +2.** The M 0/0 and Case Auto Standard flat-screen series are no longer on disk.
- **Batch 7 has 107 takeoffs,** not 112.

## Results: A/D on erratic flights (`bird-sim2.html`, `cr3/batch10`–`batch12`)

Erratic mode (all five flight types), mirrored page, monitor turned about −32° to −35°, RF 50 mm f/1.4, TS 0. The bird ranged about 920–1,200 mm in depth, about 7 depths of field. Every still decoded (9,594). The three settings were shot as consecutive runs, not interleaved:

| A/D | Folder | Takeoffs | Turn |
|---|---|---|---|
| −2 | batch10 | 18 | −35° |
| 0 | batch11 R52_5291–9214 | 42 | −34° |
| +2 | batch11 R52_9215–0072 + batch12 | 42 | −32° |

| A/D | Box on bird | First loss | Froze | In focus, all | In focus, box on bird (type-balanced) | Depth lag (DOF/2) | Settled after a depth turn |
|---|---|---|---|---|---|---|---|
| −2 | 93% | 3.1 s | 28% | 68% | 73% (72%) | −0.27 | 496 ms |
| 0 | 86% | 2.5 s | 38% | 58% | 67% (67%) | −0.23 | 542 ms |
| +2 | 94% | 3.1 s | 19% | 61% | 65% (65%) | −0.14 | 530 ms |

**Contrasts** (in focus, box on bird, per-takeoff bootstrap):
- **+2 vs −2:** −8 points [−15, +1];
- **0 vs −2:** −6 [−14, +3];
- **+2 vs 0:** −2 [−8, +4].
- **The two A/D +2 parts agree:** +5 [−3, +12].

**Focus error along the new direction of travel after a turn in depth** (DOF/2 units, box on the bird; − = still on the old side):

| Time after the turn | A/D −2 | A/D 0 | A/D +2 |
|---|---|---|---|
| 100 ms before | −0.33 | −0.31 | −0.29 |
| 0–100 ms | −0.66 | −0.78 | −0.91 |
| 100–200 ms | **−1.07** (45% in focus) | **−1.26** (37%) | **−1.33** (36%) |
| 200–300 ms | −0.39 | −0.32 | −0.42 |
| 300–400 ms | −0.15 | +0.13 | +0.34 |

**Focus − head along the direction of travel, by depth speed** (box on the bird):

| Depth speed | A/D −2 | A/D 0 | A/D +2 |
|---|---|---|---|
| 150–300 mm/s | −4 mm | −2 mm | −2 mm |
| 300–450 mm/s | −6 mm | −8 mm | −8 mm |
| 450+ mm/s | −14 mm | −20 mm | −14 mm |

**Reading:**
- **At moderate speeds, erratic flight is tracked well in every setting.** The box stays on the bird for 86–94% of the flight, usually until it leaves the screen, and trails it by only 20–25 ms. The straight takeoffs lose the bird within about 300 ms because of their speed and acceleration, not because of direction changes.
- **A/D doesn't make focus react faster to a turn in depth.** In every setting, focus stays on the old side for about 200 ms (worst at 100–200 ms, when only 36–45% of stills are in focus), then catches up and overshoots slightly at 300–500 ms. The dip is, if anything, a little deeper at higher A/D.
- **The miss grows with depth speed the same way at every A/D,** about 15–25 ms of effective lag.
- **The only nominal difference favours A/D −2** (8 points more in focus than +2, interval just touching zero). But it was the first and smallest run, in its own session at a 3° steeper turn. Treat it as "A/D +2 is not better", not "−2 is better".
- **This confirms the batch 7 result on a much harder, more relevant motion:** across −2 to +2, accel/decel tracking has no measurable effect on the R5 II's focus here.

**Correction (Fable review, `AF-FABLE-REVIEW.md`, checked):**
- **The "8 points more in focus at A/D −2" is an artefact of depth of field.** The camera sat at different distances in different sessions: median head distance was 1,043 mm at A/D −2 (DOF 36.6 mm), 967 mm at A/D 0 (31.4 mm) and 894 mm for most of A/D +2 (26.8 mm).
- **Measured in mm, the order reverses or vanishes.** Share of stills within 15 mm of the head: 64% / 66% / 71%; median miss 10.4 / 10.3 / 9.3 mm. (Those are box-on-bird, not-frozen flight stills.)
- **Report distance and DOF for every series from now on,** and compare across sessions in mm, not DOF units.

**The one lead:**
- **Focus overshoots past abrupt mid-air stops (stop-go and hover types) more at A/D +2:** +4.5 / +3.6 / +9.8 mm at 0–200 ms, and it takes about 200 ms longer to settle.
- Within batch 11 at the same distance, +2 vs 0 is +12 mm [+5, +19], but that rests on only 4 stops.
- It fits Canon's description (more aggressive at speed changes, less stable), but it is only a lead: the sessions weren't interleaved and the counts are small.

## Results: batches 13–15, the wobble study and field tools (2026-09-24)

Details, numbers and validations are in `AF-FINDINGS.md` F23–F29 and in the per-batch reports. This entry records how the theories moved.

**A/D (batches 13, 14):**
- **Erratic flights, interleaved (batch 13):** A/D −2 and +2 are equivalent on sharpness (±5 points / ±5 mm). The batch 11 overshoot-at-stops lead is dead. Settle time can't be measured on this page.
- **Dart stall test (batch 14):** −2 stalled 14/44 vs +2 7/45. The direction held, but the result isn't significant once the 5-flight blocks are respected.
- **New reading (fresh review):** a "stall" is not a random lens hang. It is the lens overshooting nearer than a sharp near-side depth reversal and then lagging as the bird recedes. The continuous post-reversal lag is 10–18 mm worse at −2, the same sign in batches 11, 13 and 14, and it reproduces with the lens's own focus distance instead of the dot strip.
- **Where it stands:** consistent with Canon's description of A/D (response to abrupt speed changes), but post hoc on the same flights. It's a lead to test with a reversal-rich stimulus and per-flight alternation.
- **Revised theory:** A/D does not change box tracking or steady-state lag. If it does anything on this screen, it changes how fast the lens predictor gives up its old velocity after a reversal.

**TS (batch 15):**
- The interleaved retest of the batch 7 twig result found no TS effect (71% vs 62% held, p = 0.60), and it excludes the batch 7 size. The twig theory ("TS + lets the box go at an obstacle") is not supported for obstacles drawn in the bird's plane.
- Canon's TS use case (an obstacle at a different distance) remains the untested version.

**Wobble (user's observation: AF wobbles when glare or moiré shows on the IPS panel):**
- Real in-flight lens dither exists at every setting, about 0.36 episodes/s.
- The moiré is a symptom of focus sitting on the screen plane, not a trigger: wobble starts from defocus. The perched bird is steady, at least in ~0.2 s pre-capture windows.
- Head/body box flicker (about 7/s) is real, but it isn't shown to drive the wobble.

**Method:**
- Canon tag 0x4058 gives the lens focus distance to ~1 mm per frame. It lags the image by 2.5 stills; the 5 cm bracket tags lag by 2.0.
- In-camera M JPEGs are adequate for these tests, at 3.6× smaller files.
- `af_field.py` now handles real-life CR3s. Its sharpness score only works within a burst; culled keepers can't compare settings.
