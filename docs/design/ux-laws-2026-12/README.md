# UX law audit, 2026-12

The four laws — [Laws of UX](https://lawsofux.com): **Jakob's**, **Fitts's**, **Hick's**, **Miller's**.
Tools: the skills `frontend-design` and `web-design-guidelines` (checks and origin — `.claude/skills/THIRD_PARTY_SKILLS.md`), `modern-web-guidance` for HTML/CSS/JS.
The «Графіт і лайм» design system was not changed: only the existing tokens, shadcn and lucide.

## What we found

| Page | Law | Problem | Solution |
|---|---|---|---|
| `/ua` catalogue | Hick | 14 filter fields are visible at once, the results go beyond the first screen | 8 main fields + «Більше фільтрів (N)» (More filters (N)); opened at once if an extra filter is in the URL |
| `/ua` catalogue | Jakob | Sorting is hidden in the filter form and works only after «Застосувати» (Apply); on OLX and AUTO.RIA it stands above the results and works at once | `Сортування` next to «Знайдено: N» (Found: N), changes the URL at once, resets `page` |
| `/calculator` | Miller | 11–12 items in one continuous list, the total only at the bottom | 4 groups (`th scope="rowgroup"`): auction, delivery, customs clearance, after customs clearance; the total is duplicated by a summary above the table |
| `/me` cabinet | Hick + Miller | 13–14 tiles in one column, emoji instead of the system icons | Sections «Купівля / Продаж / Акаунт» (Buying / Selling / Account) (for a broker also «Робота» (Work)), two columns, lucide icons |
| `/local/[id]` card | Fitts | — | Already good: on mobile there is a bottom bar «Подзвонити / Написати» (Call / Write) within thumb reach, targets ≥ 44 px. Not changed |
| Home page | Jakob | — | A familiar header (logo on the left, login on the right), one main button in the hero. Not changed |

## Before / after

| | Before | After |
|---|---|---|
| Catalogue, desktop | ![](before-ua-desktop.jpg) | ![](after-ua-desktop.png) |
| Catalogue, extra filters | — | ![](after-ua-more-open.png) |
| Catalogue, mobile | ![](before-ua-mobile.jpg) | ![](after-ua-mobile.png) |
| Calculator | ![](before-calc-breakdown.jpg) | ![](after-calc-breakdown.png) |
| Cabinet `/me` | 14 tiles in one column with emoji (no snapshot: the dev stack has no test login) | ![](after-me.png) |

The "before" shots were taken on the dev stack (`main`, demo data), the "after" shots — on the e2e stack (`[E2E]` data), so the cards in the results differ.
