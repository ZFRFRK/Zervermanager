---
version: 1
slug: "dashboard"
primary_target: "dashboard"
related_targets: []
---

# Final Approved Surface Brief: Zervermanager Dashboard

- **Target:** `web_config/index.html#page-dashboard` (route: Dashboard)
- **Mode:** Operate
- **Status:** Approved — final design brief; implementation not started
- **Approved:** 2026-12-25
- **Sources of truth:** `PRODUCT.md`, `.impeccable/critique/2026-12-25T02-09-08Z__web-config-index-html.md`, incumbent `DESIGN.md`

## 1. Job and audience

A solo self-hoster or small-office operator on a trusted LAN opens the dashboard to answer one question: **is the Debian host healthy, and what needs attention next?** They may be on a desktop, tablet, or phone; they may be a less-experienced administrator or a keyboard-first technical operator. This is a working tool, not a landing page.

## 2. Outcome and proof

**Primary outcome:** within one scan, see whether core services and system resources are healthy, identify any failing service, and take the next safe action (inspect, start/restart, or open the relevant workspace). Success means real server work completed with truthful state and live output.

**Product-specific proof:** grouped Debian-server navigation; live health for Apache2, Nginx, BIND9, MariaDB, Postfix, Dovecot, and UFW; real 6-minute resource history; a terminal/task workbench and command palette. No fabricated metrics, no simulated progress, no generic SaaS card grid.

## 3. Selected direction

### The Operator's Desktop

A calm, premium Linux-native workbench. Hyprland is the **discipline, not the costume**: tiled panes, a persistent rail, a slim status bar, and a keyboard-first command layer. The interface should feel like a purpose-built Debian control surface — not a desktop screenshot, a game skin, or a generic AI dashboard.

**Pinned direction (from the brief):** "A premium, professional Linux-inspired server management application" with "Hyprland desktop environment," "modern Linux desktop interfaces," "premium developer and infrastructure tools," and "JetBrainsMono Nerd Font." Keep the desktop-inspired persistent sidebar, grouped server navigation, dashboard service overview, terminal and task-oriented workbench, command palette, keyboard navigation, and dark, sophisticated interface.

**Visual authority**

- **Ground:** deep graphite/ink surfaces with a cool slate undertone; depth by lightness and hairlines, not glows or drop shadows.
- **Accent:** one restrained interactive signal (signal blue) for primary action, focus, and selection; semantic jade/amber/rose only for state, always paired with a label, icon, or shape. Retire decorative violet/cyan as competing action colors.
- **Type:** JetBrainsMono Nerd Font at **100% scale**, self-hosted WOFF2. Prose and controls use a clear UI voice; terminal output, metrics, timestamps, keycaps, and machine labels use the data voice. No italic display garnish, no fluid type that shrinks below readable sizes.
- **Motion:** state feedback only (roughly 150–250ms). No page-load choreography, no iris reveal, no decorative bounce. `prefers-reduced-motion: reduce` is honored by default; the Motion control initializes from OS preference plus saved choice.
- **Cleanup:** remove **all Arknights and Arknights: Endfield references** from the product — lore, trivia, the site-creation ticker, game-themed terminology, decorative assets and animations, and related CSS and JavaScript (including `web_config/makesite.js`, `.zx-fact*` styles in `web_config/style.css`, and related copy). Replace the ticker with genuine operation progress or no additional content. Remove ornamental gradients, halos, marquees, scanlines, and decorative grid textures. Keep the dark sophistication through surface discipline, not effects.

**Structural and interaction thesis**

Keep the desktop-inspired persistent sidebar, grouped server navigation, dashboard service overview, terminal/task workbench, command palette, and keyboard shortcuts. Let the workbench stay quiet until state or action needs attention.

**Signature move:** the **health-first dashboard order** paired with the **live console dock**. On desktop, task pages keep the tiled form + sticky terminal. On small screens, the failing service and its next action appear directly below the header, before passive metrics; the console stacks below the form at full width.

**Focal moment:** the first viewport answers "is anything down?" with a truthful state label and a direct next action. Resource tiles and the service grid support that answer instead of competing with it.

**Implementation consequence:** 100% scale layout; semantic tokens for surfaces, text, state, and controls; one authoritative operation state machine; accessible tabs, fields, cards, and action names; a single-column mobile workbench; real disabled, read-only, and destructive semantics. Preserve every backend behavior and API contract.

## 4. Scope and boundaries

**In scope:** the dashboard surface and the shared shell/components it uses — sidebar, top status bar, service cards, resource tiles, command palette, shortcut help, and loading/offline/empty states — plus the cross-surface visual rules needed for coherence with task pages.

**Out of scope:** adding authentication; inventing server features; changing API contracts; replacing the Python/stdlib backend or the framework-free frontend; rewriting product copy beyond removing game/fandom references and correcting misleading labels.

**Must remain untouched:** all existing backend functionality and API contracts; CLI/Web parity; the trusted-LAN security reality (the Web UI is unauthenticated and includes a real shell — never present it as public-internet safe); command palette and keyboard navigation; Simple view and the optional glass theme with their existing functionality (default flat-dark theme prioritized first; glass must never compromise accessibility); tutorial video; splash/loading functionality (retained with simplified visuals and truthful loading feedback).

**Anti-goals:** generic AI dashboard aesthetics; any Arknights or Arknights: Endfield reference (lore, trivia, terminology, decorative assets or animation, related CSS/JS); the site-creation ticker; card-everything layouts; excessive rounding; gradient text; glow halos; decorative animation; glassmorphism in the default theme; shrinking the whole UI with global zoom; color-only status; fake disabled states; modal-for-everything.

## 5. States and ranges

Realistic content: seven core services with running/stopped/degraded/unknown states; four resource tiles (CPU, memory, temperature, uptime) with 6-minute history; zero to seven services healthy; additional site, DNS, database, container, and backup counts on other pages. The dashboard must handle:

- first load/checking, all healthy, one or more down or degraded;
- sensor unavailable ("Waiting for sensor…" / no data);
- disconnected/offline with retry;
- long service names and real labels;
- 390px phone, 600–860px tablet, 1024px compact desktop, wide desktop.

Operation states are **idle, running, success, error, cancelled/unknown**. A running operation must never display as done. Empty states teach the next step; loading uses stable placeholders rather than misleading progress.

## 6. Interaction and layout

**Desktop (≥1000px):** persistent left sidebar grouped Overview / Sites / Database / System / Support; slim top bar with breadcrumb, service health, clock, Simple view, and reload. Dashboard order: page header → health summary/failing services → quick launch → resources → service grid. Task pages keep the two-pane form + sticky live console. Tables keep priority columns and a visible overflow cue.

**Tablet and mobile:** sidebar becomes a single horizontal nav strip; never wrap into a multi-line block. Touch targets are at least 44px at ≤600px; inputs are 16px to avoid iOS zoom. Dashboard order on small screens: page header → failing-service summary/action → resources (2×2) → service grid. Split panes collapse to one column; the console stacks below the form at full width. Site-type tabs use full-label rows or horizontal scroll — never clipped labels. Secondary top-bar actions move into a labeled overflow menu instead of unlabeled icon-only controls. Tables become stacked rows or priority columns with actions always visible.

**Affordances and feedback:** read-only inspection is visually and semantically separate from mutation. Destructive or risky actions require explicit confirmation and enforced acknowledgment; harmless actions run directly with clear progress feedback. Current-state actions are truly disabled or hidden. Every service action names its target ("Start Apache2"). Focus-visible is clear. Palette and tabs follow ARIA patterns. Validation errors are tied to fields and announced. Page changes sync to history/hash so Back and deep links work.

## 7. Constraints and confirmed decisions

**Constraints:** framework-free HTML, CSS, and vanilla JavaScript in `web_config/`; self-hosted JetBrainsMono Nerd Font WOFF2; no new dependencies; preserve all existing functionality and backend contracts; no auth invention; no feature invention. Prefer existing tokens and consolidate raw color/radius drift as components are touched.

**Confirmed decisions (approved):**

- **Accessibility:** adopt **WCAG 2.2 AA** as the enforced baseline. Use **44px minimum touch targets** as the mobile design target. Ensure proper contrast, keyboard navigation, accessible names, semantic controls, and reduced motion.
- **Responsive design:** phone widths are first-class supported environments. All major administration workflows must remain usable, with no broken split panes, clipped tabs, or inaccessible actions.
- **Existing optional features:** retain the optional glass theme and Simple view with their existing functionality. Prioritize the default flat-dark theme first. The glass theme must never compromise accessibility.
- **Splash and loading:** retain the existing splash/loading functionality, simplify its visual presentation, remove decorative iris reveals, conic gradients, and unnecessary animations, and use clear, truthful loading feedback.
- **Brand cleanup:** remove **all Arknights and Arknights: Endfield references** from the product — lore and trivia, the site-creation ticker, game-themed terminology, decorative assets and animations, and related CSS and JavaScript. Replace the ticker with genuine operation progress or no additional content.

## Critique response (highest priority)

| Finding | Direction response |
|---|---|
| **F1 P0** — mobile split-pane broken | Single-column mobile workbench; tiled panes only at desktop; console stacks full-width; full-label or scrolling tabs; regression at 390/600/860/1024. |
| **F2/F10 P1** — contradictory running state + Arknights/Endfield lore ticker | One authoritative operation state; running wins over done; remove the ticker and every Arknights/Endfield reference (lore, trivia, terminology, decorative assets/animations, CSS/JS); replace with genuine operation progress or nothing. |
| **F4/F5/F8 P1** — 0.8 zoom, contrast, reduced motion | 100% scale with readable type and true 44px targets; dark ink on blue or a darker blue; raise dim-text contrast; OS reduced motion honored by default, Motion initialized from OS + saved choice. |
| **F6/F7/F11 P1** — tabs, forms, card semantics | WAI-ARIA tabs; programmatic labels; service-specific action names; real button semantics; clickable cards are not role-less tabbable divs. |
| **F9 P1** — read-only vs destructive Network flow | Separate inspect from mutate; label the action by intent; hide the SSH warning for reads; require and enforce acknowledgment for mutations. |
| **F3 P1** — color-only service pips | Pair state with icon/shape/text and a visible state label; include Dovecot; keep accessible names. |
| **F12 P1** — clipped mobile site-type tabs | Full-label rows or horizontal scroll; never truncate option names. |
| **F13/F14 P2** — modal friction + fake disabled | Confirm only destructive/risky actions; run harmless actions directly; use real disabled or hidden state. |
| **F15/F16 P2** — mobile topbar and tables | Labeled overflow menu for secondary actions; stacked rows or priority columns; actions stay visible. |
| **F17/F18 P2** — 1024 clipping and mobile priority | 2×2 resources below ~1180px; failing-service summary directly below the header on phones. |
| **F19/F22/F24/F23** — history, breadcrumb, help, tokens | History/hash sync; flexible breadcrumb; help audited from the real page inventory; consolidate semantic tokens and remove dead overrides. |

## Assumptions

- This brief is approved; implementation has not started and no application source, `PRODUCT.md`, `DESIGN.md`, or `README.md` was modified during shaping.
- The user's KEEP/REMOVE/identity instructions and the four confirmed decisions are binding; no new product features are proposed.
- Existing optional surfaces (glass theme, Simple view, tutorial video, splash) remain in scope with their behavior preserved; glass must never compromise accessibility, and splash visuals are simplified while loading feedback stays truthful.
- "Highest-priority" means the critique's P0 and P1 findings; P2/P3 items are included where they directly shape the direction.
