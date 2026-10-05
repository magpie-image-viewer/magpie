# Checkpoint: Follow target vs Rating mode (2026-10-05)

Validator: jay. Scope: the Follow target (L) and the Rating mode (M) in the viewer page, their inputs and consumers, the coupling between them, and the docs that describe them. Base commit: `771507b` on main (read only). No previous checkpoint note exists.

The user's question: "review the follow vs rating logic, they seem interlinked now and do the same thing more or less, should we create better separation or merge them?"

All `path:line` references below are to `viewer/index.html` unless another file is named. They were checked by windowed reads at `771507b`.

## 1. What each concept is

- **Rating mode** (`S.rmode`, `'box'` or `'sub'`, stored as `rmode`, `4569`) decides **what is measured and rated**: which region's level a frame gets, Best, counts, filters, the folder and filmstrip bars, the AF panel Rating section, the Motion view source, the Library view crop, the Defocus map and the server endpoints that take `mode=`. It changes data.
- **Follow target** (`V.ft`, `''`, `'af'` or `'subj'`, stored as `ftarget`) decides **where the zoomed view is centred** from frame to frame: Z (target fit), the frame-switch re-centre, the click-to-zoom target. It is pure view state: no API call, no cache key, no server part.

So they are not the same thing in code. They look the same to the user because the defaults coincide (`''` means "the rating mode's region") and since `e35d37b` both rail buttons are the same two-icon segment with the same AF box and Subject icons.

## 2. Chain map

```mermaid
flowchart LR
  M[M key 10332 / #lt-rate 10254 / #t-mbox,#t-msub 10262-10263 / Settings data-rmode 10111] --> SR[setRating 4871]
  SR -->|S.rmode| PJ[projectAll 4827-4854: levels, Best, counts, AF Fallback]
  SR -->|S.rmode| SJ[SJ.clear; subjFetch 5662: /api/subject mode=box or sel]
  SR -->|S.rmode| BM[bmReset; bmSrc 9711 Motion view]
  SR -->|S.rmode| LV[libview mode= 8406]
  SR -->|S.rmode| DF[/api/defocus mode=box 7643/]
  SR -->|"V.ft = '' (4872)"| FT
  L[L / Shift+L 10352 / #lt-ft 10253 / Settings data-ft 10107] --> FC[ftCycle 6701 / ftSet 6719]
  FC --> FT[V.ft]
  FT --> FW["ftWant 6651: V.ft || rmode"]
  SR -.->|S.rmode read| FW
  FW --> FE[ftEff 6662: box, hold, note]
  TA[TA / TK selection: taShown 4816, tkShown 8052, TK.res] --> FE
  FE --> ZT[zoomTarget / zoomBox 6678-6698]
  ZT --> FO[followTarget / anchorAt 6746-6828; adaptView 6853]
  FE --> Z[viewFit 7105-7122 Z cycle; targetFitZoom; zoomName]
  FE --> TB[tbSync 9457-9467 #lt-ft state and tip]
```

### Inputs

Rating mode:
- `m` key (`10332`), rail `#lt-rate` (`10254`, markup `4044`), browse buttons `#t-mbox` / `#t-msub` (`10262-10263`), Settings `[data-rmode]` (`9921`, handler `10111`). All go to `setRating` (`4871`).
- Stored value `rmode` (`4569`), default `box`.

Follow target:
- `l` / `Shift+L` (`10352`, both `ftCycle`), rail `#lt-ft` (`10253`, markup `4027-4029`), Settings `[data-ft]` (`9914-9918`, handler `10107` → `ftSet` `6719-6722`).
- Stored value `ftarget`; `''` means "the rating mode's".
- Reset paths: `setRating` writes `V.ft = ''` (`4872`). Nothing else resets it: `tkClear` (`7851-7856`), `tkRun` (`7883-7918`) and `tkReset` (`7843-7847`) only call `refollow`.

### Consumers

Rating mode (data):
- Levels and Best: `projectFrame` / `projectBurst` (`4827-4854`), via `modeKey` / `levelKey` (`4805-4818`).
- The selection is visible only in Subject mode: `taShown` (`4816`) returns null in box mode, `subjFetch` returns early when `!taShownOf(fr)` (`5662-5688`); `/api/subject` gets `mode=box` and the server drops the selection (`af_viewer.py:3798-3807`).
- `/api/defocus` `mode=box` (`7643`, `af_viewer.py:4167-4185`); `/api/libview` `mode=box|subject` (`8406`, `af_viewer.py:4675-4697`); Motion view `bmSrc` (`9711`); Auto Seed only in sub mode (`asMode`, `7943-7953`); the `tkUndo` toast (`7808-7820`).
- Rating also drives Follow through `ftWant` when `V.ft` is `''` (`6651`).

Follow target (view):
- `ftEff` (`6662-6672`) → `zoomTarget` / `zoomBox` (`6678-6698`) → `followTarget` / `anchorAt` (`6746-6828`) on every frame switch (`adaptView`, `6853-6861`) and on `refollow` (`6969-6975`).
- Z cycle `viewFit` (`7105-7122`, `V.zs.t = ftEff(cur).t`), `targetFitZoom`, `zoomName` ('subject fit' / 'AF box fit'), `fitPaint` tip.
- `defaultZoom` (`7040-7046`) and click-to-zoom `zoomToTarget` (`7048-7052`).
- The rail button state and tip in `tbSync` (`9457-9467`), the extended rail label (`9578`), the Settings row (`9914-9918`).

### Where one touches the other

- Rating → Follow, write: `setRating` sets `V.ft = ''` and stores it (`4872`). An explicit L choice is dropped silently on every M press.
- Rating → Follow, read: `ftWant` default (`6651`).
- Follow → Rating: none. Follow never changes a level, a request or a cache key.
- Both read the selection (TA/TK). In box mode the Subject follow target can still come from the T track (`tkShown` returns the non-auto selection and any `TK.res` row, `8052-8057`) or from the YOLO `subj_box` of the row (`subjBox`, `6637-6640`); `SJ` is empty because nothing is fetched.

## 3. The actual coupling

Follow differs from the Rating source when:
1. the user pressed L or used the Settings `data-ft` buttons (explicit `V.ft`);
2. Subject is wanted but `ftEff` falls back to the AF box because the burst has no subject (`6670`, `'no subject'`);
3. the view is held (tracking, subject loading, not in the track, out of frame), where Follow shows Subject but nothing is centred;
4. a user anchor exists (zoom or pan off the target, `anchorAt`), where neither target is followed.

Legitimate uses of the mismatch:
- **Rate the AF box, look at the bird.** Recorded: `notes/VIEWER-HANDOFF.md:324-327`, "Why. With the AF box on a leaf next to the bird, the user punches in on the bird and steps through the burst." This is solved today by the subject anchor (zoom onto the bird and it is followed), not by L. L in box mode is a second way to do it, and it only works when the burst has a T track or a YOLO box (no `SJ` in box mode).
- **Rate the Subject, look at where the camera focused.** L to the AF box while in Subject mode. No recorded user request for this one; it is a plausible use.

Confusing or contradictory states:
- **Analysis follows M, the view follows L.** In box mode with Follow = Subject, the Motion view (`9711`), Library view crop (`8406`), Defocus map and the AF panel Rating section all describe the AF box region while the zoomed view sits on the bird. Nothing on screen says the view and the numbers are about different regions except the two segments' lit icons.
- **Two identical controls with different meanings.** `#lt-ft` and `#lt-rate` use the same seg2 markup and CSS (`2630-2681`, `e35d37b`), the same two icons, side by side in the rail. When they agree (the default) they look like one control drawn twice; when they disagree the user has to know that one is the view and the other the data.
- **The explicit choice is not sticky across M.** `setRating` clears it (`4872`) with no toast mentioning it. The docs say so (KEYS:86 "`m` returns the target to the rating mode's"), but the UI does not.
- **Subject wanted, no subject on this burst.** Follow lights the AF box (effective) and Settings shows Subject dashed as "want" (`9914-9918`, `9e94254`). Correct, but a third visual state on top of the two-icon look.
- **Blind mode (H).** Follow has no score display, so H does not interact. Not an issue.
- **Browse (folder grid) vs image view.** Follow has no effect in browse; M does (bars, Best). Consistent with "Follow is a view thing".
- **Library view.** Its on-image layers use the rating mode's region; Z on it uses the follow target (`USER-GUIDE.md:792` says "100 % on the AF box", which is only true with Follow on the AF box).

## 4. Findings

Counts: break 2 (both confirmed at runtime, see §5), mismatch 5, drift 2, debt 4.

### Break

**B1. A track of another burst holds the view on a burst with no subject.** *Verified: code read and woodpecker test 1 (§5).*
- `burstSubj` (`6657`) counts `TK.dir === S.dir && (TK.res || TK.busy)`, which is folder-wide: `TK.res` is the last track of any burst (set by `tkRun` `7883-7918` or by Auto Seed `8040`), cleared only by `tkClear`, `tkRun` or `tkReset`.
- So with Follow = Subject, after T on burst A, moving to burst B with no subject gives `ftEff` → `hold('subj', 'not in the track', true)` (`6668-6670`) instead of `{t: 'af'}`: the view stays where it was instead of following B's AF box, and `#lt-ft` is not greyed (`ftAvail` includes `burstSubj`, `9457-9467`).
- Contradicts the ftEff comment (`6647`, "Only a burst with no subject at all falls back to its single AF box"), `docs/viewer/KEYS.md:86` ("A burst with no subject follows the AF box") and `docs/viewer/USER-GUIDE.md:169`.
- Fix: make the track part per burst, for example `TK.res && TK.res.burst === fr.burst` (or `tkOf(fr)` / a burst check on `TK.map`), instead of any `TK.res` of the folder.

**B2. An Auto Seed track stays drawn, shown in the top bar and followable in AF box mode.** *Verified: code read and woodpecker test 2 (§5).* Raised from mismatch to break because the top bar then shows a subject value (`subject likely 0.87`) next to the AF box level in a mode where the automatic selection is documented as invisible everywhere.
- Auto Seed sets `TK.res = k` for the burst on screen (`8037-8045`). Pressing M to box mode does not clear it (`setRating` `4871-4881`). `tkShown` returns the `tkOf` row first (`8053-8054`), before the `o.auto` check, so the automatic track box keeps being drawn and is a valid Subject follow target in box mode.
- Contradicts `docs/viewer/USER-GUIDE.md:455` ("In the AF box mode an automatic selection is invisible everywhere (levels, follow target, subject box, ...)") and the `tkShown` comment (`8050-8051`, "an automatic one is drawn in Subject mode only").
- Fix: in `tkShown` (and so `trkBox`), skip the `tkOf` row when the burst's TA entry is `.auto` and `S.rmode !== 'sub'`; or drop `TK.res` on a switch to box mode when it came from Auto Seed.

### Mismatch

**M1. A (AF box overlay) is still documented as changing the follow target.** *Verified.*
- Code: `S.ov.box` is not read by `ftWant`, `ftEff` or `ftAvail` (`6651-6677`); the comment at `6649` says "The AF box switch (A) only draws or hides the box; it does not change the target". Since `dc76be6` ("hiding the AF box no longer disables AF follow").
- Stale: `docs/viewer/KEYS.md:30`, `docs/viewer/USER-GUIDE.md:234`, in-page help `4401-4402` ("Off while a subject is found or selected: the zoom no longer follows the AF box"). `USER-GUIDE.md:169` says the opposite (correct), so the guide contradicts itself.
- Fix: rewrite the three `a` rows to "shows or hides the box and the in-focus points; follow is not affected".

**M2. "At fit, L zooms to 100 %" is wrong.** *Verified.*
- Code: `ftCycle` at fit calls `zoomCenter(defaultZoom(fr), c)` (`6712`); `defaultZoom` (`7040-7046`) is the saved zoom (`V.zpct`), else the zoom where the target box fills 80 % (`ZOOM_FILL = 0.8`, between fit and `ZOOM_DEF_MAX = 2`), else 1.
- Stale: `docs/viewer/KEYS.md:86` ("At fit the view zooms to 100 % on the new target"), `docs/viewer/USER-GUIDE.md:169` ("At fit the view zooms to 100 % on the target first"), in-page help `4391`.
- Fix: "At fit the view zooms onto the new target at your saved zoom (or the target fit)".

**M3. In-page help describes a knob switch for Follow.** *Verified.* `4391-4392` "The rail switch (Follow, knob left AF box, right Subject)". Since `e35d37b` it is a two-icon segment. Fix: "The rail button Follow lights the AF box or the Subject icon".

**M4. In-page help says M to Subject selects a subject in every burst.** *Verified.* `4369-4370` "switching to Subject selects a subject in every burst by itself". That happens only with Auto Seed on (`asMode`, `7943-7953`; ALGORITHMS.md switches row `293`), and Auto Seed is off by default. Fix: "with Auto Seed on, switching to Subject selects a subject in every burst".

**M5. The HUD follow chip and its text are documented but gone.** *Verified.* `d9784cd` removed the Follow and Trk chips; a grep for `box offset` in `index.html` finds only a comment (`6759`). Stale: `docs/viewer/KEYS.md:90` ("HUD: `follow AF box · box offset`"), `docs/viewer/USER-GUIDE.md:175` ("The HUD says `follow AF box · box offset`"), `docs/viewer/USER-GUIDE.md:148` ("below 1250 px the follow, tracker and level chips are left out"). Fix: drop the HUD clauses; say the anchor is silent, or name where it is shown, if anywhere.

The `m` and `z` rows: `docs/viewer/KEYS.md:34` (m) and `:84` (z) match the code. The in-page help `z` row (`4382-4384`) matches. The browse help `m` row (`4285`) matches.

### Drift

**D1. Two different concepts share one control design.** `e35d37b` made `#lt-ft` the same two-icon segment as `#lt-rate`, and `notes/2026-10-05-ui-polish-design-draft.md:40` puts Follow in the left column of "toggles that change what is drawn on the image". Follow does not change what is drawn; it changes where the view is centred. Together these make Follow read as a second copy of the Rating switch, which is the user's observation. Not a departure from a recorded decision (`e35d37b` was merged to main today), but a drift from the separation in `a2cae1f` / `notes/VIEWER-HANDOFF.md:308-310`, where follow is a consequence of the rating mode, not a peer of it.

**D2. "Clearing the track returns to the rating mode's target" (bddce4f) is no longer true.** `bddce4f`: "Clearing the track or pressing M returns to the rating mode's target." Today `tkClear` (`7851-7856`) does not touch `V.ft`; KEYS:86 documents the current behaviour ("clearing the subject (`Shift+t`) leaves the choice as it was"). Code and docs agree; noted only because the commit record and the behaviour differ. No fix needed unless the user wants the old rule back.

### Debt

- **X1.** `docs/viewer/ARCHITECTURE.md:424` lists a "follow flag" in `V`; it is a target (`V.ft`) now. Fix: "follow target `ft` ('' = the rating mode's)".
- **X2.** `docs/viewer/USER-GUIDE.md:148` "`subject fit 64%` or `AF box fit 64%` for the target fit of 0": the `0` key was removed in `d4c0d64`. Fix: "for the target fit (Z)".
- **X3.** `docs/viewer/USER-GUIDE.md:792` "Press Z to cycle fit, target fit and 100 % on the AF box": the target is the follow target, which may be the Subject. Fix: "on the follow target".
- **X4.** `docs/viewer/ALGORITHMS.md` has no row for follow or zoom. They are page display logic, not algorithms, so this is acceptable; listed so nobody adds one by reflex.

## 5. Runtime checks (woodpecker)

Viewer at `771507b` on port 8110, scratch state, 120 symlinks to `park30sep` R52_0846..0965 (34 bursts, all `single` AF), headless Chrome 1366x768, neural networks on. Scratch state, symlinks and processes were removed afterwards (PIDs stopped; no use of `field/_viewer/`, the ratings file or ports 8052-8054).

**Test 1 (B1): FAIL against the docs, bug confirmed.**
- M to Subject; T on burst 33 (4 frames), detector candidate box `[2866,1726,6109,3147]`; `TK.map.size` 4, `TA` keys `['33']`; Z (zoomed, `cx 4487.5, cy 2436.5`, `V.ft ''`).
- PageDown to R52_0951 (burst 34: no selection, `subjBox` null, `tkOf` null). `ftEff` = `{t:'subj', hold:true, note:'not in the track'}`; `burstSubj` true only through `TK.dir === S.dir && TK.res`.
- The view did not move (`cx 4487.5, cy 2436.5`; the AF centre of the frame is `[4528,3108]`). `#lt-ft` class `sub`, not greyed, tip "... View held: not in the track."
- Pressing L then gave "Follow: AF box" and centred on `[4528,3108]`.
- Limit: burst 34 also contains the crow (no detector box on that frame); a burst with no animal at all, and the control run without a folder track, were not run.

**Test 2 (B2): FAIL against the docs, bug confirmed.**
- Auto Seed on (`POST /api/autoseedset {"on":true}` on the scratch state). In Subject mode on R52_0947, `TA.b['33'].auto` true and `TK.res` set.
- M to AF box: `tkShown(curFrame())` still returns the box `[2866,1726,6109,3147]` (`tkOf` true, `taShown` false). The screenshot shows the dashed "SUBJECT · seed · likely 0.87" box, and the top bar shows `subject likely 0.87` next to `AF box soft 0.18`.
- L: "Follow: Subject", `ftEff.b` is the automatic box, the view centres on it, and ArrowRight through 0948 and 0949 follows the automatic track box frame to frame in AF box mode.

Screenshots (scratch, not kept): `04_B_first.png` (held view on burst 34), `11_box_mode.png` and `13_next.png` (automatic box drawn in AF box mode).

## 6. Options

### (a) Merge: M decides both what is rated and what the view follows

- Code: remove `V.ft`, `ftCycle`, `ftSet`, `FT_NAME`, the `#lt-ft` button and its markup, the Settings "Follow target when zoomed" row, the `ftarget` key, the `l` / `L` bindings and hotkey-table rows; `ftWant` becomes `S.rmode === 'sub' ? 'subj' : 'af'`. `ftEff`, the hold logic and the anchors stay. About 60-90 lines removed in `index.html`, plus docs (KEYS `l` row, USER-GUIDE L row and Settings row, in-page help). Small to medium.
- What the user loses: a persistent cross-look (rate the AF box, follow the bird box from frame to frame without touching the rating). The recorded case (`VIEWER-HANDOFF.md:324-327`) still works through the subject anchor: zoom onto the bird and it is followed. The reverse case (rate Subject, watch the AF box) would need a pan onto the AF box, which then gets the box-offset anchor (`2b99d4c`) and is followed too.
- UI: one segment (Rating) in the rail; the zoom name says 'subject fit' or 'AF box fit'. Optionally keep L as a one-shot "jump to the other target" that sets an anchor (no stored state), so it resets on Z, fit or M like any anchor.

### (b) Keep both; Follow defaults to "same as rating" with a visible override

- Code: make `''` a real third state in the UI. L cycles Auto (= rating) → the other target → Auto (on a frame with one target, Auto only). `#lt-ft` draws Auto differently (for example a link mark or no lit icon, the effective target in the tip) and an override marker (an accent dot or outline) when `V.ft` is explicit. The Settings row gets an Auto button. `setRating` keeps or drops the reset (`4872`) by choice. About 30-50 lines plus docs. Medium.
- What the user loses: nothing; it adds a state.
- UI: in the default case the two buttons no longer look identical (Follow shows Auto); a mismatch is flagged. It keeps the two-identical-segments design, so the "same thing twice" impression is reduced but not gone.

### (c) Keep both, separate them clearly

- Code: move `#lt-ft` out of the left-column image toggles to the View/zoom group next to `#lt-fit` (Z); give it a target/crosshair-style icon pair or a single crosshair with an AF/Subj label instead of the Rating segment's icons; reword tips to "View follows: ..." vs "Rating: ...". Fix B1 and M1 so a Subject follow in box mode behaves as documented. Decide whether M still resets Follow (`4872`); keeping it matches `a2cae1f`. About 20-40 lines plus CSS and docs. Small.
- What the user loses: nothing functional; a rail position and the "matching" look introduced by `e35d37b` (merged earlier today).
- UI: Rating stays a data control; Follow sits with zoom as a view control.

## 7. Recommendation

Option (c), with the default made visible as in (b) only if the user still finds the two confusing afterwards. Reasons from the record:

- The recorded design is that **the view follows the rating mode by default**: `a2cae1f` (2026-09-27) "In the Subject rating mode, F, Z at fit and follow (L) centre on the subject box ... The AF-box mode keeps the AF box", and `notes/VIEWER-HANDOFF.md:308-310` "zoom follows the rating mode". The `V.ft = ''` reset in `setRating` implements exactly that and should stay.
- The recorded reason for a different view target is a view need, not a rating need: `notes/VIEWER-HANDOFF.md:324-327` (the bird next to the AF box on a leaf). That belongs with the zoom controls, which supports moving Follow to the View group (c).
- `bddce4f` (2026-09-28) kept L as a deliberate target switch ("L no longer switches following on or off"), and `dc564f1` (2026-10-05) reduced it to two targets; the polish inventory (`notes/2026-10-05-ui-polish-inventory.md:58-59`, agent estimates, not user data) rates both L and M as used "often". Removing L (a) would undo decisions taken in the last week without a user request to do so.
- The confusion the user reports comes mainly from `e35d37b` (same segment, same icons, adjacent), which is presentation, not logic. (c) fixes the presentation at the smallest cost.

If the user prefers fewer controls, (a) with L kept as a one-shot "look at the other target" anchor is the clean merge: it keeps the bird/leaf case and removes the stored second state.

Independently of the option, fix B1 and B2 (follow-logic bugs, both reproduced) and the docs in M1-M5 and X1-X3. B1 and B2 also feed the user's impression: in both, Follow behaves as if a subject exists where the rating mode says there is none.

## 8. Not checked

- Keyboard focus and screen-reader names of `#lt-ft` / `#lt-rate`.
- Behaviour with the source set to something other than YOLO (`S.src`), where `subjBox` has no row fallback in box mode.
- The compact AF panel and the Library view on-image Z cycle at runtime.
- Whether `V.zs` (the Z cycle state) resets correctly when M changes the target mid-cycle (read only, looks fine: `viewFit` reads `ftEff(cur).t` each press).
