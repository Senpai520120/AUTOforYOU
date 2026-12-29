# Resources for the redesign: Mobbin, Fonts.com, Icônes

Research date: 2026-11-21. Sources were read via WebFetch; where a page did not open, this is marked.
The project code was not changed.

## 1. Mobbin (https://mobbin.com)

**What it is.** A library of real screens, flows and UI patterns from mobile and web apps and sites.
According to the home page: more than 600,000 screens, the service has worked since 2018, new material is added weekly.
Source: https://mobbin.com

**Free or paid.** There is a free account with limited access. Full access is paid.
Tariffs according to the page: Free, Pro (the full library, search, flows, animations, MCP for one user),
Team (joint work, REST API), Enterprise (security, administration, support).
Prices are not visible on the page: https://mobbin.com/pricing returned HTTP 403, so the prices were not checked.

**Licence.** The home page has no explicit licence terms. It only says that examples can be saved to collections
and copied into Figma on suitable tariffs, and reports are recommended to cite the sources.
Before commercial use of the patterns, the Terms on the site must be read: I did not do this.

**How it is useful for AUTOforYOU.** These are hints about structure, not a ready design. What to look at:
- **Catalogue / listing of cars:** a grid of cards, a photo-first view, switching between grid and list view.
- **Filters:** a side panel or a sheet on mobile, chips of active filters, ranges of price and year.
- **Listing card:** a gallery, key characteristics in one block, price with currency, the CTA «Написати продавцю» (Write to the seller).
- **Onboarding and forms:** a step-by-step listing submission, a progress bar, empty states.
- **Calculator / lead submission:** a clear breakdown of cost (as in an e-commerce checkout).
- **Subscriptions and paywalls:** if paid tariffs for dealers appear.
- **Navigation and header:** search at the top, quick filters, section icons.

**Risks and limitations.** Paid access to the full library; the free level is limited.
The licence for copied patterns is unclear, so take the ideas and the structure, not the images and texts.

## 2. Fonts.com (https://www.fonts.com)

**What it is now.** The site no longer sells fonts directly. Since 28 March 2024 the fonts have been moved to
MyFonts.com and to the Monotype Fonts subscription. The fonts.com page redirects there in meaning.
Source: https://www.fonts.com (the content was read via WebFetch).

**Free or paid.** Paid. Free fonts are not described on the site; free access for agencies with the right to prototyping is mentioned, the conditions are not disclosed.

**Licensing of web fonts.** The page only says about "flexible licensing options" for websites,
apps and advertising. Prices, limits on page views and domains are not given there. Clarify on MyFonts / Monotype.

**Cyrillic.** The page has no information. For our project this is critical, so check before buying
for a specific font on MyFonts (the "Cyrillic" filter / the list of supported languages).

**Comparison with the free alternative (Google Fonts + `next/font`).**
- Google Fonts are free under the SIL Open Font License, including commercial use and self-hosting.
- Many fonts have a `cyrillic` subset. In Next.js this is `next/font/google` with `subsets: ['latin', 'cyrillic']`:
  the font is downloaded at build time and served from its own domain, without a request to Google in the user's browser.
- For a web project Google Fonts covers almost all needs; the paid Monotype gives only brand recognition
  and rare typefaces.

Candidates with Cyrillic to check on fonts.google.com (from my knowledge, not verified in this research):
Inter, Manrope, Onest, Golos Text, PT Sans, Unbounded (for headings).

**How it is useful.** Only if a paid typeface with confirmed Cyrillic is needed. For the redesign Google Fonts is enough.

## 3. Icônes (https://icones.js.org)

**What it is.** An icon search engine based on Iconify (author Anthony Fu, sources: https://github.com/antfu/icones, licence MIT).
It allows searching for icons across all Iconify sets, viewing them, copying the code and downloading SVG.

**What could be checked.** The home page icones.js.org in WebFetch returned only the heading (the content did not load).
Therefore the information is taken from the GitHub repository and the page of the Lucide collection (https://icones.js.org/collection/lucide),
which also returned only the heading. The number of sets and icons on the site is not confirmed.

**Free.** Yes, the tool itself is free and open (MIT).

**Icon sets and their licences (checked against the sources where indicated):**
- **Lucide:** ISC licence, free for commercial use; more than 1600 (README) / 2000+ (site) icons.
  A fork of Feather Icons. Source: https://github.com/lucide-icons/lucide
- **Tabler, Phosphor, Material Symbols:** from my knowledge, MIT (Tabler, Phosphor) and Apache 2.0 (Material Symbols).
  Not verified here; before use check the licence of the specific set on iconify.design.

**How to connect (checked against https://github.com/unplugin/unplugin-icons):**
- Installation: `npm i -D unplugin-icons @iconify-json/lucide`. The package is MIT.
- Import: `~icons/lucide/home`. The plugin is for Vite/webpack; for Next.js with Turbopack (default in Next 16) the setup is different,
  check separately.
- Options for our stack:
  1. **`lucide-react` (simplest):** `npm i lucide-react`, `import { Car } from 'lucide-react'`. Tree-shaking, no plugins.
  2. **`@iconify/react`:** access to all sets by name `<Icon icon="lucide:car" />`, but the icons are loaded as data.
  3. **Copying SVG from icones:** suitable for one or two icons, but does not scale.

## 4. How to embed it into the stack (Next.js 16, React, Tailwind 4, TypeScript)

- **Fonts:** `next/font/google` in `app/layout.tsx` with `subsets: ['latin', 'cyrillic']`, the variable `--font-sans`,
  connection in Tailwind 4 via `@theme` (`--font-sans: var(--font-...)`). One font for text, if needed a second one for headings.
- **Icons:** `lucide-react` for the whole UI; one size and line thickness (`strokeWidth`) for the whole site.
- **Patterns:** Mobbin is used as a reference. We transfer the structure (card, filters, form), and write the styles and
  texts ourselves. Screens do not need to be copied into code or mock-ups.
- **Check:** after connecting the font, check the Cyrillic on the page (`npm run build`, then visually in the browser).

## 5. Risks and limitations

- Mobbin: paid full access, prices not checked (403), the terms of use of the patterns must be read by yourself.
- Fonts.com: the site moved to MyFonts/Monotype, the prices and the licence of web fonts are not disclosed, Cyrillic is not confirmed.
- Icônes: the home page did not load in WebFetch, the list of sets was taken from other sources.
- Licences: Lucide (ISC), unplugin-icons (MIT); the licences of other sets are to be checked separately.
- Google Fonts and Lucide are free, but for a commercial project it is still necessary to keep the link and the licence text in `docs/`.

## Recommendation

1. Fonts: Google Fonts via `next/font/google` with `cyrillic`. Do not buy Monotype without a clear need.
2. Icons: `lucide-react` (ISC, simple integration, one style).
3. Page structure: look at Mobbin (catalogue, filters, card, forms) on the free level; take the paid subscription
   only if regular search for patterns is needed.
4. Before implementation, check the Cyrillic support of the chosen font on fonts.google.com and the licences of the sets.
5. Links to the sources: see the sections above; everything that could not be checked is marked.
