# Redesign per the unslop principles (2026-12-19)

Source of the principles: [heydamir/unslop](https://github.com/heydamir/unslop) (Damir Sokolovsky, CC-BY-4.0). This is a retelling of the ideas in our own words and their application to AUTOforYOU; the text, the tokens verbatim, the code and the images from the repository were not copied, and the skill was not installed.

## The idea in one line

AI slop spreads colour and effects over the whole chrome. Craft keeps the chrome quiet and gives the "richness" to one or two moments of content on the screen.

## The unslop process (how we applied it)

1. Look at the screen (code + screenshot) — "before" screenshots in `docs/design/screens/before/` (the dev stack has no listings, so there is no "before" listing card).
2. Audit against the checklist of slop signs (below).
3. Decide the scope: we have *light slop* — the palette and tokens already exist (`DESIGN_SYSTEM.md`), so polish + a few "moments"; we keep the brand (graphite + lime).
4. Direction in 5 lines (below) — approved by the orchestrating session on the owner's instruction.
5. Passes in order: spacing → color → icons → copy → type → layout → details → visuals → motion. First the tokens (one place), then the pages.
6. Check: build, tsc, eslint, e2e, "after" screenshots in `docs/design/screens/after/`.

What we do not take from unslop: glyph/halftone/dither effects and canvas animations (load on phones, noise next to prices), generated hero images (on a site about real cars they undermine trust), story videos and snapshot/story scripts.

## Audit (2026-12-19, before the edits)

| Sign | Where | Before |
|---|---|---|
| Heavy weights | throughout `app/`, `components/` | `font-bold` ×108, `font-semibold` ×186, `font-extrabold/black` ×11 |
| Negative tracking on small headings | `H2` on the home page and others | `tracking-tight` ×12 at 20–24px |
| UPPERCASE + tracking | labels | 6 places |
| Emoji as icons | banners, statuses | ~11 places (`⚠` and others) |
| `transition-all` | `Button`, 3 more | 4 places |
| Figures without `tabular-nums` | prices, calculator amounts, mileage | 0 places with `tabular-nums` |
| Decoration without meaning | hero: a watermark-ship 256px, a dark plate in the centre | home page |
| Everything centred and stacked | hero | home page |
| Identical cards in a row with tile icons | «Два напрямки», «Як це працює» | home page |
| Pill shapes everywhere | badges, model chips | `rounded-full` ×26 |
| Icons with stroke 2 | `ICON_STROKE = 2` | the whole site |

No gradients, gradient text, glow, blur spots, `hover:scale`, parallax or "Trusted by N+" were found.

## Direction

- **Product:** a marketplace for importing cars from the USA and Europe into Ukraine: a full-cost calculator "turnkey", a broker lead, a catalogue of listings across Ukraine.
- **Character:** precise, calm, businesslike. People trust figures more than words.
- **World:** a road, a port and a container, customs documents. Graphite neutrals (asphalt, metal), white paper for the estimate; lime is the signal colour, like marking or a sticker on a container.
- **Moments:** (1) the calculator's estimate — rows, a total; on mobile the total sticks to the bottom; (2) the photo gallery in the listing card; on the home page — previews of estimates of real models to the right of the heading.
- **Signature:** a route line «аукціон → порт США → порт ЄС → Україна» (auction → US port → EU port → Ukraine) in the steps of «Як працює пригон».

## Tokens (what changes)

| Token | Before | After | Why |
|---|---|---|---|
| Font | Manrope | IBM Plex Sans (variable, `latin` + `cyrillic` + `cyrillic-ext`) | "document-like", technical; a full Cyrillic set with `ґ, є, і, ї`; has `tnum` |
| Weights | 400–800 | 400 and 500 | hierarchy by size, not by weight |
| Figures | proportional | `tabular-nums` on prices, amounts, mileage, rate | money columns read evenly |
| Icons | lucide, stroke 2, 20–24px | lucide, stroke 1.5, 16–18px | quieter, one column |
| Easing | Tailwind default | `cubic-bezier(0.22, 1, 0.36, 1)`, 160 ms by default (range 120–500) | one curve for the whole site |
| Transitions | `transition-all` | only color/background/border/opacity/transform | no layout animation |
| Badges | `rounded-full` | radius 4–6px | "sticker", not a pill |
| Grid | — | 4px step (Tailwind scale) | no arbitrary `px` |
| Accent | lime (fill) + olive (text) | unchanged: one shade, lime only as fill, olive for text and focus | contrast lime/graphite 14.4:1, olive on background ≥ 4.5:1 (`DESIGN_SYSTEM.md`) |

## Pages

- **Home page:** a split hero on a light background: on the left the heading, the subheading, one primary button («Порахувати вартість») and one secondary («Каталог»); on the right — the estimate of real models from the published landing pages (the turnkey sum in $ and UAH, `tabular-nums`). If there are no landing pages — on the right a list of calculation items without figures. The block «Як це працює» — a route line instead of identical cards.
- **Calculator:** the result is an estimate (rows of one height, amounts on the right, `tabular-nums`), the note «орієнтовно» (approximate) and the rate in quiet text; on mobile the total is fixed at the bottom of the screen.
- **Catalogue:** a dense grid, 4:3 photos, price large at weight 500, meta in quiet muted text.
- **Listing card:** the gallery is the only bright element; characteristics as a key–value table.
- **«Як працює пригон»:** a vertical route line with stop points.

## Attribution

The principles and the checklist are taken from heydamir/unslop (CC-BY-4.0, Damir Sokolovsky). The code and assets were not copied from there.

## Tools against AI visuals (overview of September–December 2026)

Read via `gh api` (not installed or run; installing the skill into the project — only by the owner's decision). Stars and the date of the last push — as of 2026-12-19.

| Repository | ★ | What it gives | What we took |
|---|---|---|---|
| [pbakaus/impeccable](https://github.com/pbakaus/impeccable) (Apache-2.0) | 128k | commands `audit`, `critique`, `distill`, `polish`, `layout`, an anti-pattern detector | the `distill` rule: one main action per screen, remove repetition. The home page had 4 buttons to the calculator (header, hero, the card «Імпорт», the block «Що входить») — 2 are left: the header and the hero |
| [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (MIT) | 165k | a base of styles, palettes and font pairs by industry | not taken: we already have a palette and tokens |
| [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) (MIT) | 131k | art direction and checking in the browser instead of generating "by eye" | a before/after screenshot check |
| [emilkowalski/skills](https://github.com/emilkowalski/skills) (MIT) | 67k | interface details and motion | one curve, short transitions, press feedback on the button |
| [LeoStehlik/no-slop-ui](https://github.com/LeoStehlik/no-slop-ui) (MIT) | 0.2k | review of "hidden actions" and tables; bans: eyebrow labels, pill buttons, transform on hover, separators « · » | removed the list line with « · » in the hero, the hover shift of cards, pill badges |

The structure of the site (for the buyer and for partners), what was changed on the home page:

- the buyer: «Порахувати вартість» (the main action), «Каталог Україна» (second), «Продати авто» — if submission is open;
- partners: a new block «Для партнерів» — an application for verified-dealer status (with the B2B board, if the module is on) and a contact for brokers/carriers/services from `support_email`. The block shows only what is really enabled in the site settings.

## Navigation: round buttons with a sliding label (owner's request 2026-12-19)

"You hover over a circle — it reacts and a line slides out of it."

Options considered:

| Option | Why not / yes |
|---|---|
| shadcn/ui `Sidebar collapsible="icon"` | changes the page frame (a side column), labels on hover do not slide out but show as a tooltip; too heavy for the header |
| Radix `Tooltip` / `NavigationMenu` | the label is a separate popup layer, not "out of the circle"; extra JS |
| Dock with enlarging icons | this is `hover:scale` — forbidden by the direction |
| **CSS-only: `grid-template-columns: 0fr → 1fr`** | **chosen**: the label is real text inside the link, it expands as a grid column, without JS or measuring the width |

Implementation — `frontend/components/layout/IconNav.tsx`:

- a circle 44px (lucide icon 18px, stroke 1.5), a hairline border; on hover/focus the border is brighter and the background +10%;
- the label expands on `:hover`, on `:focus-visible` and for the current section (`aria-current="page"`); the curve `cubic-bezier(0.22,1,0.36,1)`, 300 ms, only `grid-template-columns` is animated;
- the accessible name is the label text itself (it is in the DOM and in the collapsed state); on `nav` — `aria-label="Розділи сайту"`;
- `prefers-reduced-motion: reduce` — the label appears without animation (`motion-reduce:transition-none`);
- touch (`hover: none`) — labels are always open; on mobile (< md) the burger menu with labels remains;
- test: `frontend/e2e/header-nav.spec.ts` (hover, keyboard focus, the current section).

Sources: Tailwind CSS v4 docs — `group-*`, `motion-reduce`, hover variants in `@media (hover: hover)` (context7, tailwindcss.com); the animation technique `grid-template-columns`/`grid-template-rows` from `0fr` to `1fr` (interpolation of `fr` is supported in all current browsers since 2023); modern-web-guidance `motion` and `form-factor-adaptation` (44px targets on touch, reduced motion without a global `0.01ms`).

## Pass "one action — one button" (2026-12-19)

An owner's request: the site must not have identical action buttons, and it must always be clear what you click. First we listed all CTAs by page (header, hero, cards, footer, mobile bars), then removed duplicates and made clickable things look clickable.

### Sources (rules read via `gh api`, nothing was installed)

| Repository | What we took |
|---|---|
| [pbakaus/impeccable](https://github.com/pbakaus/impeccable) (Apache-2.0) | the `critique`/`audit` method: go through the page with the eyes of a buyer, a dealer and a keyboard user, and check the main action; one main action per screen |
| [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) (MIT) | `ux-guidelines.csv` as a checklist: hover, focus and pressed for every clickable element; nothing that is visible only on hover; targets ≥ 44 px |
| [LeoStehlik/no-slop-ui](https://github.com/LeoStehlik/no-slop-ui) (MIT) | remove repetitions before rewriting; no transform on hover for cards; use our own design system (shadcn + tokens) |
| [emilkowalski/skills](https://github.com/emilkowalski/skills) (MIT) | the expanding label must not shift neighbours; do not cut long Ukrainian labels |
| [Leonxlnx/taste-skill](https://github.com/Leonxlnx/taste-skill) (MIT) | nothing: this is art direction for new landing pages, it does not relate to CTAs and navigation |

### What changed

- **Calculator — one button per screen.** In the header there were a link «Калькулятор» and a button «Порахувати», and both led to `/calculator`. The link from the menu (desktop and burger) was removed, and the button «Порахувати» was kept (decision 10.18). On the home page it is hidden by the hero «Порахувати вартість», on `/calculator` — by the page itself.
- **Home hero — one action.** The button «Каталог Україна» was removed: the catalogue is in the header and in the block «Два напрямки» right below the hero.
- **Link cards are visible without hover.** In «Два напрямки» and «Для партнерів» there is always an arrow →, and the background changes on hover.
- **Listing card — one link.** There were two links to one page (the photo and the title). Now there is one link: the title is stretched over the whole card, so a click on the photo, the price or the city leads to the same place. The channel badge lies on top and remains a separate link. Focus outlines the whole card.
- **Hand cursor on all buttons.** Tailwind v4 resets it to the arrow, and the rule in `globals.css` restores it.
- **«Кабінет» instead of the login in the header.** The link to `/me` used to look like plain text (part of the email). Now it has an icon and the word «Кабінет».
- **One lime action on `/ua`.** «Подати оголошення» became a secondary button (outline): lime stays with the main action of the header.
- **Partners — one contact.** The card «Дилерам і перекупникам» with a link to `/dealers/apply` was removed from the home page: the dealer module is frozen (2.8), and the backend guard `core/tests_module_flags.py` forbids such links. The block «Для партнерів» is now one card «Співпраця» (dealers, brokers, carriers) with an email. A separate entry for partners in the header or footer will return when the module is unfrozen.

Tests: `header-nav`, `home`, `mobile`, `test-1` were rewritten for "one action per screen", and a check "card — one link" was added to `catalog-ux`. Each test was checked by mutation: the duplicate was restored — the test turned red.

Screenshots: `docs/design/screens/cta-before/` and `cta-after/` (home, catalog, how; desktop and mobile).

### Open question for the owner

The round icons in the desktop header show the label only on hover or focus. This was requested, but it contradicts the rule "it is always clear what you click". There are only 2–3 items, so the labels can be shown permanently from the `lg` width, and the sliding animation can be kept for `md`.
