# Research: Refero, shadcn/ui, tweakcn — what to take for the AUTOforYOU redesign

Research date: 2026-11-21. Method: scraping of the main pages via Firecrawl and WebFetch.
What was checked directly is marked as "(verified)". The rest is from general knowledge of the service and is marked as "(from memory, to check)".

Sources:
- Refero Styles: https://styles.refero.design/
- shadcn/ui: https://ui.shadcn.com/ (installation: https://ui.shadcn.com/docs/installation)
- tweakcn: https://tweakcn.com/ (pricing: https://tweakcn.com/pricing — the page returned only the heading)

Note: the request contained the address `ui.shdcn.com`, which is a typo; the correct address is `ui.shadcn.com` (shadcn/ui).

---

## 1. Refero Styles (styles.refero.design)

**What it is and how it works**
- A gallery of "styles" of real sites: 2000+ design systems of known products (Linear, Stripe, Notion, Vercel and others), each with colours, typography, spacing, components and a `DESIGN.md` file (verified).
- `DESIGN.md` — a text description of the style that can be passed to an AI tool (Cursor, Claude Code, Codex, v0, Lovable) (verified).
- There is an MCP connection "Connect to your AI" so that an AI "sees" the references (verified).
- The service status is Beta, new styles are added weekly (verified).
- Prices and licence terms were not found on the page (verified: there are none on the home page). Being free is not confirmed; check on the site.

**How it is useful for AUTOforYOU**
- References for the header, the home page, listing cards, catalogue filters, the car page, the calculator, the lead form. For example, look at the pages of marketplaces and fintech services (Wise, Ramp, Mercury) for the structure of payment and prices.
- Palette and typography: quickly understand what "character" the brand needs (trust and calm for the import, not "shouting" colours).
- Mobile version: the gallery has styles, but mobile layouts must be looked at separately.

**How to embed it**
- Do not install anything: it is a source of ideas. Take the `DESIGN.md` of the chosen style as a brief and transfer it into our tokens (`:root` in `globals.css`, Tailwind 4 via `@theme`).
- Work this way: choose 2–3 references, compare the screenshots with our screens, then describe the direction in `docs/design/` and pass it to the implementer task.

**Risks and limitations**
- Licence: `DESIGN.md` describes someone else's brand. Copying the brands' logos, photos and fonts is not allowed. Only general principles can be transferred (grid, spacing, structure).
- The terms of use of the results are not published openly; without checking, do not use them directly in a commercial product.
- Beta: the composition and access may change.
- The texts in the gallery are marketing; from the screenshots it is hard to judge the code quality (there is no code, it is a description).

---

## 2. shadcn/ui (ui.shadcn.com)

**What it is and how it works**
- A set of ready-made React components (button, dialog, table, card, form, filters) on Radix UI and Tailwind CSS (verified: the site says "composable, accessible components").
- The key idea: the CLI copies the source code of the components into your project (`components/ui/`), instead of connecting a library from npm. You own the code (verified from the site's concept, "code you can customize").
- Next.js support: there is a `next` template (verified). The init command: `pnpm dlx shadcn@latest init -t next` (verified, with tabs npm/yarn/bun).
- The command to add components: `npx shadcn@latest add button card dialog` (from memory, check in the docs).
- Licence: MIT (from memory, check in the GitHub repository). Free.

**How it is useful for AUTOforYOU**
- A ready base for: the header and menu (NavigationMenu, Sheet for the mobile menu), listing cards (Card, Badge), catalogue filters (Select, Slider, Checkbox, Tabs), the calculator (Input, Slider, Tooltip, Table for the cost breakdown), the lead form (Form, Input, Textarea, Dialog), confirmation modals (AlertDialog).
- Mobile version: Sheet (a sliding panel) for filters and the menu — a typical pattern for marketplaces.
- A single style of all screens instead of home-made buttons and fields.

**How to embed it (at the level of the idea)**
1. In `frontend/` (Next 16, Tailwind 4) run `npx shadcn@latest init` in the existing project. For an existing project the docs have a section "Existing Project" with manual steps — use it, because the `next` template creates a new project.
2. Install the components one by one: `npx shadcn@latest add button card`, etc. The files will go into `frontend/components/ui/`.
3. Before installing, check that the CLI does not overwrite our `globals.css` and the existing components (make a git commit before the run).
4. Compatibility: shadcn has long supported Tailwind 4 and CSS variables via `@theme inline`. For Next 16 — check the current documentation via context7 (not done yet).
5. Tests: the component copies in the project are our code; it is covered by the ordinary linter and Playwright (`@smoke` / `@mobile`).

**Risks and limitations**
- All components are "the same" — without rework the site will look like any shadcn project. The gain is in speed, not in uniqueness.
- The code of the components becomes ours: updates do not come automatically, they must be updated manually via the CLI.
- Radix UI and the dependencies add to the bundle weight; watch the size of the pages.
- The MIT licence: when copying, keep the notice (from memory, check).

---

## 3. tweakcn (tweakcn.com)

**What it is and how it works**
- A visual theme editor for shadcn/ui: you change colours, radii, fonts, shadows in a live preview, then export the code (verified).
- There are ready presets (modern minimal, elegant luxury, neo brutalism, vintage paper, claude and others) — verified on the home page.
- Export: Tailwind CSS config/CSS variables, Tailwind v4 and v3 are supported, OKLCH and HSL formats (verified).
- A contrast checker for WCAG — verified.
- AI generation of a theme from a picture or text is marked as "Pro" (verified). Pricing: the `/pricing` page returned an empty heading, the prices are not checked.
- Open source code, on GitHub: `jnsahaj/tweakcn` (verified, a link from the home page). The home page says "No login required. Free to use. Open source." (verified).

**How it is useful for AUTOforYOU**
- Quickly select a palette and radii for the brand (a calm, trustworthy style for the import), instead of selecting colours by hand.
- A contrast check: important for sellers and buyers, especially for the text of prices and the buttons «Замовити» (Order).
- Preset references: see how the same component looks in different styles.

**How to embed it**
1. Choose a preset on tweakcn, adjust the colours to our brand colour (Tailwind 4, OKLCH).
2. Copy the CSS variables (the blocks `:root` and `.dark`) into `frontend/app/globals.css`. Do not delete the old variables at once: first compare them with the current ones, then replace.
3. Check that the variables are used in `@theme inline` (the shadcn standard for Tailwind 4).
4. Visually check the home page, the catalogue, the car card and the mobile view (Playwright screenshots or a manual check in the browser).

**Risks and limitations**
- Theme presets are someone else's palettes; some may coincide with brands (for example, "twitter", "supabase", "claude" in the names). For our brand, take them as a base and change the colours.
- The Pro prices are not checked: if AI generation is needed, clarify the price on the `/pricing` page.
- The exported code is only variables and config, not components. It does not give ready pages.
- Do not copy code from third-party "community" themes without checking the licence.

---

## Conclusion and recommendation

1. **shadcn/ui — the basis of the redesign.** Free, MIT, Next.js/Tailwind 4 compatible, the components are copied into the project. Start with `init` in the existing `frontend/` and with the components Button, Card, Sheet, Select, Form.
2. **tweakcn — choosing the theme for shadcn.** Make the palette and check the contrast before transferring it to `globals.css`; this is faster than selecting colours by hand.
3. **Refero — only as a source of ideas** for the structure of screens (catalogue, car card, calculator), without copying brand elements and without confidence in the licence.

Order: first tweakcn (choose the theme), then shadcn (components and screens), Refero — along the way, to compare the structure.
