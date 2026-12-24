---
name: Zervermanager
description: A Hyprland-inspired server management interface for Debian — dense, dark, and keyboard-first.
colors:
  signal-blue: "#33a6ff"
  signal-blue-hover: "#5db5ff"
  relay-violet: "#8b72f8"
  ice-cyan: "#55d6e8"
  jade-green: "#8bd49c"
  amber-warn: "#f2c879"
  rose-danger: "#f07885"
  void: "#090b10"
  base: "#0b0d12"
  surface: "#121722"
  elevated: "#1a2230"
  float: "#232c3d"
  input: "#0e1118"
  border: "#293345"
  border-light: "#3a4a63"
  text: "#e8edf5"
  text-muted: "#98a4b5"
  text-dim: "#6d7a8d"
  selected-pill: "oklch(.95 .03 295)"
  selected-ink: "oklch(.26 .09 295)"
typography:
  display:
    fontFamily: "'JetBrainsMono Nerd Font', 'JetBrainsMono NF', 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: "clamp(1.75rem, 2.6vw, 2.25rem)"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "-0.025em"
  headline:
    fontFamily: "'JetBrainsMono Nerd Font', 'JetBrainsMono NF', 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: "clamp(1.5rem, 2.2vw, 1.875rem)"
    fontWeight: 700
    lineHeight: 1.16
    letterSpacing: "-0.02em"
  title:
    fontFamily: "'JetBrainsMono Nerd Font', 'JetBrainsMono NF', 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: "1.125rem"
    fontWeight: 600
    lineHeight: 1.35
    letterSpacing: "0"
  body:
    fontFamily: "'JetBrainsMono Nerd Font', 'JetBrainsMono NF', 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: "0.9375rem"
    fontWeight: 400
    lineHeight: 1.65
    letterSpacing: "0"
  label:
    fontFamily: "'JetBrainsMono Nerd Font', 'JetBrainsMono NF', 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: "0.875rem"
    fontWeight: 500
    lineHeight: 1.4
    letterSpacing: "0"
  mono-label:
    fontFamily: "'JetBrainsMono Nerd Font', 'JetBrainsMono NF', 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: "0.875rem"
    fontWeight: 500
    lineHeight: 1.4
    letterSpacing: "0.08em"
  serif-accent:
    fontFamily: "'JetBrainsMono Nerd Font', 'JetBrainsMono NF', 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace"
    fontSize: "1.12em"
    fontWeight: 400
    fontStyle: "italic"
    lineHeight: 1
    letterSpacing: "-0.01em"
rounded:
  xs: "6px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "18px"
  box: "22px"
  pill: "999px"
components:
  button-primary:
    backgroundColor: "{colors.signal-blue}"
    textColor: "#ffffff"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "8px 24px"
    height: "38px"
  button-primary-hover:
    backgroundColor: "{colors.signal-blue-hover}"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.text-muted}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "8px 14px"
    height: "38px"
  button-danger-solid:
    backgroundColor: "#be123c"
    textColor: "#ffffff"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "8px 24px"
    height: "38px"
  button-small:
    backgroundColor: "transparent"
    textColor: "{colors.text-muted}"
    typography: "{typography.label}"
    rounded: "{rounded.xs}"
    padding: "4px 9px"
    height: "28px"
  input:
    backgroundColor: "{colors.input}"
    textColor: "{colors.text}"
    typography: "{typography.body}"
    rounded: "{rounded.sm}"
    padding: "9px 11px"
    height: "44px"
  card:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.text}"
    rounded: "{rounded.box}"
    padding: "20px"
  nav-item:
    backgroundColor: "transparent"
    textColor: "{colors.text-muted}"
    typography: "{typography.label}"
    rounded: "14px"
    padding: "7px 10px"
    height: "42px"
  nav-item-active:
    backgroundColor: "{colors.selected-pill}"
    textColor: "{colors.selected-ink}"
  tab-active:
    backgroundColor: "{colors.selected-pill}"
    textColor: "{colors.selected-ink}"
    rounded: "{rounded.sm}"
    padding: "6px 10px"
  modal:
    backgroundColor: "{colors.float}"
    textColor: "{colors.text}"
    rounded: "{rounded.xl}"
    padding: "22px"
---

# Design System: Zervermanager

## Overview
**Creative North Star: "The Tiled Workbench"**

Zervermanager reads like a well-tuned window manager: slate panes, hairline borders, one signal-blue action per view, and motion that only confirms state. The Hyprland reference lives in layout discipline and the waybar, not in a screenshot of someone's desktop. The interface should feel calm, exact, and watchful — quiet surfaces and steady rhythm, precision over decoration, a server that is watched rather than advertised.

Flat dark is the primary system: a charcoal-slate foundation with depth built from lightness, solid hairlines, and a restrained accent family. The frosted `glass` theme is a controlled alternate that changes surfaces and backdrop only, keeping the same accents, typography, radii, and semantics. Motion is feedback, not flourish: fast press response, soft ease-out entrances, 30ms row stagger, and a first-class reduced-motion switch.

**Key Characteristics:**
- Charcoal-slate surfaces stepped by lightness, never by drop shadow.
- One interactive signal: Signal Blue for actions, Relay Violet for secondary selection, Ice Cyan for small highlights and status glints.
- JetBrainsMono Nerd Font for every text role; italic stays an accent only.
- Compact 80% presentation zoom with 12px tiling gaps; 22px card radius against 8px control radius.
- Keyboard-first operation with `g`-prefixed shortcuts, a command palette, and a waybar that always shows where you are.

## Colors
A charcoal-slate foundation with one blue interactive signal, a violet secondary, a cyan highlight, and three semantic tones.

### Primary
- **Signal Blue** (#33a6ff): The single interactive accent — primary button fill, focus rings, links, active icon color, selection wash, and meter fills. Alias of `--zx-blue` / `--accent`.
- **Signal Blue Hover** (#5db5ff): Hover state for the primary button and blue interactive text.

### Secondary
- **Relay Violet** (#8b72f8): Secondary accent and the "other end" of the accent gradient — active tab/selection pill washes, brand mark gradient, secondary chart tone, and the unfocused edge of `--hy-border`.

### Tertiary
- **Ice Cyan** (#55d6e8): Small highlights only — eyebrow tick, meter start, terminal caret, selected-tab caption, focus glint. Never a full-surface fill.

### Semantic
- **Jade Green** (#8bd49c): Success, running services, healthy health tile, valid fields, positive badges.
- **Amber Warn** (#f2c879): Warnings, partial health, caution badges, WIP markers.
- **Rose Danger** (#f07885): Errors, stopped services, destructive actions, offline banner, invalid fields.

### Neutral
- **Void** (#090b10): App backdrop behind the shell (`--bg-void`).
- **Base** (#0b0d12): Main content surface (`--bg-base`), the lowest rung of the slate ladder.
- **Surface** (#121722): Sidebar, cards, top bar, tiles (`--bg-surface`).
- **Elevated** (#1a2230): Raised controls and sticky top bar tint (`--bg-elevated`).
- **Float** (#232c3d): Floating layers — select menus, dialogs, modals, toasts, tooltips, palette (`--bg-float`).
- **Input** (#0e1118): Recessed wells — form fields, terminal page, search inputs (`--bg-input`).
- **Border** (#293345): Default hairline on cards, controls, tables, and panels (`--border`).
- **Border Light** (#3a4a63): Hover and active borders, dividers on floating layers (`--border-light`).
- **Text** (#e8edf5): Primary reading text and headings (`--text`).
- **Text Muted** (#98a4b5): Secondary copy, labels, inactive nav items (`--text-muted`).
- **Text Dim** (#6d7a8d): Captions, placeholders, metadata, section titles (`--text-dim`).
- **Selected Pill** (oklch(.95 .03 295)): Lavender fill for the active nav row, active tab, and segmented-filter selection (`--gl-pill`). The `glass` theme overrides this to oklch(.93 .045 275).
- **Selected Ink** (oklch(.26 .09 295)): Dark ink that sits on the Selected Pill (`--gl-pill-ink`). The `glass` theme overrides this to oklch(.24 .08 280).

### Named Rules
**The One Signal Rule.** Signal Blue is the only interactive accent. Relay Violet may mark secondary selection and gradients; Ice Cyan may glint but never become a second button color. If two things on a screen compete as "the action," one is wrong.

**The Slate Ladder Rule.** Depth is lightness: Void → Base → Surface → Elevated → Float. Never promote a resting card by adding a bigger shadow; promote it by moving it up the ladder or adding a hairline.

**The Theme Parity Rule.** `data-theme="glass"` changes surfaces, backdrop, and blur only. Accent roles, semantic colors, typography, radii, and layout stay identical between the flat dark default and the frosted alternate.

## Typography
**One Family, Three Voices:** JetBrainsMono Nerd Font (self-hosted WOFF2 in `web_config/fonts/`) carries every role in Regular 400, Medium 500, Bold 700, and Italic 400. There is no second family: prose uses 400, UI labels 500, headings and key emphasis 700, and italic remains a narrow accent. Tracking stays `0` through normal UI and only goes negative on display and headline sizes.

### Hierarchy
- **Display** (700, `clamp(1.75rem, 2.6vw, 2.25rem)`, 1.1, `-0.025em`): Dashboard hero title only, with the final word optionally set in italic mono.
- **Headline** (700, `clamp(1.5rem, 2.2vw, 1.875rem)`, 1.16, `-0.02em`): Page titles inside `.page-header`; gradient white-to-blue text in the default theme, solid white inside the glass hero.
- **Title** (600, `1.125rem`, 1.35, `0`): Card headings, modal and dialog titles, section headings.
- **Body** (400, `0.9375rem`, 1.65, `0`): Paragraphs, descriptions, form values; measure capped at `62ch` for page subtitles.
- **Label** (500, `0.875rem`, 1.4, `0`): Buttons, nav rows, form labels, tabs, table headers.
- **Mono label** (500, `0.875rem`, 1.4, `0.08em` tracking, uppercase where noted): Eyebrows, section heads, badges, table headers, timestamps, metrics, keycap hints, and the waybar clock.
- **Italic accent** (400 italic, `1.12em`, `-0.01em`): The final word of page titles and the splash wordmark ("Zerver*manager*"); never body copy.

### Named Rules
**The Reading/Machine Voice Rule.** One face speaks both roles: prose and controls use Regular/Medium with ligatures disabled, while code, terminal output, metrics, keycaps, timestamps, and section labels use mono-contextual ligatures and tabular numerals where values align.

**The Italic Accent Rule.** Italic JetBrainsMono Nerd Font appears only on the last word of a title or the splash wordmark. It is seasoning, never a second heading face.

## Layout
The shell is a tiling surface: a 244px sidebar (68px collapsed) beside a scrolling main column, with 12px outer padding and 12px gaps at desktop. The whole document is presented at 80% zoom (`--ui-zoom: .8`) for compact infrastructure density, and viewport-height math uses `dvh` with a `vh` fallback. Content columns cap at `1120px` (`--content-w`); `.page-section` may widen to `min(1280px, 100%)`.

At ≥1000px the dashboard is a strict single column: hero card → shortcut strip → system section head → four vitals tiles → services section head → two-column service grid with a full-width health bar. Workspace pages (Create site, Server control, Install services, MariaDB, DNS, Network) split into a form pane and a sticky terminal pane: Create site uses `minmax(0, 1.35fr) / minmax(360px, 1fr)` with the terminal sticky at `top: 96px`; other pages use an even two-pane split with the same sticky behavior.

Breakpoints: `1180px` dashboard composition, `1000px` two-pane workspace, `860px` the sidebar becomes a top bar with one horizontally scrolling nav strip, `600px` phone refinements (app-bar brand row, 44px touch targets, 16px inputs to prevent iOS zoom, safe-area padding). The sidebar auto-collapses below 1024px on tablet widths.

Spacing follows a 4px base with recurring steps of 6, 8, 10, 12, 14, 16, 18, 20, 24, 26, and 32px. Card padding is 20px (clamped 20–30px; Create site 22–34px); grid gaps are 12–14px; section heads separate with `26px` above and `12px` below; form groups are 16px apart. Tables keep `12px 16px` cells with a sticky, blurred header.

### Named Rules
**The 12px Tiling Rule.** App padding, app gap, dashboard tile gap, and the Hyprland window gap all resolve to `12px`. Panes should feel adjacent like tiled windows, not floating islands.

**The Sticky Terminal Rule.** On any workspace page at ≥1000px, the console pane sticks at `top: 96px` and matches the form pane's top edge; on smaller screens it stacks below at 200–260px height.

**The Mobile Strip Rule.** At ≤860px the sidebar is no longer a column: brand row first, then a single horizontal scrolling nav strip with section titles removed. Never wrap the nav into a multi-line block on small screens.

## Elevation & Depth
Depth comes from the slate ladder and 1px hairlines, not from drop shadows. Cards and resting tiles sit on Surface with a faint `--glass` gradient sheen (`linear-gradient(180deg, rgba(255,255,255,.045), rgba(255,255,255,.012))`) and an inset edge highlight (`--edge`). Dashboard vitals add one soft ambient shadow; everything else rests flat. Floating layers — select menus, dialogs, modals, toasts, tooltips, the palette, and the stuck top bar — move to Float and receive the only substantial shadows in the system. Full-screen scrims are solid dark (`rgba(5,4,10,.72)`) with no backdrop blur; blur is reserved for the glass theme's panels and the thin strip above the sticky top bar.

**Shadow Vocabulary**
- `--edge` = `inset 0 1px 0 rgba(255,255,255,.06), inset 0 0 0 1px rgba(255,255,255,.02)` — resting cards, tiles, nav chips, summary rows.
- `0 4px 16px rgb(51 166 255 / .25), inset 0 1px 0 rgb(255 255 255 / .22)` — primary button only.
- `0 12px 32px rgb(0 0 0 / .35)` — toast and stuck top bar.
- `0 10px 28px rgba(0,0,0,.28)` — dashboard vitals tiles (combined with `--edge`).
- `inset 0 1px 0 oklch(1 0 0 / .07), 0 24px 60px oklch(0 0 0 / .55)` — floating layers (select menu, dialog, modal, toast, tooltip, palette).
- `0 20px 48px rgba(0,0,0,.45)` — sidebar (`--shadow-deep`).
- Glass theme panels: `0 30px 80px rgb(0 0 0 / .45), inset 0 1px 0 rgb(255 255 255 / .14)` with `backdrop-filter: blur(26px) saturate(1.4)`.
- Glass theme cards: `0 12px 34px rgb(0 0 0 / .28), inset 0 1px 0 rgb(255 255 255 / .12)`.

### Named Rules
**The Lightness Ladder Rule.** Promote depth through surface lightness first: Base < Surface < Elevated < Float. A resting card gets no shadow beyond the inset edge.

**The Floating-Layer Rule.** Only overlays and the stuck top bar cast a real shadow. If an in-flow element wants a drop shadow, it probably wants a lighter surface or a hairline instead.

**The Glass-Is-Surface-Only Rule.** In the glass theme, blur and translucency apply to panels, cards, top bar, and terminal chrome — never to text contrast, accent meaning, or the dark scrim behind modals.

## Shapes
The form language is rounded but controlled. Controls use an 8px radius (`--radius-sm`), micro elements 6px (`--radius-xs`), inline icon tiles 8–13px, nav rows 14px, cards 22px (`--r-box`), the dashboard hero 26px, the sidebar rail 28px, and modals/dialogs 18px (`--radius-xl`). Pills (launch chips, filter counts, badges, switches, brand version chip) use `999px`. Tabs are a 14px container with 6px padding and 8px inner buttons so the nested corners stay concentric; the sliding pill shares the inner radius.

Borders are 1px solid slate (`--border` #293345), lifting to `--border-light` (#3a4a63) on hover or when a floating layer needs definition. A single gradient — `linear-gradient(135deg in oklch, #55d6e8, #8b72f8 55%, #33a6ff)` — is reserved for the thin active-border line, the hero card, title text, splashes, and selected-tab washes. Cards clip their contents (`overflow: hidden`); the sidebar stays `overflow: visible` so tooltips can escape; terminals use a 12px radius.

### Named Rules
**The Concentric Corner Rule.** Inner radius = outer radius − padding. Tabs (14px with 6px padding → 8px inner), segmented controls (12px/4px → 8px), and icon tiles inside cards all follow this arithmetic.

**The Hairline Rule.** One-pixel slate borders do the separating work. Never fake separation with heavier strokes, nested boxes, or extra shadows; use whitespace or the next rung of the slate ladder.

## Components
**Buttons.** Quiet, compact, and tactile. The primary action is a solid Signal Blue fill with white text, 8px radius, 38px minimum height, 8px/24px padding, a faint blue glow, and a hand-off to #4ab1ff on hover; pressing scales to 0.97 for 50ms. Secondary and ghost buttons are transparent with a 1px #293345 border and muted text, hovering to a faint white wash and Border Light. Danger buttons stay transparent with rose ink and a rose-tinted border; destructive confirmations fill solid #be123c. Small action buttons (`btn-sm`) are 28px tall, 4px/9px padding, and use blue for Modify/Toggle and rose for Delete. Focus-visible is a 2px Relay Violet outline; disabled drops to 45% opacity.

**Inputs, selects, checkboxes.** Fields are recessed Input wells (#0e1118) with an 8px radius and a 1px hairline; hover lifts the border to Border Light. Focus swaps to Signal Blue with a 3px blue-tinted ring; invalid-after-interaction uses the rose ring. Placeholders are Text Dim. The custom select trigger shares the field look at 38px and its menu floats in Float with a 14px blur, 8px radius, and a violet selection check. Checkboxes are 16px, 5px-radius custom boxes that fill violet (#7c3aed) when checked; on Create site they become 40×24px gradient switches with a sliding white knob.

**Cards and tiles.** Cards sit on Surface with 22px radius, 20px padding (up to 30px on roomy pages), a `--glass` sheen, and the inset `--edge`. Service rows are 42–52px tall grid rows inside 18px-radius tiles; dashboard vitals are 22px-radius tiles with a 2px state-colored top edge, a 40px icon chip, and a large tabular number (up to 2.7rem). Healthy dashboard tiles hover up 2px and shift their border toward the metric color; resting cards only lift their border to Border Light. The health tile is a full-width status bar with a 64px ring.

**Navigation and sidebar.** The sidebar is a cool slate rail (`linear-gradient(180deg, #141927, #0d1017)`) with a 28px radius, a 40px violet-to-blue brand mark, and a mono version chip. Nav rows are 42px tall, 14px radius, with 28px icon tiles and muted text. The active row is a lavender Selected Pill with dark Selected Ink and a blue icon; a JS-tracked sliding pill (`hy-pill--nav`) moves between rows with one 0.46s ease-out glide and no hue cycling. Hover is a quiet white wash with a 2px slide. Collapsed rail is 68px of centered icon tiles; at ≤860px it becomes the horizontal strip described in Layout.

**Top bar (waybar).** A sticky floating bar with 12px radius, `--bg-elevated` at 82% opacity, 1px hairline, 7px/9px padding, and 8px gap: breadcrumb on the left, service pips in the center, clock/phone/simple-view/reload on the right. Buttons are 38px minimum height with 6px radius; the reload action is the only accent-tinted button. On dashboard the duplicate service pips are hidden.

**Tabs and segmented controls.** Tabs live in a dark recessed track (`rgba(0,0,0,.28)`) with a 14px radius and 6px padding. The active tab is the lavender Selected Pill with Selected Ink, a violet caption for `data-sub`, and a soft shadow; inactive tabs are muted and lift to text on hover. Create site uses a five-card stack picker (icon, label, mono caption, 64px minimum height); other workspace pages use captioned tab cards in a tidy two-column grid. Segmented filters follow the same pill logic at 12px/4px.

**Badges and status.** Badges are quiet: 0.875rem, 500–600 weight, a 6px currentColor dot, 3px/10px padding, 999px radius, and a 10% semantic tint with a 30% semantic hairline. Running is jade, stopped is rose, warning is amber, loading is dim with a pulse. Status text in tables uses a 7px glowing dot and matches the semantic color.

**Modals, dialogs, toasts.** Scrims are `rgba(5,4,10,.72)` without blur. Boxes float in Float at 94%, with an 18px radius, `rgb(255 255 255 / .135)` hairline, 22px padding, and the floating-layer shadow; titles are 1rem/600, close buttons 28px ghost squares. Toasts are 12px-radius floating cards in the bottom-left container, stacked to a maximum of three, auto-dismissing after 4s with a draining progress bar and a shallow arc entrance. Focus and selection states stay in Signal Blue.

**Terminal and web terminal.** Both use the mono face on a near-black recessed well with a hairline border and 12px radius. Output terminals (`.terminal`) sit inside workspace panes with a translucent header bar showing Copy/Clear; the dedicated Terminal page uses a 22px card with a title bar, status dot, chip actions, a scrollable `--bg-input` well, and a blinking cyan block caret that stops when motion is reduced. All output is real command output; the pane never simulates results.

**Signature components.**
- **Dashboard hero:** a 26px-radius gradient card (violet/blue radial light over `--glass` + Surface), a mono cyan eyebrow with an 18×2px cyan-to-violet rule, a display title whose last word is italic mono, and a "Connect from phone" chip.
- **Quick-launch chips:** 999px pills in a horizontal scrolling strip; each shows a selection label and cyan mono keycap hints (`g d`, `g s`, …).
- **Create site plan card:** a 22px `--glass` card showing a mono eyebrow, a readiness pill (amber until ready, jade once ready), a gradient progress meter, and key/value rows with mono keys.
- **Command palette and shortcut help:** floating Float panels matching dialog geometry, with blue focus, violet selection highlights, and mono keycaps.
- **Splash screen:** a fixed near-black gradient intro with a 92px ring (cyan → violet → blue conic), a 64px gradient "Z" mark, the `Zerver` + italic mono `manager` wordmark, and a 190px gradient load bar; it exits with a circular iris reveal and is skipped when motion is reduced.

## Do's and Don'ts
### Do:
- **Do** build depth with the slate ladder: Void #090b10 for the backdrop, Base #0b0d12 for main content, Surface #121722 for cards, Elevated #1a2230, and Float #232c3d for overlays.
- **Do** keep Signal Blue #33a6ff as the single interactive accent, hover #5db5ff, Relay Violet #8b72f8 for secondary selection/gradients, and Ice Cyan #55d6e8 only for small highlights.
- **Do** use JetBrainsMono Nerd Font for every role: 0.9375rem body, 0.875rem labels and mono labels (0.08em tracking on section labels), and 400/500/700 weights plus italic as the only accent.
- **Do** use 22px radius for cards, 8px for controls, 14px for nav rows, 18px for modals, and 999px for pills, keeping nested radii concentric (`inner = outer − padding`).
- **Do** apply tabular numerals to metrics, badges, tables, timers, the clock, and toasts.
- **Do** treat `data-theme="glass"` as a surface-only variant: frosted panels, blur, and a cooler blue/violet backdrop, with identical accents, type, radii, and semantics.
- **Do** honour `html[data-motion="reduce"]` and the top-bar Motion toggle: disable entrances, slides, pulses, and the splash while keeping every state legible.
- **Do** keep the terminal and status states honest: real output, truthful loading/success/error styling, and a calm "No data" state when disconnected.

### Don't:
- **Don't** introduce new accent hues or repurpose semantic colors; use `--zx-blue`, `--zx-violet`, `--zx-cyan`, `--zx-green`, `--zx-amber`, and `--zx-rose` rather than hardcoded legacy values.
- **Don't** put gradients, glows, or `backdrop-filter` on primary buttons or resting cards; the primary button is solid Signal Blue, and gradients belong to the hero, title text, thin active borders, selection pills, meters, and splash.
- **Don't** add backdrop blur to full-screen scrims or scanlines to terminals; both were deliberately removed for performance and readability.
- **Don't** use shadows to separate resting cards; use hairlines, whitespace, or the next surface step.
- **Don't** introduce another type family, apply contextual ligatures to prose or headings, or use italic outside the brand accent.
- **Don't** drift into the anti-references: card-everything layouts, glassmorphism in the default theme, oversized headings, excessive rounding, emoji icons, mixed icon styles, or decorative animation.
- **Don't** wrap the mobile nav into a multi-line block or shrink touch targets below 44px at ≤600px; the sidebar is one horizontal strip and inputs stay 16px to avoid iOS zoom.
- **Don't** rely on hue alone for state; pair semantic color with a label, dot, or icon as the components above do.
