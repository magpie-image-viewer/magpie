# Full screen: image edge to edge, bars as overlays (parked)

Owner, 2026-12-20: "the full screen mode, would it be possible to make the image itself full screen and the UI elements
overlays? Right now there are huge borders around where the UI elements would be. Save this to the next features, do
not implement yet."

Status: parked, next features. Not started.

## What happens today

- Full screen (F, the Full button; `viewer/index.html`, "Full screen" section near `toggleFull`, CSS block
  `html.full ...`) floats only the top bar (`#toolbar`, `position: fixed`) and hides `#status`.
- The Info panel (`#afpanel`), the film strip (`#strip`), the ticks (`#ticks`), the dock (`#dock`) and the rating tools
  (`#ltools`) fade to `opacity: 0` after 2 s (`html.full.idle`), but they keep their place in the viewer's layout. The
  image is fitted into what is left, so the faded bars leave empty borders on the sides and at the bottom.

## Plan

1. In `html.full`, take every bar out of the layout: the stage fills the screen (`inset: 0`), the panel, strip, ticks,
   dock and rating tools become fixed overlays on their edges with the overlay background (`--ovl3`), as the top bar is.
2. Fit and 1:1 use the whole screen. `relayoutViewer()` and the fit size must stop subtracting the bar sizes in full
   screen; check Z (fit), zoom, pan, the AF box and subject overlays, the focus map (G), split compare and the RAW view.
3. The bars fade as today (2 s, back on a mouse move or key); while shown they cover the image edge, so check the
   rating pages' "fit the window, no scroll bars" rule and the AF box drawn under a bar.
4. Decide with the owner (concept view first, the UI rule): whether the Info panel shows over the image when it is
   on, or only on hover near the right edge; whether the strip shows on a mouse move or only near the bottom edge.
5. The same page serves the desktop app and the browser: check both, and the browser's full-screen entry needing a
   click.

Checks when built: woodpecker in headless Chrome at 1920x1080 and 1366x768, screenshots with the bars shown and
faded (image edge to edge, no borders), every hotkey of the Image view in full screen, page_check.
