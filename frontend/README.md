# TamSquare web app

React 19 + TypeScript + Vite 8 + Tailwind CSS 4. Built in Phase 3 (`docs/build_plan.md`).

```powershell
npm run dev        # http://127.0.0.1:5173, proxies /api to Django on :8000
npm run typecheck
npm run lint       # oxlint
npm test           # Vitest
npm run test:e2e   # Playwright (run `npx playwright install chromium` once first)
```

Structure follows `docs/file_structure.md` §3.
