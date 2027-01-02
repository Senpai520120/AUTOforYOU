# AUTOforYOU design system (task 11.13)

Sources: `docs/SPEC_IMPORT_CATALOG_2026-11.md` (module H), `docs/design/research/01_*.md`, `02_*.md`. modern-web-guidance guides: `.mwg/` (color, dark-mode, typography, visually-stable-font-fallbacks, icons).

## Tokens

File `frontend/app/globals.css`: shadcn format, colours in OKLCH, `:root` (light theme) and `.dark`, mapping to Tailwind via `@theme inline`. Tokens are set manually (without the tweakcn GUI); the contrast is checked by calculation (see below).

| Token | Value (light) | Role |
|---|---|---|
| `--background` / `--foreground` | #F4F5F7 / #111418 | page background, main text |
| `--card`, `--popover` | #FFFFFF (text #111418) | surfaces |
| `--primary` / `--primary-foreground` | #111418 (graphite) / #FFFFFF | main buttons |
| `--secondary`, `--muted` | #F3F4F6 | secondary surfaces |
| `--muted-foreground` | #4B5563 | secondary text |
| `--accent` / `--accent-foreground` | #C6F432 (lime) / #111418 | main CTAs, TOP badges; FILL ONLY |
| `--link` | #3F6212 (dark olive) | links in text (`text-link`), brand icons |
| `--destructive` | `oklch(0.505 0.19 27.5)` (#b91c1c) | errors, deletion |
| `--success`, `--warning` (+`-foreground`) | green-700 / amber-400 | statuses (always together with an icon or text, WCAG 1.4.1) |
| `--border` | #E5E7EB | decorative borders (cards, dividers): no 3:1 threshold |
| `--input` | #6B7280 | border of form fields (3:1 threshold) |
| `--ring` | #3F6212 | focus |
| `--header`, `--header-foreground` | #111418 / #FFFFFF | header (dark in both themes) |
| `--footer`, `--footer-foreground`, `--footer-muted` | #111418 / #D1D5DB / #A8B0BA | footer |
| `--radius` | `0.625rem` | base radius; `sm/md/lg/xl` are calculated from it |

Dark theme: the `.dark` tokens (background #111418, cards #1B1F25, text #F4F5F7, primary — lime with graphite text, no blue) are defined, but NOT enabled (there is neither the `dark` class on `<html>` nor `prefers-color-scheme`). On `:root` `color-scheme: light` is set explicitly. Decision 11.14 (2026-11-21): the dark theme is NOT enabled (see the section "Dark theme: decision 11.14").

The old variables (`--bg`, `--surface`, `--text`, `--muted`, `--danger`, `--primary-dark`) were removed; there were no uses in the code (`var(--…)`, CSS modules, arbitrary values); the pages on hard-coded `slate-*`/`blue-*` classes are converted by 11.14.

## Contrast

Calculation: OKLCH -> linear sRGB -> relative luminance per WCAG 2.x; the script reads the tokens directly from `globals.css`. Thresholds: text 4.5:1 (1.4.3), field borders and focus 3:1 (1.4.11). There are no failing pairs. The palette «Графіт і лайм» was recalculated on 2026-11-21; there are no failing pairs.

| Theme | Pair | Tokens | Contrast | Threshold | Result |
|---|---|---|---|---|---|
| light | Main text | `foreground` / `background` | 16.93 | 4.5 | OK |
| light | Text on a card | `card-foreground` / `card` | 18.46 | 4.5 | OK |
| light | Secondary text (muted) on background | `muted-foreground` / `background` | 6.93 | 4.5 | OK |
| light | Secondary text on muted | `muted-foreground` / `muted` | 6.87 | 4.5 | OK |
| light | Secondary text on card | `muted-foreground` / `card` | 7.56 | 4.5 | OK |
| light | Primary: button text | `primary-foreground` / `primary` | 18.46 | 4.5 | OK |
| light | Secondary: text | `secondary-foreground` / `secondary` | 16.78 | 4.5 | OK |
| light | Accent (lime): text | `accent-foreground` / `accent` | 14.39 | 4.5 | OK |
| light | Destructive: text | `destructive-foreground` / `destructive` | 6.48 | 4.5 | OK |
| light | Success: text | `success-foreground` / `success` | 5.02 | 4.5 | OK |
| light | Warning: text | `warning-foreground` / `warning` | 11.06 | 4.5 | OK |
| light | Error (destructive) as text on background | `destructive` / `background` | 5.94 | 4.5 | OK |
| light | Error (destructive) as text on card | `destructive` / `card` | 6.48 | 4.5 | OK |
| light | Success as text on background | `success` / `background` | 4.60 | 4.5 | OK |
| light | Link on background | `link` / `background` | 6.48 | 4.5 | OK |
| light | Link on card | `link` / `card` | 7.07 | 4.5 | OK |
| light | Header: text | `header-foreground` / `header` | 18.46 | 4.5 | OK |
| light | Header: lime (logo, hover, catalogue) | `accent` / `header` | 14.39 | 4.5 | OK |
| light | Header: focus (light outline) | `header-foreground` / `header` | 18.46 | 3 | OK |
| light | Footer: text | `footer-foreground` / `footer` | 12.54 | 4.5 | OK |
| light | Footer: muted text | `footer-muted` / `footer` | 8.43 | 4.5 | OK |
| light | Footer: focus (light outline) | `header-foreground` / `footer` | 18.46 | 3 | OK |
| light | Field border (input) on background | `input` / `background` | 4.43 | 3 | OK |
| light | Field border (input) on card | `input` / `card` | 4.83 | 3 | OK |
| light | Focus (ring) on background | `ring` / `background` | 6.48 | 3 | OK |
| light | Focus (ring) on card | `ring` / `card` | 7.07 | 3 | OK |
| light | Primary (button) on background — element border | `primary` / `background` | 16.93 | 3 | OK |
| light | Lime (accent) as fill on header — element border | `accent` / `header` | 14.39 | 3 | OK |
| light | Decorative border (border) on background | `border` / `background` | 1.13 | — | — |
| dark | Main text | `foreground` / `background` | 16.93 | 4.5 | OK |
| dark | Text on a card | `card-foreground` / `card` | 15.16 | 4.5 | OK |
| dark | Secondary text (muted) on background | `muted-foreground` / `background` | 8.43 | 4.5 | OK |
| dark | Secondary text on muted | `muted-foreground` / `muted` | 6.49 | 4.5 | OK |
| dark | Secondary text on card | `muted-foreground` / `card` | 7.55 | 4.5 | OK |
| dark | Primary: button text | `primary-foreground` / `primary` | 14.39 | 4.5 | OK |
| dark | Secondary: text | `secondary-foreground` / `secondary` | 13.03 | 4.5 | OK |
| dark | Accent (lime): text | `accent-foreground` / `accent` | 14.39 | 4.5 | OK |
| dark | Destructive: text | `destructive-foreground` / `destructive` | 6.68 | 4.5 | OK |
| dark | Success: text | `success-foreground` / `success` | 8.55 | 4.5 | OK |
| dark | Warning: text | `warning-foreground` / `warning` | 11.06 | 4.5 | OK |
| dark | Error (destructive) as text on background | `destructive` / `background` | 6.68 | 4.5 | OK |
| dark | Error (destructive) as text on card | `destructive` / `card` | 5.99 | 4.5 | OK |
| dark | Success as text on background | `success` / `background` | 10.58 | 4.5 | OK |
| dark | Link on background | `link` / `background` | 14.39 | 4.5 | OK |
| dark | Link on card | `link` / `card` | 12.89 | 4.5 | OK |
| dark | Header: text | `header-foreground` / `header` | 18.46 | 4.5 | OK |
| dark | Header: lime (logo, hover, catalogue) | `accent` / `header` | 14.39 | 4.5 | OK |
| dark | Header: focus (light outline) | `header-foreground` / `header` | 18.46 | 3 | OK |
| dark | Footer: text | `footer-foreground` / `footer` | 12.54 | 4.5 | OK |
| dark | Footer: muted text | `footer-muted` / `footer` | 8.43 | 4.5 | OK |
| dark | Footer: focus (light outline) | `header-foreground` / `footer` | 18.46 | 3 | OK |
| dark | Field border (input) on background | `input` / `background` | 4.94 | 3 | OK |
| dark | Field border (input) on card | `input` / `card` | 4.42 | 3 | OK |
| dark | Focus (ring) on background | `ring` / `background` | 14.39 | 3 | OK |
| dark | Focus (ring) on card | `ring` / `card` | 12.89 | 3 | OK |
| dark | Primary (button) on background — element border | `primary` / `background` | 14.39 | 3 | OK |
| dark | Lime (accent) as fill on header — element border | `accent` / `header` | 14.39 | 3 | OK |
| dark | Decorative border (border) on background | `border` / `background` | 1.39 | — | — |

The "Decorative border" row has no threshold: `--border` (1.18:1) is used only for cards and dividers, not for fields. The border of form fields is `--input`.

## Font

Manrope (Google Fonts, OFL) via `next/font/google` in `frontend/app/layout.tsx`: `subsets: ['latin','cyrillic']`, `display: 'swap'`, the variable `--font-manrope`; in `@theme inline` it becomes `--font-sans` (first in the stack, then the system ones). `adjustFontFallback` is not disabled (it is enabled by default): Next generates a fallback with `size-adjust`, so the font swap happens without a layout shift (CLS). `font-size-adjust: from-font` was not added: it would duplicate `size-adjust`. Font sizes are in rem, `line-height` without units.

## Icons

`lucide-react` (ISC), `iconLibrary: lucide` in `components.json`. One line thickness: `ICON_STROKE = 2` from `frontend/lib/utils.ts`, passed as `strokeWidth={ICON_STROKE}`. Size — `size-5` (in a row) or `size-6` (menu button), `aria-hidden="true"` on decorative ones. An icon button must have an `aria-label`. Icon contrast >= 3:1 (the tokens above).

## Rules for using components

- New and rewritten form elements, buttons, cards, tabs, sheet, skeleton, badge, separator — from `@/components/shadcn/*` (button, card, input, label, textarea, select, badge, separator, sheet, skeleton, tabs). To add: `npx shadcn@latest add <name> --yes` from `frontend/`; the alias `ui` points to `@/components/shadcn`, NOT to `components/ui`.
- Our own components in `frontend/components/ui/` (PascalCase: `Badge`, `Skeleton`, `Modal`, `ConfirmDialog`, `FlashMessage`, `CookieBanner`…) remain until 11.14 replaces them in place. shadcn files (lowercase) and our own (PascalCase) do not coexist in one folder on Windows, so the folders are different.
- Links in text — `text-link` (olive), not `text-primary` (graphite is indistinguishable from text); buttons — `Button`.
- Colours only via tokens (`bg-primary`, `text-muted-foreground`, `border-input`), not `slate-*`/`blue-*`/hex.
- Deliberate edits to generated shadcn files: heights `min-h-*` instead of `h-*` (text is not cut off with increased spacing, WCAG 1.4.12; buttons and fields are 44 px by default), a solid focus `ring-2 ring-ring` instead of the semi-transparent `ring-ring/50` (otherwise < 3:1). On a repeated `add` with overwrite these edits must be restored.
- Focus: a global rule in `globals.css` (`outline: 2px solid var(--ring)`, behaviour 10.28); for shadcn components — their own `ring`. On dark blocks (header, footer) the attribute `data-on-dark` switches the outline to a light one. `@media (forced-colors: active)`: the outline is `Highlight`.
- Dark theme: postponed (decision 11.14); when editing, check both sets of tokens.

## Side panel and menu sheet (9.99)

- `components/layout/SideNav.tsx` is the look only; what it lists and where it is shown come from the caller (`CabinetSidebar`, `SIDEBAR_PATHS`).
- Graphite at 90 % with `backdrop-blur` (solid without `backdrop-filter`), a thin light border, `rounded-3xl`; rows are 44 px pills, the current one lighter with a border.
- Counters on the dark menus are lime (`CountBadge tone="accent"`), in the header red. Folded: a dot, the number stays for screen readers.
- Folding animates the width for 200 ms, labels fade; `motion-reduce:transition-none`.
- On the pages without the panel the avatar of the header opens the same list (`CabinetNav`) at the right edge, over the page (`AccountPanel`): it grows out of a circle under the avatar for 240 ms (`clip-path` and `transform`), fades out for 120 ms, no movement with reduced motion.
- A tooltip (`components/shadcn/tooltip.tsx`) that repeats the name is hung on a wrapper, not on the control: Radix would describe the control by it and it would be read twice.

## Storybook (11.15)

- Launch (from `frontend/`): `npm run storybook` (http://localhost:6006); build — `npm run build-storybook` (output `storybook-static/`, not committed to git; in CI it is built by the step "Build Storybook").
- Framework `@storybook/nextjs-vite`, addons a11y and docs. Config — `frontend/.storybook/`. Tokens are taken from `app/globals.css`.
- Stories sit next to the components (`*.stories.tsx`); data — `frontend/stories/fixtures/` (fake, without personal data). API requests are replaced in `preview.ts`, there is no network.
- The Manrope font is not loaded in Storybook (next/font); the system fallback from `--font-sans` is used.
- The Vite cache — `frontend/node_modules/.cache/storybook-vite` (disk D).
- A new component in `components/shadcn` — add a `<name>.stories.tsx` next to it.
- Visual snapshots of pages: `e2e/visual.spec.ts`, the instruction for shooting the base is in the file header and in PROGRESS.

## Licences

- shadcn/ui — MIT: https://github.com/shadcn-ui/ui/blob/main/LICENSE.md
- lucide — ISC: https://lucide.dev/license
- Manrope — SIL OFL 1.1: https://github.com/sharanda/manrope/blob/master/OFL.txt (https://fonts.google.com/specimen/Manrope/license)
- Radix UI (a dependency of shadcn) — MIT; tw-animate-css — MIT; class-variance-authority — Apache-2.0; clsx — MIT; tailwind-merge — MIT.

## Dark theme: decision 11.14

We do not enable it. The home page, `/prigon`, the calculator, the catalogue `/ua`, the listing card `/local/[id]`, the lead form and the common `components/ui/*` are already moved to tokens. The rest of the site is still on hard-coded `slate/blue/gray` (in some files also `red/green/amber`): with the `dark` class it would become a mix of light and dark blocks, and the contrast of `.dark` for these pages has not been checked. The `.dark` tokens and their contrast are calculated (the table above); enable it after the rest is moved and an axe run in the dark theme is done.

**Update 2026-11-21 (11.16):** the remainder is moved to tokens; there are no hard-coded colours in `app/` and `components/` (except Storybook stories). The obstacle "a mix of light and dark blocks" is removed; before enabling — an axe run of all pages with the `dark` class and a check of the bubble of your own message in `/me/messages` (in `.dark` primary is lime). Rating stars — `text-foreground` ★/☆ (a form, not only colour). The historical list of the remainder at the moment of 11.14 (53 files): `app/{about,b2b,cookies,dealers/apply,error,how-it-works,not-found,login,register,password-reset,password-reset/confirm,privacy,refund,rules,terms,verify-email}`, `app/listings/{ListingsGrid,WholesaleHint,loading,page}`, `app/local/new`, `app/local/[id]/edit`, `app/me/*` (MeDashboard, calculations, data, deals, favorites, leads, loading, local-listings, messages, notifications, profile, saved-searches, security, shipments, telegram, trusted-shops), `app/sellers/[id]`, `components/{PhoneVerifyTelegram,c2c/ComingSoon,content/FaqBlock,legal/LegalPage}`, `components/leads/{AccessDenied,BrokerLeadCard,BrokerLeadList,LeadStatusBadge}`, `components/listings/{ListingCard,ListingDetail,ListingFilters}`, `components/local/{LocalListingForm,PhotoUploadBlock,PromoteModal}`.

## Graphite and lime palette (2026-11-21, owner's decision)

It replaced the blue-amber palette. Graphite (#111418) — header, footer, main buttons (`primary`); lime (#C6F432) — FILL ONLY: main CTAs and TOP badges with graphite text (14.39). Lime must NOT be used as text or icon colour on a light background (1.18:1); on the graphite header lime text is allowed (14.39). Links in text and brand icons — olive `--link` (#3F6212; 6.48 on background, 7.07 on white); focus — `--ring` of the same colour, on dark blocks (`data-on-dark`) — a white outline (10.36+ on graphite). The header and the hero of the home page — flat graphite (the gradient `header → primary` was removed). Pages on hard-coded `blue-*` (the remainder of 11.14) were moved to tokens in the same task 11.16.
