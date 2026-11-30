# Contract: Pointer, Wheel and Gesture Input

User-facing behaviour of mouse, wheel and trackpad input added by this feature (FR-010 to
FR-019). Research [H5](../research.md#h5-telling-trackpad-gestures-from-mouse-wheels) explains how
input is classified. "Mod" = Ctrl on Windows and Linux, Cmd on macOS.

## Large view

| Input | At fit | Zoomed in |
|-------|--------|-----------|
| Mouse wheel (any modifier or none) | Zoom in/out at the pointer, ×≈1.19 per notch | Same |
| Trackpad pinch | Zoom continuously at the fingers | Same |
| Trackpad two-finger swipe | Nothing | Pan; stops at the image edges; momentum continues the pan |
| Trackpad two-finger swipe + Mod | Zoom proportionally at the pointer | Same |
| Precision-touchpad pinch on Windows (arrives as Mod+wheel) | Zoom | Zoom |
| Drag with left button | Nothing | Pan (unchanged) |
| Double-click | Zoom to 100 % at the pointer | Back to fit (unchanged) |

- Zoom range: fit … 200 %. Zooming out past fit stops at fit; zooming in past 200 % stops at
  200 %. No bounce.
- The point under the pointer (or between the fingers) stays in place within 2 screen pixels,
  except where the image edge would otherwise come into view.
- The zoom percentage is shown in the view while zooming and for 1 s after.
- Zoom and position carry over to the next photo; if the next photo's fit is already larger than
  the current scale, it is shown at fit.
- Input the system does not identify as a trackpad is handled as a mouse wheel.

## Gallery

| Input | Effect |
|-------|--------|
| Mouse wheel, trackpad swipe | Scroll (unchanged) |
| Mod + mouse wheel | Thumbnails larger/smaller, smoothly, 96–512 px |
| Trackpad pinch | Thumbnails larger/smaller, smoothly, 96–512 px |
| Mod + trackpad swipe | Thumbnails larger/smaller |

- The selected item stays visible while the size changes; the size is remembered.

## Not handled by this feature

- Touch screens (direct touch pinch) are not a target; they may work through the same events
  where the platform translates them.
- Horizontal swipe gestures for next/previous photo (would conflict with panning).
