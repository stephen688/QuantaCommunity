# Search Result Quanta Refresh Implementation Plan

> **For agentic workers:** Execute the approved scope with the user-requested subagents, then perform an independent review. Preserve unrelated working tree changes; do not commit or push.

**Goal:** Reproduce the accepted search-result and full-summary mockups in the native mini-program using real service data.

**Architecture:** Keep routes, search/RAG contracts, paging and interaction services. Add opt-in shared component variants and shared text formatting; use a reusable measured native navbar for the two pages.

**Tech Stack:** Native WXML/WXSS, TypeScript, node:test production compilation, installed WeChat DevTools compiler/automator.

**Spec:** `design-preview/search-result-quanta-v1/search-result-overview.png`, `preview.html`, `README.md`.

## Global Constraints

- Match the accepted image: #F6F7F9 background, #20243A body, #747B8A muted text, #C94F00 emphasis, #FF6700 selected underline, white cards and shallow apricot ambient header.
- Match compact thumbnail layout, two-line title/summary, three-line AI preview, source metadata and existing answer/interaction actions.
- Use real API data. Never embed design fixtures in production or invent AI headings/conclusions. No backend or API changes.
- Optional component variants preserve existing defaults. Do not make search depend on home-private components.
- Write focused failing behavior tests before changing behaviors; presentation-only work is verified through native compilation and rendering.
- Baseline copies for review: `%TEMP%/quanta-search-result-baseline-20261008`.

### Task 1: Shared card and safe highlight presentation

**Files:** `components/content-card/index.ts|wxml|wxss|json`, new `utils/search-highlight.ts`, optional new highlight component, focused `tests/search-result-card.test.cjs`.

**Interface:** `content-card` accepts `theme="quanta"`, `layout="search|source"` (default existing layout), and `highlightKeyword`. Keeps `cardtap`, `tapauthor`, `interactionchange` events. Only new variants parse search highlights. Compact source variant hides footer and summary, retains source navigation/answer count. Use shared image assets, never home-private asset paths.

- [x] Verify failing behavior for safe `<em>` highlight fragments, literal special-character keywords, unknown/zero answer count, unchanged default card output and navigation/interaction contracts.
- [x] Implement title/summary text fragments without rendering arbitrary HTML; preserve original card item in route and interaction events.
- [x] Apply pixel-scaled mockup styling and add focused regression checks.

### Task 2: Shared search input and AI text presentation

**Files:** `components/search-input-bar/index.ts|wxml|wxss`, `components/ai-summary-card/index.ts|wxml|wxss`, shared assets, new `utils/ai-summary-text.ts`, focused tests.

**Interface:** Search input accepts `readonly` (default false) and `actionLabel` (default empty); readonly field or right action emits `edit` without input/submit mutation. Existing editable behavior stays intact. AI summary accepts `theme="quanta"` with three-line preview and source count. Utility exports `parseAiSummary(text): { kind: 'heading'|'paragraph'; text: string }[]` and `getAiSummaryPreview(text): string`. Parsing formats existing headings/paragraphs only, never generates content.

- [x] Verify failing tests for readonly edit behavior and Markdown/plain-text formatting with preserved meaningful content.
- [x] Implement optional modes and image-matched AI card.
- [x] Run focused tests; coordinate page-facing interfaces with page agent.

### Task 3: Native page layouts and shared navbar

**Files:** `pages/search-result/index.ts|wxml|wxss|json`, `pages/search-ai-detail/index.ts|wxml|wxss|json`, new `components/quanta-navbar`, page behavior tests.

**Interface:** Navbar accepts `title`, emits `back` and `metrics` with `{ totalHeight }`, occupies measured status/capsule height. Pages use `onNavMetrics` for detail scroll height. Result input binds `edit` to existing back-to-search behavior. Cards use Task 1 variants; AI body uses Task 2 formatter.

- [x] Verify failing behavior tests for route/back fallback, filter-to-summary context and source-count/summary mapping without altering API semantics.
- [x] Reproduce both mockup layouts, ambient header, card spacing and reading surface with safe-area support.
- [x] Preserve result request concurrency, refresh, tab switching, paging and all error/empty states. Keep actual summary text selectable.

### Task 4: Integration, visual verification and independent review

**Files:** `docs/verification/2026-10-08-search-result/` evidence and README.

- [x] Run focused tests and TypeScript check; compile changed native templates/styles.
- [x] Inspect real simulator result and full-summary pages, then use explicitly labelled render fixtures if service failures prevent image comparison. Restore runtime data afterward.
- [x] Check modified input and card defaults against existing consumers; verify tab/back/source navigation without changing server data.
- [x] Cross-review shared text formatting and have the primary agent inspect pages/cards against the baseline and approved image; fix material findings. Full independent review was not completed.
- [x] Deliver actual implementation screenshots and distinguish native render, fixture, live API and device evidence.

Verification limits: native rendering and real service data are recorded in docs/verification/2026-10-08-search-result/README.md. Runtime navigation passed through source-post entry but return-stage automation timed out; back/edit behavior passed focused compiled-production tests. Phone verification remains pending.
