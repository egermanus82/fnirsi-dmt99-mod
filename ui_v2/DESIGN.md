# DMT-99 Multimeter — UI/UX Design System

> **Target hardware:** FNIRSI DMT-99 handheld digital multimeter — 2.4" TFT LCD, **320 × 240 landscape**, **16-bit RGB565** (5-6-5 bits: 32 R / 64 G / 32 B levels), TJpgDec baseline JPEG 1:1 blits on pure `#000000`, **no alpha channel**, **no runtime animation engine**.

---

## 1. Visual Philosophy

**Precision OLED Instrument.** The redesign replaces the stock UI's dated 7-segment orange LEDs, neon-green hatched chrome, and mismatched borders with a calm, modern, high-contrast dark instrument interface inspired by contemporary bench/handheld measurement hardware.

- **True-black canvas (`#000000`)** everywhere an asset touches firmware-cleared space or sibling assets, eliminating visible rectangular seams and maximizing apparent contrast on the 2.4" TFT.
- **Fluidity without an animation engine** is achieved through:
  - Unified geometry (one corner-radius scale, consistent 2 px minimum stroke weight, shared optical margins and baselines).
  - Smooth progressive cues across multi-frame sequences (symmetric rounded battery pill segments transitioning red → amber → green; stepped NCV wave arcs; soft surface elevation).
  - Calm information hierarchy: near-white primary reading, signature cyan accent for units & focus, semantic color reserved strictly for status and safety.

---

## 2. RGB565-Safe Color Palette

Every token below is an **exact RGB565 fixed point** under the LCD quantizer (`(c >> 3) << 3 | (c >> 5)` for R/B, `(c >> 2) << 2 | (c >> 6)` for G), guaranteeing zero color drift and eliminating greenish-grey dark-gradient banding.

| Token | Hex (RGB565-exact) | RGB | Role |
|---|---|---|---|
| `bg.canvas` | `#000000` | `(0, 0, 0)` | Screen background, overlay borders, firmware-clear regions |
| `surface.1` | `#101418` | `(16, 20, 24)` | Modal card fill, dark container background |
| `surface.2` | `#182029` | `(24, 32, 41)` | Pill badges, idle buttons, mode chips |
| `surface.3` | `#212C39` | `(33, 44, 57)` | Elevated control fill, subtle divider highlight |
| `border.subtle` | `#293442` | `(41, 52, 66)` | Card strokes, sidebar split line, top frame rails |
| `border.strong` | `#425163` | `(66, 81, 99)` | Emphasized outlines, idle icon strokes |
| `text.reading` | `#F7FBFF` | `(247, 251, 255)` | Primary measurement numerals (`num/`), max luminance |
| `text.primary` | `#F7F7F7` | `(247, 247, 247)` | Primary labels, headings, active sidebar text |
| `text.idle` | `#C6CFD6` | `(198, 207, 214)` | Idle sidebar rows, unselected radios, section headings (Phase 2 legibility upgrade) |
| `text.secondary` | `#8C96A5` | `(140, 150, 165)` | Low-emphasis secondary metadata, subtle captions |
| `text.muted` | `#5A6573` | `(90, 101, 115)` | Unlit gauge tracks & inactive `MIN`/`MAX` arc labels |
| `accent.cyan` | `#29C7FF` | `(41, 199, 255)` | Active focus/selection, measurement units (`units/`), REL badge, AC/DC glyphs, NCV low |
| `accent.cyan.mid` | `#106D8C` | `(16, 109, 140)` | Theme 2 chamfered frame strokes, mid-tier depth arcs |
| `accent.cyan.dk` | `#08384A` | `(8, 56, 74)` | Focused item subtle border / secondary tint |
| `accent.cyan.bg` | `#082431` | `(8, 36, 49)` | Active sidebar tab & selected radio fill |
| `accent.cyan.deep` | `#081421` | `(8, 20, 33)` | Subtle ambient depth tiers (`gImage*`, `motif2/menu_adorn*`) |
| `sem.green` | `#39DB84` | `(57, 219, 132)` | Healthy battery (steps 3–9), in-range monitor arc (`mode3_medi*`), safe charger plug |
| `sem.green.dk` | `#083421` | `(8, 52, 33)` | Green pill/gauge body tint |
| `sem.amber` | `#FFB221` | `(255, 178, 33)` | Caution, `HOLD` active badge, low battery (steps 1–2), NCV medium, focused `Reset` button |
| `sem.amber.mid` | `#9C6910` | `(156, 105, 16)` | NCV medium wave rim & energized cable highlight |
| `sem.amber.dk` | `#422C08` | `(66, 44, 8)` | Caution header strip / warning card tint |
| `sem.red` | `#FF4D52` | `(255, 77, 82)` | Danger, critical battery (step 0), overload, max monitor arc, NCV high, shutdown countdown (`time/`) |
| `sem.red.mid` | `#9C2829` | `(156, 40, 41)` | NCV high wave rim & live wire core |
| `sem.red.dk` | `#421010` | `(66, 16, 16)` | Danger header strip / critical alert tint |
| `mat.copper` | `#C67D42` | `(198, 125, 66)` | Stripped wire copper strands (`live*`, `ncv*`) |
| `mat.copper.dk` | `#6B4021` | `(107, 64, 33)` | Wire conductor recess shading |

**Contrast check:**
- `text.reading` `#F7FBFF` on `#000000`: **20.3:1**
- `text.idle` `#C6CFD6` on `#000000`: **13.4:1**
- `accent.cyan` `#29C7FF` on `#000000`: **10.9:1**
- `#000000` on `accent.cyan` `#29C7FF` / `sem.amber` `#FFB221`: **10.9:1** / **11.9:1**
- `text.secondary` `#8C96A5` on `#000000`: **7.1:1**

---

## 3. Typography & Type Scale

Rendered directly at final 1:1 pixel size with Pillow anti-aliasing (never downscaled from large bitmaps).

### Font Families
- **Latin & Tabular Numerals:**
  - `InterDisplay-SemiBold.ttf` — main reading numerals (`num/`) with OpenType `tnum` (tabular figures)
  - `InterDisplay-Bold.ttf` — boot splash wordmark (`DMT-99`)
  - `Inter-Bold.ttf` — small high-legibility badges (`units/`, `HOLD`, `REL`, modal titles)
  - `Inter-SemiBold.ttf` — selected menu items, dialog buttons, warning copy
  - `Inter-Medium.ttf` — idle sidebar items, body copy, mode labels
- **Simplified Chinese & Japanese (CJK):**
  - `NotoSansCJK-VF.ttc` face index `2` (`Noto Sans CJK SC`, variable weight `Medium` / `Bold`) — used for `mode/*_c`, `history/*_c`, `menu/chinese.jpg`, and `menu/chinese/*`.
  - `NotoSansCJK-VF.ttc` face index `0` (`Noto Sans CJK JP`, variable weight `Medium` / `Bold`) — used for `menu/japanese/*`.
- **Cyrillic & Portuguese:** Native `Inter` (full Cyrillic + Latin Extended diacritic coverage).

### Type Scale
| Role | Font | Size (px) | Cap Height | Usage |
|---|---|---|---|---|
| `display.reading` | InterDisplay-SemiBold (`tnum`) | 50 px | ~37 px | `num/0..9`, `a/e/l/t/u` inside `33×51` cell (shared baseline `y=44`) |
| `display.splash` | InterDisplay-Bold | 38 px | ~28 px | `on.jpg` / `on1.jpg` title (`DMT-99`) |
| `display.countdown` | InterDisplay-Bold (`tnum`) | 24 px | ~18 px | `time/1..10.jpg` (`1s..10s` inside `close.jpg` slot) |
| `mode.symbol` | Inter-Bold + vector symbols | 15–16 px | ~11–12 px | `mode/*.jpg` (`V`, `A`, `Hz`, `°C/°F`, `AUTO`) |
| `mode.cjk` | Noto Sans CJK SC Bold | 14 px | ~12 px | `mode/*_c.jpg` (`直流电压`, `电阻`, etc.) |
| `ui.sidebar` | Inter-SemiBold / Noto CJK Bold | 15 px | ~11 px | Single-line sidebar items (idle `#C6CFD6`, active `#F7F7F7`) |
| `dialog.title` | Inter-Bold / Noto CJK Bold | 14 px | ~10 px | Modal headers (`Low battery!`, `Notice`, localized equivalents) |
| `ui.control` | Inter-SemiBold / Noto CJK Bold | 13–14 px | ~9.5–10 px | Radio cards (`Regular`/`Recording`/`Monitor`), dialog buttons, section headings |
| `ui.body` | Inter-Medium / Noto CJK | 12–13 px | ~9–9.5 px | Modal body copy, `history_.jpg` headers |
| `unit.label` | Inter-Bold | 16 px (`µ`: 14 px) | 12 px | `units/*.jpg` inside `H=13` box (shared baseline `y=12`, full box fill) |
| `status.pill` | Inter-Bold | 11 px | ~8 px | `mode/hold.jpg` (`48×15`), `mode/rel.jpg` (`36×15`) |

> **Special glyph rule (`0` vs `O`):** The firmware reuses `num/0.jpg` as the letter `O` in `OL` (overload) and `AUTO`. Inter's clean unslashed `0` reads naturally in both numeric readings and status words.

---

## 4. Geometry, Spacing & Stroke Rules

- **Corner radii:**
  - `r = 8 px`: modal cards (`close.jpg`, `recover1.jpg` notice card), dialog buttons (`30 px` height), warning banners (`recharge1.jpg`)
  - `r = 6 px`: mode badges (`83×23`, `107×22`), active sidebar tab pill (`131×41`)
  - `r = 4 px`: compact status pills (`HOLD` `48×15`, `REL` `36×15`)
  - `r = 2 px`: battery level segments (`cell0..9.jpg`, `10 px` tall)
- **Stroke widths:**
  - Hairlines `< 2 px` are avoided for primary icons and electrical symbols (all electrical symbols `⎓`, `~`, `Ω`, capacitor plates, warning triangle, plug use `2.0–2.5 px` strokes).
  - Structural separators (`1 px` in `border.subtle` `#293442`) are allowed only for low-emphasis dividers where crisp pixel alignment matters.
- **Black-border overlay contract (enforced by `tools/validate.py`):**
  - Any non-fullscreen asset whose stock counterpart has `border_max <= 16` **must** keep a pure `#000000` 1 px border (`<= 12/255` after Q93 JPEG encoding).
  - In practice, we apply a clean `>= 1 px` `#000000` outer margin to **all** overlay badges, numerals, and standalone dialog panels unless an asset physically tiles edge-to-edge with a neighbor (e.g., `cell/` stitched header bar, `menu/english/mode_set.jpg` right divider edge).

---

## 5. Interactive & Semantic States

| State | Fill | Border | Text / Icon | Indicator |
|---|---|---|---|---|
| **Idle / Unselected** | `surface.2` `#182029` | 1 px `border.subtle` `#293442` | `text.primary` / `text.secondary` | — |
| **Focused / Selected (Tab)** | `accent.cyan.bg` `#082431` | 1 px `accent.cyan.dk` `#08384A` | `text.primary` `#F7F7F7` (SemiBold) | 3 px left bar `accent.cyan` `#29C7FF` |
| **Focused / Selected (Button)** | `accent.cyan` `#29C7FF` | none | `#000000` (SemiBold) | Solid cyan fill |
| **Destructive Confirm Focus** | `sem.amber` `#FFB221` | none | `#000000` (SemiBold) | Solid amber fill (`Reset` focused) |
| **Active Modifier (`REL`)** | `accent.cyan` `#29C7FF` | none | `#000000` (Bold) | Solid cyan compact pill |
| **Active Freeze (`HOLD`)** | `sem.amber` `#FFB221` | none | `#000000` (Bold) | Solid amber compact pill |
| **Caution / Notice** | `surface.1` `#101418` + `sem.amber.dk` header | 1.5 px `sem.amber` `#FFB221` | `sem.amber` title / `text.primary` body | Vector caution triangle |
| **Danger / Critical** | `surface.1` `#101418` + `sem.red.dk` header | 2 px `sem.red` `#FF4D52` | `sem.red` title / `text.primary` body | Vector alert triangle / critical battery |

---

## 6. Iconography Style

All UI icons and electrical symbols are code-drawn as geometric vectors (2× supersampled then downsampled with Lanczos ONLY for smooth vector anti-aliasing on pure geometric shapes — never for text!):
- **Electrical symbols:** Crisp 2 px rounded-cap strokes for DC (`⎓` solid bar over 3 dashes), AC (`~` true sine curve), capacitance (parallel plates + leads), ohm (`Ω` clean typographic/vector hybrid), diode + continuity waves.
- **Status icons:** Geometric battery silhouette with terminal nub, rounded equilateral warning triangle with `!`, clean power plug icon (`recharge.jpg`).

---

## 7. Asset Family Specifications & Reverse-Engineered Constraints

> **Important stock-asset discovery:** Inspection of `reference/mode/` and `reference/history/` reveals that **`*_c.jpg` is the Simplified Chinese label variant**, not a selected/highlighted state (e.g., `mode/dc_v.jpg` 83×23 = `V⎓`, while `mode/dc_v_c.jpg` 107×22 = `直流电压`; `mode/mode2_max.jpg` = `Min/Max`, `mode/mode2_max_c.jpg` = `最小/最大`). In `menu/`, trailing underscore **`*_` IS the selected/focused state** (e.g., `menu/mode1_.jpg`, `menu/15min_.jpg`), except `menu/english/history_.jpg` which is the table header (`Mode  Measured`).

| Asset Family | Exact Sizes | Treatment & Firmware Layout Notes |
|---|---|---|
| **`num/`** (17 files) | `33×51` (`radix.jpg`: `14×51`) | Tabular `InterDisplay-SemiBold` (`tnum`) in `#F7FBFF` on `#000000`, shared baseline `y=46`, cap top `y=4`, 1 px pure-black outer margin on every glyph. `radix` is a 6×6 rounded dot on `y=46`; `minus` is a centered 20×4 rounded bar at `y=24`. |
| **`units/`** (16 files) | `12..35 × 13` | **Phase 2 enlarged:** `Inter-Bold 16 px` in `accent.cyan` `#29C7FF` on `#000000` (full 12 px cap height inside 13 px box, shared baseline `y=12`; `µ` rendered at 14 px lifted 2 px so `µA`/`µF` descenders never clip). |
| **`mode/`** (Theme 1 + Theme 2, 57 files) | `83×23`, `107×22`, `34×50`, `20×126`, `204×18`, `48×15`, `36×15` | **Theme 1:** soft rounded pills (`r=5.5`) with `#F7F7F7` quantity + `#29C7FF` coupling (`⎓`, `~`, `—/~`, `-||-`, diode+continuity waves) and `Noto Sans CJK SC` `*_c` variants. Fixes stock `mode/组 1.jpg` typo (`ATUO` → `AUTO`). **Theme 2 (`mode2_*`):** distinct 45°-chamfered vertical badges (`34×50` intl, `20×126` vertical CN) with cyan top/bottom accent bars and chamfered Min/Max bar (`mode2_max*`). Fixes stock AC/DC swap (`mode2_ac_v` = `V ~`, `mode2_dc_v` = `V ⎓`). |
| **`cell/` & `cell_rin.jpg`** (15 files) | Stitched top rail + `cell0..9` (`202×10`) + bottom rail (`320×27`) | 5-piece stitched top header + matching bottom U-rail (`cell_rin.jpg`, 1 px pure-black border). `cell0..9` transitions red (0) → amber (1–2) → green (3–9). |
| **`gImage*`** (9 files) | `260×240` + 8 depth sub-tiles (`up1..4`, `down1..4`) | 4-tier subtle dark-cyan horizon framing leaving central reading zone (`y=72..176`) pure `#000000`; active sub-tiles align 1:1 with master tiers. |
| **`mode3_*`** (8 files) | `101×100` (left/right) + `79×51` (center) | Unified 281×100 3-zone semicircular Monitor-mode gauge sliced seamlessly at `x=0..101 / 101..180 / 180..281` with inner arc strictly `y<=47.5` inside center `H=51` tile: Cyan (`MIN`), Semantic Green (`In-Range`), Red (`MAX`). |
| **`live*` & `ncv*` & `motif2/*`** (40 files) | `320×240` full-screen + wave overlays + Theme 2 chamfered rails | Procedurally rendered 2× supersampled horizontal copper-core wire (`y=112..131`) shared identically across all states so mode transitions have zero jitter. Theme 1 (`ncv*`) uses smooth elliptical rings; Theme 2 (`motif2/*`) uses 45°-chamfered angular chevrons + chamfered telemetry rails (`electric_frame`, `menu_adorn1/2`, `mode1_adorn1/2`, `mode3_value`). Overlay zones strictly `#000000`; wave tiles carry `>= 2 px` pure-black borders. |
| **`history/`** (20 files) | `76×16` (intl), `28..74 × 15..16` (CN) | Crisp function tags (`V ⎓`, `V ~`, `A ⎓`, `A ~`, `mA ⎓`, `mA ~`, `Ω`, `-||-`, `Hz`, `°C/°F`, diode+continuity + CJK `*_c` twins) with guaranteed 1 px black border where required. |
| **`time/`** (10 files) | `55×30` (`1s`..`10s`) | Tabular `InterDisplay-Bold 24 px` semantic red `#FF4D52` countdown digits + `#C6CFD6` `s` unit on `#000000`, slotting cleanly into `close.jpg`. |
| **`menu/` shared controls** (39 files) | Radio tiles, sliders (`168×24`), threshold input pieces (`value1.jpg` `189×240`), `about.jpg` (`189×76`), `recharge.jpg` (`75×196`) | Modern circular radio indicators (`#C6CFD6` idle, `#29C7FF` selected), 3-level sun+bar brightness sliders (`lighting1`=100%, `lighting2`=65%, `lighting3`=30%), pixel-stitched 6-row threshold inputs, brand-neutral `DMT-99 / TRUE RMS · 9999 COUNTS` About card. |
| **`menu/{english,german,chinese,japanese,portuguese,russian}/*`** (145 files) | 27 panels × 5 languages + 10 Chinese panels | Single-line `15 px SemiBold` `#C6CFD6` idle sidebar rows + cyan-accented `#082431` active tabs; modern radio cards (`mode1..3`); cyan-pipped section headings; Theme 2 chamfered `mode3_value` banners; amber-focused destructive `Reset` confirmations; red charging banners; language-matched `close.jpg` countdown slots (`y=60..92` EN/JP/PT/RU, `y=45..76` DE, `y=30..66` CN). Fixes stock German bugs (`lan`/`light` swap, `mode1`/`mode3` swap, untranslated `poweroff`). |
| **`on.jpg` & `on1.jpg`** (2 files) | `320×240` | Neutral brand-clean **DMT-99** boot splash (replaces Joy-IT OEM splash on `on1.jpg` with the identical DMT-99 art). |
