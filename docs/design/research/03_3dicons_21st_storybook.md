# Research: 3dicons, 21st.dev, Storybook

Date: 2026-11-21. Sources — public pages, read via WebFetch. No registration, login, downloads or form submissions were made.
Context: the AUTOforYOU frontend on Next.js 16 (App Router), React, Tailwind CSS 4, TypeScript, Playwright. Goal — to understand how the resources will help the redesign.

Important: the prices and licences below are as stated on the pages at the time of reading; check them manually before use.

---

## 1. 3dicons (3D icons)

**Which site is the real one.** `https://3dicons.co` — a library of 3D icons (the site itself says "open source & premium 3D Icons"). `https://3dicons.com` — **another product**: "3D Icons 4000 by Iconshock", a paid pack (4000+ icons, 4K, a Figma file). For us `3dicons.co` is needed.

**What it is, price, licence.**
- The main library is free ("Download all"). Paid Pro — an online editor (colour, angle, remixes) and extended export.
- Pro on the page `https://3dicons.co/pro`: Free — $0; Pro — $99 one-time (Lifetime), there is also Monthly (price not stated). Pro: PNG up to 4096 px (up to 800 px in Free), premium materials, own textures, upload of your own FBX/GLB/GLTF models. Payment via Lemon Squeezy.
- The licence according to the site data is CC0 (as the site's FAQ section reports). This means commercial use without attribution. But I did not find an exact licence page or terms on AI training and resale; the FAQ behind the link from the site (Notion) could not be read. Before production — check the licence manually.
- The number of icons on the site contradicts itself: "1500+" in the text and "200 icons" in the footer. To clarify.

**Formats, weight, speed.** Exact data on SVG/PNG sizes and file weight could not be obtained. Only WebP previews and PNG export in Pro are visible. For pages this matters as follows:
- A 3D icon in PNG 512–1024 px usually weighs tens to hundreds of KB — for a hero or cards this is noticeable in LCP if the picture is large and the first on the screen.
- Rule: insert via `next/image` (WebP/AVIF, `sizes`, `priority` only for one hero picture), small sizes (64–128 px) for cards, do not drag 4096 px into the layout.

**How it is useful:** stylised 3D icons can bring life to empty states, categories (body, engine, country), "how it works" blocks — instead of flat icons from Lucide.

**Risks:** weight and LCP; inconsistency of style with the rest of the UI; do not take "CC0" as a given — check; when working with the Pro export — do not commit the files to git without optimisation (better to put them into `public/` already in WebP/PNG compressed sizes).

---

## 2. 21st.dev (a catalogue of React/Tailwind components)

**What it is.** A catalogue of UI components for React + Tailwind + shadcn/ui: components, templates, shadcn themes, shaders, gradients. The code is **copied** into the project, not installed as an npm dependency.

**Price.** Viewing the catalogue is free; you can copy 2 components a day for free. Membership removes the limit and opens premium templates. Separately — "21st AI" (UI generation/refinement) with a monthly limit of credits. Exact prices — `https://21st.dev/pricing`.

**Licence.** The page has no explicit licence name: it is said that after installation the code becomes yours and can be changed. Before commercial use — check the terms on the site and in each component separately.

**Which components.** Hero sections, pricing, reviews, buttons, input fields, dialogs are mentioned. Cards, filters, toasts are not listed on the page, but in the catalogue `https://21st.dev/community/components` they probably exist — check there.

**Installation (shadcn-compatible):**
- via the shadcn CLI from the registry format (`npx shadcn@latest add <component-url>`);
- via copying a prompt into an AI tool;
- MCP/CLI initialisation: `npx @21st-dev/cli@latest init --client claude` (see `https://21st.dev/mcp.md`).

**Compatibility.** Next.js, Vite, Remix, Astro are declared; the stack React + TypeScript + Tailwind. For Tailwind 4 and Next 16 — check the specific component (old ones may rely on `tailwind.config.js` and `forwardRef`).

---

## 3. Storybook (a catalogue and tests of components)

**What it is.** A tool for developing and viewing UI components separately from pages. **Licence MIT** (checked against the LICENSE in the `storybookjs/storybook` repository), free, open source. The current major version according to the site is 10 (the badge on the home page showed 9 — possibly outdated).

**Next.js.**
- The official page (`https://storybook.js.org/docs/get-started/frameworks/nextjs`): minimum Next.js ≥ 14.1, Webpack 5. Next 15/16 are not directly listed on this page — **before implementation check compatibility with Next 16 in the Storybook changelog.**
- The recommended option — `@storybook/nextjs-vite` (the author writes that Vite is better for most projects; Webpack — only with a custom Webpack/Babel setup).
- App Router is supported; components with `next/navigation` require `nextjs.appDirectory: true` in `.storybook/preview.tsx`.
- Installation: `npm create storybook@latest`.

**Tailwind 4.** The page mentions PostCSS and importing the global CSS in `.storybook/preview.tsx` (`import '../app/globals.css'`). The Tailwind 4 version is not mentioned — the Tailwind 4 config (via `@import "tailwindcss"` in CSS) should be picked up the same way, but check with a trial run.

**Tests.** On the home page and in the navigation: visual testing, interaction testing; visual tests — via Chromatic (a paid SaaS with a free tier). For a11y — the addon `@storybook/addon-a11y` (the Addons section in the documentation; not described on the home page). Vitest integration — in the Storybook documentation; not confirmed on the home page.

---

## How to embed it into AUTOforYOU (at the level of the idea)

1. **21st.dev** — take selectively: the hero of the home page, the tariffs/"import" block (pricing), listing cards, toasts. Copy the component via the shadcn CLI into `frontend/components/ui`, then adapt it to our tokens and texts (Ukrainian). Run each copy through Playwright (a `@smoke` test for the page).
2. **Storybook** — set it up separately from e2e: `npm create storybook@latest` with `nextjs-vite` in `frontend/`. First — 5–10 basic components (button, listing card, input field, toast). The stories use test data from the factories, not the live API (this matches the rule "no test goes to the network").
3. **a11y** — the a11y addon in Storybook for a quick check of contrast and ARIA; in Playwright — `@axe-core/playwright` on key pages (this is a separate check, Storybook does not replace it).
4. **3dicons** — 3–5 icons for empty states and categories, in WebP, sizes 128–256 px, via `next/image`. Before this — the licence check manually.
5. First — design tokens in `globals.css` (Tailwind 4 `@theme`), then the components. Otherwise the 21st components and Storybook will look like different projects.

## Risks and limitations

- **3dicons:** the "CC0" licence is per the site's words, the FAQ could not be read; inconsistent data on the number of icons; a 4096 px PNG weight will kill LCP; `.com` is another product, do not confuse them.
- **21st.dev:** the licence is not named explicitly; the quality of the components varies; a limit of 2 copies a day on the free tier; the code may pull in old patterns (`forwardRef`, `tailwind.config.js`) — check under Next 16 and Tailwind 4.
- **Storybook:** compatibility with Next 16 is not confirmed on the page; Chromatic is paid for a large volume; Next support requires careful reading of the versions in the changelog; the installation adds dependencies to the frontend (check the size of `node_modules` and the CI time, taking into account the disk limits).
- General risk: because of third-party components and 3D pictures one can get visual chaos and heavy pages — limit the set and check Lighthouse/LCP.

## Conclusion (recommendation)

- **Storybook (nextjs-vite) — yes**, as a catalogue and an a11y check of the components; first check compatibility with Next 16 with a trial installation in a separate branch.
- **21st.dev — yes, selectively**: hero, pricing, cards, toasts via the shadcn CLI; check the licence and the adaptation to Tailwind 4 for each component.
- **3dicons — conditionally**: for 3–5 icons in WebP sizes; until then manually confirm CC0 and the terms.
- First — design tokens and typography, then the components.

## Sources

- https://3dicons.co — the library, Free/Pro, CC0 (per the site's FAQ)
- https://3dicons.co/pro — prices $99 Lifetime, PNG export up to 4096 px
- https://3dicons.com — another product (Iconshock, 3D Icons 4000)
- https://21st.dev — the catalogue, shadcn compatibility, tariffs
- https://21st.dev/pricing — tariffs
- https://21st.dev/mcp.md — MCP/CLI installation
- https://storybook.js.org — home page, MIT, visual tests
- https://storybook.js.org/docs/get-started/frameworks/nextjs — Next.js, App Router, Next >= 14.1
- https://github.com/storybookjs/storybook/blob/next/LICENSE — MIT
