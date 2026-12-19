# Component showcase

Five theme proposals (and today's look), then 21 interactive components in 8 palettes, light and dark. All numbers on the page are made-up samples.

- **Look at it**: open `ciara-showcase.html`. It is one file and needs nothing else.
- **Reuse it**: copy `parts.tsx` (the components), `scroll.tsx` (the scrollbars) and `showcase.css`. They need React and the colour
  variables used in the CSS (`--color-accent`, `--color-success`, `--color-background-surface` and the rest).
- **Themes**: `looks.css` holds each one as CSS variables on `[data-look]`, `looks.tsx` draws the small app in all of them.
- **Change it**: `npm run dev`, open `/showcase/index.html`, edit, then `npm run showcase` to rebuild the single file.

Ciara itself uses versions of these fed by real data: `src/viz.tsx`, `src/Overview.tsx`, `src/YourWork.tsx`, `src/PromptBox.tsx`
and `src/BlobSwitch.tsx`. This page is the reference and is not part of the app build.
