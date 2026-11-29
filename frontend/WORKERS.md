# Rules for agents building a feature part

You are one of four agents working in this folder **at the same time**. Follow these rules exactly.

## Where you may write
Only inside your own feature folder (named in your brief), e.g. `src/features/pdf/`. Create any files you need there.
Do **not** edit anything else: not `src/lib/*`, not `src/components/*`, not `globals.css`, not `package.json`, not another feature folder.
If you need a change outside your folder, stop and say so in your final report.

## Never run
`npm install`, `npm i`, `next build`, `npm run build`, `npm run dev`, any git command. Do not add dependencies.
Installed and usable: `react` 19, `next` 16, `tailwindcss` 4, `katex`, `react-pdf` 11.

## Read first
- `src/lib/types.ts`: every backend data shape. Comments list every status value.
- `src/lib/api.ts`: the only way to call the backend (`api.*`). Errors are `ApiError` with a human `message`: show it as-is.
- `src/lib/store.tsx`: `useApp()` gives app state and the cross-part methods (`openPage`, `highlightConcept`, `openTab`, `startTrace`, `refreshGaps`, `reloadCourse`). Never import another feature; talk through these methods.
- `src/lib/math.tsx`: `<Tex tex="..." />` and `<MathText text="..." />` for formulas.
- `contracts/samples.json`: one real response from every endpoint.
- `src/components/Overview.tsx`: an example tab, for style.

## Look and feel
- Every file starts with `"use client";`.
- Colours only through theme tokens, never hex: Tailwind `bg-card text-ink text-soft text-pop text-ok text-warn border-line bg-pop/10`, or CSS `var(--pop)` etc. Three themes switch these.
- Ready-made classes: `.glass` (frosted panel), `.btn` (primary), `.btn ghost` (secondary), `.inp` (text input), `.label` (small mono uppercase caption).
- Fonts: `font-serif` for headings and concept names, default sans for text, `.label` / `font-mono` for meta.
- Your tab fills a scrollable area; give it padding `p-8` (chat pane: `p-5`).
- Accessible: real `<button>`s, labels on inputs, `role="alert"` on errors, visible focus.
- Respect `prefers-reduced-motion` for any animation you add.

## Checks before you report
```
npx tsc --noEmit
npx eslint src/features/<your-folder>
```
Fix every error in your folder. Type errors in **other** folders belong to other agents working right now: ignore them, mention them.

## Final report
List the files you created, what each does, the check output, and anything in your brief you could not do.
