# Phase 2 — owner decisions and review notes (read together with BRIEF.md and DESIGN.md)

Phase 1 is approved. Produce the FULL set now: every entry in `manifest.json` (378 assets),
by extending the existing reproducible `tools/render.py` (keep generated art in `tools/art/`).
Done = `python3 tools/validate.py` prints `RESULT: PASS`, previews regenerated.

## Owner decisions
1. Main reading: keep near-white `#F7FBFF` numerals + cyan `#29C7FF` units (as Phase 1).
2. Dialog copy: use the cleaner wording. Mirror the same meaning naturally in German and
   Simplified Chinese (and in the new languages below). Keep any slot the firmware overlays
   (e.g. the countdown slot in `close.jpg`, the panel area in `recharge.jpg`) pure black.
3. Focused destructive `Reset` button: amber `#FFB221` (as Phase 1).
4. Theme 2 (`motif2/*`, `mode/mode2_*`, `mode3_*`, `menu/*/mode3_value.jpg`): same dark/cyan
   design language as Theme 1, but a distinct geometric layout/framing so switching themes
   is noticeable while it still feels like one product.

## Review fixes for the Phase 1 subset (apply, then keep consistent everywhere)
- **Unit labels too small.** `units/*` must use (nearly) the full height of their box —
  the unit should read clearly next to the 56 px numerals. Re-render units larger.
- **Idle menu text too dim / small.** "Easy to read" beats subtlety: idle list items use a
  brighter secondary (around `#C8D0DA`, RGB565-exact), SemiBold, and the largest size the box
  allows on ONE line where possible (shorten copy rather than wrap; e.g. "Thresholds" instead
  of a two-line "Threshold settings" if it does not fit). Keep the cyan selected-tab style.

## Stock bugs to fix
- `mode/组 1.jpg` (and any other asset) spelling `ATUO` → `AUTO`.
- `mode/mode2_ac_v.jpg` shows the DC symbol and `mode/mode2_dc_v.jpg` shows the AC symbol in
  stock (their Chinese twins `mode2_ac_v_c`/`mode2_dc_v_c` = 交流电压/直流电压 are correct).
  Render them to match their FILE NAMES (ac = `~`, dc = `⎓`). Check every other ac/dc pair the
  same way.

## New: three missing languages
The firmware already offers Japanese, Portuguese and Russian, but the stock flash has no
`menu/japanese/`, `menu/portuguese/`, `menu/russian/` folders (selecting them breaks the UI).
`manifest.json` now lists those 81 panels; each entry's `ref` field points to the English
panel it mirrors (same size, same role). Translate the meaning accurately and idiomatically:
- Japanese: Noto Sans CJK **JP** face from `NotoSansCJK-VF.ttc` (pick the JP face index).
- Russian: Inter has Cyrillic. Portuguese: Inter.
Keep the language-selector tiles (`menu/japanese*.jpg` etc.) consistent with the others.

## Reminders
- Do not modify `reference/`, `manifest.json`, `layout_known.json`, `tools/validate.py`.
- Full-screen art (NCV, LIVE, splash variants, `motif2/ncv0.jpg`): image-generator subagent
  is fine, then exact 320x240 and dark/black where overlays land (see `layout_known.json`,
  e.g. NCV wave layers at (95,90)/(95,140)/(65,60)/(65,160)/(30,20)).
- Multi-frame families must read as smooth sequences: `ncv*_1.._3`, `ncv*_up_*/_do_*`,
  `cell0..9`, `mode3_min/medi/max*`, `gImage_up/down1..4`, `lighting1..3`, `5min/15min/30min`.
- Finish with: `python3 tools/validate.py` output, the updated preview list (add scenes for
  NCV, record/history, monitor/threshold mode, Theme 2 main screen, language menu, and one
  screen per new language), and a short report of anything you could not resolve.
