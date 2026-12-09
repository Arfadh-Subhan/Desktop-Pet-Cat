# Desktop Cat 🐱

A little calico companion that lives on top of your Windows desktop, built from your sprite sheet.

- transparent, borderless, **always on top** — no window, no taskbar button, never steals focus
- walks, runs, jumps, **sleeps on the taskbar**, stretches, plays with yarn
- **chases your mouse cursor** now and then, and reacts when you click, pet or pick it up
- can **perch on the title bars of your open windows** and hop between them
- hides itself while a full-screen app (game, video, presentation) is in front
- clicks on transparent parts of the cat's window pass straight through to whatever is underneath

## Quick start (Windows 10 / 11)

1. Install Python 3.9+ from python.org (tick **"Add python.exe to PATH"**).
2. Double-click **`install.bat`** (installs PySide6 — once).
3. Double-click **`run.bat`**. The cat drops in from above. A tray icon appears near the clock.

Quit from the tray icon or by right-clicking the cat → **Quit**.

## Playing with her

| You do | She does |
|---|---|
| **Click** | purrs, hearts float up (if asleep: wakes up startled, then stretches) |
| **Click 6× quickly** | gets annoyed and bolts to the other side of the screen |
| **Double-click** | bats at her yarn ball |
| **Click-and-hold, then drag** | dangles by the scruff; let go and she falls to the nearest ledge (toss her!) |
| **Right-click** | menu |
| **Left-click the tray icon** | "Come here!" |
| Move the mouse around | she glances at it; occasionally she chases it and pounces |

Menu: Pet · Come here · Play with yarn · Stretch · Nap on the taskbar · Zoomies · Jump ·
*Chase my cursor now and then* · *Always follow my cursor* · *Walk on top of my windows* ·
Size (Tiny → Huge) · Start with Windows · Hide / Show · Quit.
Settings are saved in `%APPDATA%\DesktopCat\settings.json`.

## How she behaves

She has a small energy meter: running tires her out, naps refill it. Tired cats head down to the
taskbar and sleep there (with floating *z*s), then wake up with a stretch. In between she sits,
blinks, wanders, runs, hops onto window title bars, hops back down, and plays. She only chases the
cursor after it has been moving for a while, then loses interest for 45–90 s so she's never needy.
With *Always follow my cursor* she becomes a true shadow and sits beside the pointer.

## Files

```
cat_pet.py        the window: transparent overlay, drawing, mouse, tray menu, settings
cat_logic.py      the brain: behaviours, physics, animation timing (no Qt, no Windows calls)
winsys.py         tiny ctypes helpers: window list, full-screen detection, topmost, autostart
assets/frames/    every animation frame cut from your sprite sheet (transparent PNGs)
assets/cat_sprite_sheet.png   your original sheet
tools/extract_frames.py       re-cuts the frames from the sheet (needs numpy, scipy, Pillow)
tools/simulate.py             headless stress test of the brain
tools/qt_smoke_test.py        smoke test of the window code against a Qt stand-in
```

Frames are aligned on the cat's feet and body centre (not the tail), so animations don't wobble.
Jump poses drive the physics: crouch → rising → apex → falling → landing squash.
Walk, run and jump are drawn facing right and mirrored for left; sleep and stretch are drawn facing
left and mirrored for right.

## Tweaking

Speeds, gravity and jump heights are constants at the top of `cat_logic.py`. Behaviour weights are in
`CatBrain._choose_next`. Chase frequency is `_maybe_start_chase` / `_end_chase`.

## Make a standalone .exe (optional)

Double-click `build_exe.bat` (installs PyInstaller). The result is `dist\DesktopCat\DesktopCat.exe`.

## Troubleshooting & known limits

- **Cat doesn't appear:** check the tray; it may be hidden by the "Hide cat" option or a full-screen app.
- **Window perching is off by some pixels on multi-monitor setups with *different* display scaling.**
  Floors/taskbars are always right; if it bothers you, untick *Walk on top of my windows*.
- A maximised window with an auto-hidden taskbar can look like a full-screen app, so the cat hides.
- Developed and verified headlessly: the brain was simulated for hours of virtual time with random
  clicks, drags, vanishing windows and commands, and the window layer was smoke-tested against a Qt
  stand-in. It has not been watched on a physical Windows desktop by its author — if anything
  looks off on your machine, tell me what you see.
