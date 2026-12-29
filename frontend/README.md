# Frontend AUTOforYOU

Next.js 16 (App Router), React 19, Tailwind. The whole project and how to run it are described in the [README](../README.md); the rules are in
[CLAUDE.md](../CLAUDE.md) and [AGENTS.md](AGENTS.md); the look and feel is in [DESIGN_SYSTEM](../docs/design/DESIGN_SYSTEM.md).

The site opens through nginx: `docker compose up -d` in the root, then http://localhost (not `:3000`).

| Command (from `frontend/`) | What it does |
|---|---|
| `npm ci` | Install dependencies |
| `npx tsc --noEmit` | Check types |
| `npm run lint` | ESLint |
| `npm run build` | Production build |
| `npm run storybook` | Component catalog on :6006 |

E2E tests are run from the root: `bash scripts/e2e-run.sh <spec>`; details — [TEST_CASES](../docs/TEST_CASES.md).

| Folder | What is inside |
|---|---|
| `app/` | Pages |
| `components/` | Components |
| `lib/` | API requests, formats, shared rules |
| `e2e/` | Playwright tests |
