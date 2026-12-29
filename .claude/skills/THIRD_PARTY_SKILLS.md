# Third-party skills: origin and checks

Check of 2026-12-10, before installation: all files of the skill were read, looking for hidden instructions,
network commands, downloading and running code, reading `.env`/secrets, sending data outside, obfuscation.
The files were copied without changes (except CRLF → LF in `command.md`; the hash matches the upstream).
Update only with a repeated check of the diff.

## Installed

| Skill | Source | Commit | What it does | Check result |
|---|---|---|---|---|
| `frontend-design` | [anthropics/skills](https://github.com/anthropics/skills/tree/main/skills/frontend-design) | `c82f95bc9d46711013adb11f692bcd915f559ce0` (2026-12-04) | Design direction, typography, interface text, self-critique | Text only (SKILL.md + licence). No scripts, no commands, no network |
| `web-design-guidelines` | [vercel-labs/agent-skills](https://github.com/vercel-labs/agent-skills/tree/main/skills/web-design-guidelines) | `5a37a6329fbad3666c3207392a6a7c0110e92efb` (2026-11-20) | Audit of UI code by 100+ rules (a11y, focus, forms, animation, typography), output `file:line` | Text only. The rules are embedded (`references/command.md`, SHA-256 `d246b026…0234` matches the upstream `web-interface-guidelines@434b7f9`); pulling them from the network is explicitly forbidden. The section "Updating" with `curl` — manual update only |
| `seo`, `core-web-vitals`, `performance` | [addyosmani/web-quality-skills](https://github.com/addyosmani/web-quality-skills) | `afa8da942115f2961fdbfa80807ea0b232ff6c00`, check of 2026-12-15 | SEO and JSON-LD, access of AI bots; measurement and speed-up of LCP, INP, CLS | Text only, MIT. No scripts, hooks or hidden characters. `accessibility` and `best-practices` were not taken (they duplicate what is installed), and `web-quality-audit` (a bash script, needs `jq`) was not taken. The bot policy and `llms.txt` are the owner's decisions (12.3), the skill does not change them |

## Rejected

| Skill | Source | Reason |
|---|---|---|
| `impeccable` | [pbakaus/impeccable](https://github.com/pbakaus/impeccable) `ea6c368` | The launcher `scripts/impeccable` downloads via `curl`/`wget` and runs a binary engine (there is a checksum comparison, but the binary's code cannot be checked); `live-browser.js` — 581 KB of minified JS; it installs a hook that runs after every UI edit. It cannot be read and checked in full |
| `ui-ux-pro-max` | [nextlevelbuilder/ui-ux-pro-max-skill](https://github.com/nextlevelbuilder/ui-ux-pro-max-skill) `95b29e8` | No network calls were found in the scripts, but it is ~4 MB (Python scripts of 200+ KB, CSV/JSON databases) — it cannot be checked in full, and the work goes through running Python. In essence it is a generator of new palettes and fonts: for a project with a ready «Графіт і лайм» system it is rather harmful |
| `shadcn` | [shadcn-ui/ui](https://github.com/shadcn-ui/ui/tree/main/skills/shadcn) `c666d3c` | On each load it runs `npx shadcn@latest info --json` by itself (an unpinned version from npm), and `allowed-tools` pre-allows any `npx shadcn@latest *`, including `add <any registry URL>` — a supply-chain channel. The rules from `rules/*.md` are useful; they can be read as a reference |
| `claude-seo` | [AgriciDaniel/claude-seo](https://github.com/AgriciDaniel/claude-seo) `e878b34` | Checked 2026-12-15, selectively: 646 files, 12 MB, dozens of Python scripts, installers and hooks that read and edit files. It cannot be checked in full; some functions require paid services. What is needed is covered by `seo` |
