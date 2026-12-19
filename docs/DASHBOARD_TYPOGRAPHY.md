# Dashboard typography

The CellForge research console uses a self-hosted copy of the Vazirmatn variable webfont for consistent Persian rendering across client machines.

- Upstream project: https://github.com/rastikerdar/vazirmatn
- Pinned upstream tag: `v33.003`
- Asset: `static/fonts/Vazirmatn[wght].woff2`
- License: SIL Open Font License 1.1; the unmodified license text is retained at `static/fonts/OFL.txt`.
- Delivery: same-origin `/dashboard/fonts/Vazirmatn[wght].woff2`; no third-party font host is required.
- Content Security Policy: font delivery remains covered by the existing `font-src 'self'` rule.

Technical module headings use English labels. Explanatory and operational guidance remains Persian. Latin identifiers, email addresses, numeric values and JSON output use left-to-right presentation where appropriate.

The console has system fallback fonts for environments where the font asset fails to load. The static UI regression suite verifies that the font file and license are present, that the stylesheet references the local asset, and that the CSP permits same-origin font loading.

This typography change does not alter API contracts, authorization, clinical governance, or the research-only restriction on model v2.
