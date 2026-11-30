# DMT-99 multimeter — UI/UX redesign brief

## Goal (owner's words)
"Rebuild the UI/UX to look more modern and fluid." — "Make it modern, fluid and easy to read."

Redesign every UI image of the FNIRSI DMT-99 handheld multimeter. The firmware stays
unchanged: it draws these JPEG files from its flash chip at fixed positions. We are
replacing the pictures, so the whole new look must be achieved **inside the existing
file set, sizes and positions**.

## The device and how it draws (hard facts, from reverse engineering)
- Screen: 2.4" TFT, **320 x 240 landscape**, 16-bit **RGB565** (only 32 red / 64 green /
  32 blue levels — avoid subtle dark gradients, they band).
- Each asset is a **baseline JPEG** decoded by TJpgDec and blitted **1:1** at a fixed (x, y).
  No scaling, **no transparency**, no animation engine. "Fluid" therefore has to come from
  visual design: consistent geometry, soft gradients, rounded shapes, coherent motion cues
  in multi-frame sequences (NCV strength steps, battery steps), and calm layouts.
- Screens are built by stacking many small assets on a **pure black** screen. The firmware
  also clears/fills regions with pure black itself and prints some numbers with its own
  bitmap font. Therefore:
  - **Background = #000000 everywhere** an asset can touch another asset or a firmware-cleared
    area. Rule enforced by the validator: if the stock asset has a black 1-px border, yours
    must too. True-black OLED-style dark UI is the intended look.
  - Full-screen images (320x240: `on.jpg`, `on1.jpg`, `live*.jpg`, `ncv*.jpg`,
    `motif2/ncv0.jpg`) may use full-bleed art, but keep the areas where overlays are drawn
    (see `layout_known.json`) dark/black so overlay rectangles do not show.
- `*_c` and trailing-underscore files (e.g. `menu/min_.jpg`, `mode/dc_v_c.jpg`) are the
  **selected / highlighted** state of the same element: same size, clearly distinct state.
- `menu/chinese/`, `menu/english/`, `menu/german/`: localized panels. Keep the **same text
  meaning and layout role** as the reference, rendered in that language. Chinese must use
  real CJK glyphs (Noto Sans CJK), not machine-garbled text.
- `num/`: glyphs used to compose the big main reading (0-9, radix point, minus, and letters
  for messages like OL / AUTO). They are placed side by side, so all digits need **identical
  width, identical baseline and identical background** — design them as one tabular numeral
  family. This is the single most important readability element.
- `units/`: unit labels drawn next to the reading (V, mV, A, mA, uA, Ohm, kOhm, MOhm, F, nF,
  uF, mF, Hz, kHz, MHz, C/F...). Match the numeral style.
- `cell/`: battery gauge frames/steps. `history/`: record-mode list icons per function.
  `mode3_*`: Monitor-mode threshold gauge segments (min / in-range / max states).

## Files you get (read-only — do not modify)
- `reference/` — all 297 stock assets, same paths you must produce.
- `manifest.json` — for every asset: path, exact width/height, subsampling, role.
- `layout_known.json` — (x, y) draw positions recovered from the firmware for 68 assets.
- `tools/validate.py` — the acceptance test. `python3 tools/validate.py` must print
  `RESULT: PASS`. It checks presence, exact size, black-border rule, and that the packed
  JPEG fits the firmware's decoder (7 KB TJpgDec pool) and the flash partition.
- `tools/preview.py` — composes 320x240 screen mock-ups exactly as the firmware does
  (1:1 blits on black, RGB565 quantised, 3x zoom). Write your scenes to `preview/scenes.json`.

Fonts installed on this machine (use these, they are free/OFL):
- Latin / numerals: `/usr/share/fonts/rsms-inter-fonts/InterDisplay-SemiBold.ttf`,
  `InterDisplay-Bold.ttf`, `Inter-Regular.ttf`, `Inter-Medium.ttf`, `Inter-SemiBold.ttf`,
  `Inter-Bold.ttf` (Inter supports tabular numerals via `tnum`; or draw digits on a fixed grid).
- Chinese: `/usr/share/fonts/google-noto-sans-cjk-vf-fonts/NotoSansCJK-VF.ttc` (SC face).
- Python Pillow 12 is available for rendering. Render text with anti-aliasing at final size;
  do not downscale large text (it blurs at these tiny sizes).

## Design direction
Modern, fluid, easy to read. Concretely:
- True-black canvas, one cool accent (suggestion: cyan ~#2EC5FF) for selection/focus,
  semantic colours only for meaning: amber ~#FFB020 = caution/limits, red ~#FF4D4F =
  danger/overload/low battery, green ~#3DDC84 = OK/in-range. Primary text near-white
  ~#F2F5F7, secondary text ~#8A96A3. Pick final values that survive RGB565.
- High contrast, large x-height, no thin hairlines (< 2 px vanish on this TFT), no
  text smaller than ~9 px cap height where the box allows more.
- Rounded rectangles (radius 4-8 px), generous padding, flat surfaces with at most one soft
  gradient per element. No neon bloom, no fake chrome, no skeuomorphic bevels.
- Consistency: one corner radius, one stroke width, one type scale, one icon style.

## How to make the assets
- **Code-render** all UI chrome, text, numerals, units, menus, badges, icons and gauges with a
  reproducible script `tools/render.py` (Pillow), so sizes are exact and text is crisp.
- Use the **image-generator** subagent only for illustrative full-screen art where it helps
  (boot splash `on.jpg`/`on1.jpg` — a clean "DMT-99" splash, no third-party logos; NCV and
  LIVE backgrounds). Then crop/resize to exactly 320x240 and darken overlay regions.
- Output PNG (RGB, no alpha needed) to `out/<same relative path, .png>`.

## Phases
**Phase 1 — design system + mock-ups (stop after this):**
1. `DESIGN.md`: palette (with RGB565-safe values), type scale, spacing, radius, states,
   iconography, and how each asset family is treated.
2. Render a representative subset into `out/`: all of `num/`, all of `units/`, the `mode/`
   badges for DC V / AC V / DC A / Ohm / CAP / Hz / TEMP (+ `_c`), `mode/hold.jpg`,
   `mode/rel.jpg`, the `cell/` battery set, `menu/english/mode_set.jpg`, the English
   recover/close/recharge dialogs, `on.jpg`.
3. `preview/scenes.json` + rendered previews of at least: main DC-voltage reading screen,
   settings menu, low-battery dialog, boot splash — plus the same scenes with `--stock`
   for side-by-side comparison.
4. Report what you made and any design decisions that need the owner's input.

**Phase 2 — full set (only when told to continue):** every asset in `manifest.json`, then
`python3 tools/validate.py` must PASS.

## Do not
- Do not modify `reference/`, `manifest.json`, `layout_known.json`, or `tools/validate.py`.
- Do not change sizes or file names, and do not add alpha-dependent effects.
- Do not use third-party brand logos (the stock `on1.jpg` contains a Joy-IT OEM splash —
  replace it with the same neutral DMT-99 splash as `on.jpg`).
