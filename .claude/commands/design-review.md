---
description: Brainstorm on a mockup or page — 4 roles evaluate pros and cons in parallel, then a summary
argument-hint: "[what we are looking at: a claude.ai artifact link, the path to mockup files, or the page URL]"
---

Run a design review "brainstorm" of what is given in `$ARGUMENTS`. If the argument is empty — take the
last mockup or page that was discussed in this session; if there is none — ask in one line.

Goal: independent assessments from different roles and an honest summary with decisions. The review changes nothing in the code or in
the mockup: edits — only after the user's answer.

## 1. Prepare the material

The agents must read the same material, not a retelling.

- **claude.ai artifact** (`claude.ai/artifact/...`): read its files via Artifact `read` (for a Design canvas —
  `project/canvas.json`, then the needed `project/*.dc.html`). Pass the agents the paths to the saved
  files and one line about the format: `{{hole}}` — values from the script at the bottom of the file or from `data-props`.
- **Local files** (`frontend/app/...`, `.dc.html`, `.html`): pass the paths as they are.
- **Page URL** (dev server, staging): open it in the built-in browser, take `get_page_text` and screenshots
  of desktop and 375 px, save them in the scratchpad and pass the paths.

Context for all roles (one paragraph): AUTOforYOU — import of cars from the USA/Europe "turnkey" via a
partner broker + a catalog of ads in Ukraine; money — requests to the partner and the paid "TOP" placement; audience —
Ukraine, often from a phone; stack — Next.js 16, Tailwind 4, shadcn, tokens in `frontend/app/globals.css`.

## 2. Run 4 roles in parallel

In one message, four Agent calls: `subagent_type: Explore`, `model: sonnet`, read-only. To each:
the material from step 1, the context, its role and the single answer format.

| Role | What it evaluates |
|---|---|
| **Buyer** | A Ukrainian aged 30–45, cars up to $20k, doubts "import or Ukraine", afraid of fraud and hidden payments, on a phone. Is it clear in 5 seconds, is there trust, what is missing to submit a request or call, what is irritating. |
| **Conversion and marketing** | Knows auto.ria, Carvana, cars.com, Bidcars. Hierarchy of CTAs and the path to a request, first screen, differentiation, SEO potential of the structure, visibility of monetization (TOP), whether the US and Ukraine directions contradict each other. |
| **Accessibility and performance** | WCAG 2.2 AA (calculate the contrast of key color pairs), semantics and keyboard, focus, touch targets ≥44 px, 375 px, Cyrillic, font weights, LCP/CLS risks, difficulty of moving to tokens and shadcn. |
| **Devil's advocate and brand** | The strongest arguments AGAINST: template-like look, distinctiveness from competitors, suitability of font and palette for the car theme, is there the emotion "I want this car", not a "repaint" of the old one. Plus 2 alternative directions of 1–2 lines each: mood, color, font, main technique. |

Answer format of each role (in Russian, up to 250 words, without retelling the mockup):
1. 3 main pros (devil's advocate — 2).
2. 3–5 cons, each with a concrete fix: what to change.
3. A score 1–10 and a verdict in one phrase.

Rule for all roles: do not invent figures, reviews or facts about the partner — only "real data needed".

## 3. Summarize the results

Wait for all four. Then yourself, without a new agent:

- **Check the cons against the owner's decisions** in `D:/pyCharm/AUTOforYOU-docs/docs/ANSWERS.md`, `D:/pyCharm/AUTOforYOU-docs/docs/SPEC_*.md` and against what has already been done in
  the code (`docs/design/DESIGN_SYSTEM.md`, `frontend/app/globals.css`). A con that contradicts an owner's decision is not presented as a mistake — put it under "Disputed". A con already closed in the code — under "Already resolved".
- The answer to the user:
  1. Table: role | score | verdict. The average score.
  2. **What everyone recognized as strong** — 2–3 points.
  3. **Where almost everyone agreed** — the main thing; a con named by two or more roles.
  4. **Disputed** — what the user or the owner decides, with an indication whose decision it is.
  5. **Already resolved in the code** — if any.
  6. **Alternatives** from the devil's advocate — briefly.
  7. **My recommendation** — one, with the order of actions.
- At the end, offer the next step with one question: for example, make the next version of the mockup taking
  the review into account.

## 4. Do not do

- Do not edit the mockup, the code or task files within the review.
- Do not show the raw agent answers in full — only the summary; quotes — one line each, if needed.
- Do not run more than 4 roles unless the user asks: each role is a separate token cost.
