# GridShift design brief

GridShift plans a day of work around power cuts for people like Asha, who runs a home bakery in Delhi: the oven and the POS charger need electricity; prepping dough, packing orders and the supplier ledger do not. The product has one job, to say *what to do when* given the power you might not have, and its look should feel like a calm, exact tool for that.

## Direction: "the supply rail"

The idea everything else serves is a **time axis with the supply state drawn on it**. Every timeline in the product (the landing demo, the schedule, the mobile agenda) carries a thin *supply rail* above the work: hatched red where an outage is confirmed, a looser amber hatch where one is planned, and a quiet dotted grey everywhere else, because everywhere else is genuinely *unknown*. Work bars sit below the rail and visibly move out of the red. That one picture explains the product, so it is the memorable element; everything around it stays quiet.

- Left-aligned layouts, a single column of reading, generous whitespace around dense data.
- Hierarchy comes from type size, weight and width, not boxes. Panels exist only where content is a separate object (a modal, a timeline, a data sheet), and they get a hairline, not a shadow stack.
- No eyebrows/kickers, no pastel icon tiles, no decoration that does not encode data.
- Copy is short, specific, sentence case, about the bakery, the oven and power cuts. Caveats live in three consistent places: a status label on the element itself ("Historical", "Unknown", "Simulated"), a tooltip, and the **How we know** drawer that holds every evidence rule in full.

### Reference notes (studied, not copied)
- **Linear / Notion Calendar:** very short headline plus one plain sentence; benefit-led section headings; restraint in colour. Notion's FAQ states limits openly. We do the same.
- **Vercel / GridStatus:** tabular numerals everywhere data changes; a real product panel as the hero instead of an illustration. Our hero *is* the schedule.
- **Octopus Agile:** the uncomfortable fact (prices are volatile) sits near the top, before the pitch. Our hero carries one quiet line: built on past records and the windows you confirm, not a forecast.
- **Electricity Maps:** every estimated value is marked as estimated and the method is one click away. Our status labels + How we know drawer follow that model.
- **Avoided** (seen on Motion, Reclaim): unsourced savings claims, "#1" badges, Lottie decoration, rainbow status badges.

## Type

One family, **Instrument Sans Variable** (self-hosted via `@fontsource-variable/instrument-sans`, OFL), using both its axes:

| Role | Size / line | Weight | Width | Tracking |
|---|---|---|---|---|
| Display (landing hero) | clamp(40px, 6vw, 76px) / 1.02 | 600 | 82 | -0.035em |
| H1 (page title) | 30px / 1.15 | 600 | 88 | -0.02em |
| H2 (section) | 20px / 1.3 | 600 | 92 | -0.01em |
| H3 / strong label | 16px / 1.4 | 600 | 100 | 0 |
| Body | 15px / 1.55 | 400 | 100 | 0 |
| Small / meta | 13px / 1.45 | 450 | 100 | 0 |
| Micro (axis ticks only) | 12px / 1.3 | 500 | 100 | 0.01em |

Nothing in the UI is below 12px; running text is never below 14px. Times, durations and counts use `font-variant-numeric: tabular-nums`. The narrower width at large sizes gives headlines a compact, engineered voice without a second typeface. No monospace face for data labels, no all-caps labels.

## Colour

One accent (deep green, the existing identity, refined) plus semantic status colours. Neutrals lean slightly green so the brand reads in the greys.

| Token | Hex | Use |
|---|---|---|
| `--ink` | `#14221D` | Text, the "now" line |
| `--ink-2` | `#4A5A53` | Secondary text (6.8:1 on paper) |
| `--ink-3` | `#66756E` | Meta text (4.5:1 on paper, 4.8:1 on white) |
| `--paper` | `#F6F8F6` | App background |
| `--surface` | `#FFFFFF` | Panels, modals |
| `--line` | `#DCE3DF` | Hairlines |
| `--forest` | `#0F2E25` | Brand surfaces (landing evidence band, sidebar mark) |
| `--accent` | `#126A4C` | Primary actions, links, focus ring, selected state |
| `--accent-soft` | `#E3F0EA` | Selected rows, active nav |

Semantic status tokens (always paired with a text label or icon, never colour alone):

| Token | Hex | Pattern | Meaning |
|---|---|---|---|
| `--power-available` | stroke `#6E9E1F`, text `#3E6610` (5.7:1), fill `#E6F1CF` | solid | Power-dependent work placed in a window with no known outage. It is about *the plan*, not a claim that supply is on. |
| `--outage-confirmed` | `#B42318` on fill `#FBE4E1` (5.4:1) | dense 45° hatch | A window the user confirmed or simulated. Hard constraint for power tasks. |
| `--outage-planned` | `#A15C00` on fill `#FCEFD9` (4.6:1) | sparse 45° hatch | Announced/planned. Advisory: power tasks are nudged away, not blocked. |
| `--historical` | `#3F5A85` on fill `#E4EAF4` (5.8:1) | solid, muted | Past records (TrustBridge, ESMI). Context only, never a forecast. |
| `--unknown` | stroke `#7A837F`, text `#5E6763` (5.1:1), fill `#EEF0EF` | dotted | No verified signal. Unknown never means reliable power. |
| `--danger` | `#B42318` | | Errors (shares the confirmed-outage red; both mean "this blocks you") |

Flexible (non-electric) work uses neutral `--ink-2` on `--surface` with a hairline, so power work stands out without a rainbow.

## Space and shape

- Spacing scale (4px base): `4, 8, 12, 16, 20, 24, 32, 40, 56, 72, 96` as `--s-1 … --s-11`.
- Radius scale: `--r-sm 6px` (chips, bars), `--r-md 10px` (inputs, buttons), `--r-lg 14px` (panels, modals), `--r-pill 999px` (status labels only). Different radii for different hierarchy, not one radius on everything.
- Elevation: hairline borders by default; a single shadow (`--shadow-pop`) only for things that float (modals, toasts, popovers).
- Layout: app content max 1200px; landing text measure ≤ 64ch. Breakpoints: 390 (phone), 768 (tablet), 1024 (laptop), 1440 (desktop).

## Motion

Motion explains change; it is never ambient.

- Library: `motion` (`motion/react`), wrapped in `<MotionConfig reducedMotion="user">` so every animation honours `prefers-reduced-motion`. CSS transitions use the same tokens and are disabled in the reduced-motion media query.
- Only `transform` and `opacity` animate.
- Durations: `--dur-fast 150ms` (hover/press), `--dur-base 240ms` (enter/exit, toasts), `--dur-slow 400ms` (schedule reflow, hero demo steps). Nothing outside 150–400ms.
- Easing: `--ease-out cubic-bezier(.2,.8,.2,1)` for things arriving, `--ease-in-out cubic-bezier(.65,0,.35,1)` for things moving between places (layout reflow).
- Where motion is used:
  - **Schedule reflow** (the signature): bars use layout animation keyed by task id, so a reschedule slides each bar to its new slot.
  - **Hero demo:** an outage band drops onto the rail, then the bars reflow around it. Plays once on view, can be replayed, and shows the end state immediately with reduced motion.
  - Route transitions: a short fade + 8px rise of the page body.
  - First-view stagger on overview metrics (once per session), count-up on metric numbers.
  - Toasts slide in from the edge they live on; modals fade + scale from 0.98.
  - Buttons: 1px press translate; toggles: knob slides.
  - Landing sections: a single fade/rise as each enters the viewport.
- Not used: looping animations (the one exception is a loading indicator while the scheduler works: an opacity pulse on skeletons and a sliding progress bar), parallax, floating blobs, gradient meshes.
- Scroll reveals on the landing page are CSS transitions switched on by an IntersectionObserver, not a JS animation, so content can never stay hidden if animation frames are delayed. Count-ups always settle on the true value within 600ms.

## Accessibility floor

WCAG AA contrast for all text (ratios above were computed from the hex values; stroke-only colours are never used for text), visible 2px focus ring in `--accent` with offset, full keyboard reach (skip link, focus-trapped modals and drawer, Esc to close), real `<button>`/`<a>`/`<nav>` elements, SVG charts with text alternatives, status never by colour alone.
