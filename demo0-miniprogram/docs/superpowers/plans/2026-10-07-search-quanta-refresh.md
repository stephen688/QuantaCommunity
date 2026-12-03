# Search Quanta Refresh Implementation Plan

> **For agentic workers:** Execute the user-approved scope with the requested subagents, then perform an independent review. Keep all unrelated working tree changes.

**Goal:** Implement the accepted search entrance mockup using the home/follow orange theme, without backend changes.

**Architecture:** Keep the existing search services, routes, response contracts, and loading/error handling. Apply page-scoped styling, presentation limits, collapsible history, and a backward-compatible optional search input theme/action mode.

**Tech Stack:** Native WeChat WXML/WXSS, TypeScript, node:test and existing production-compiler, WeChat DevTools automator when available.

**Spec:** `design-preview/search-quanta-v1/search-overview.png`; user-approved two history rows, six keywords, three questions, hide zero likes, remove per-question card backgrounds, compact alumni row.

## Global Constraints

- No backend, search-service, data-cleaning or recommendation-quality changes.
- Use actual endpoint data; no preview fixtures in production.
- Preserve other pages and their existing uncommitted changes.
- Do not commit or push without user request.
- Apply orange input presentation only when opted in by the search page.
- Reuse safe-area/status/capsule measurements from home/follow patterns.
- User expanded scope to replace the shared load-failure presentation, including rateLimited states; keep backend policies and retry events unchanged.

### Task 1: Page layout and theme

**Files:** `miniprogram/pages/search/index.wxml`, `index.wxss`, `index.json`, page-local icon assets if needed.

- [x] Add custom navigation with back action and real status/capsule space.
- [x] Match the accepted preview's apricot ambient glow, white cards, orange hot chips, neutral history chips, fine question dividers and compact horizontal alumni.
- [x] Bind history expansion state, hide zero-like labels, allow two-line titles.
- [x] Keep all existing loading/error/empty and navigation behavior.
- [x] Validate WXML/WXSS in the native compiler and inspect the actual page screenshot (current network-error state; see verification README).

### Task 2: Presentation and search interactions

**Files:** `miniprogram/pages/search/index.ts`, `miniprogram/components/search-input-bar/index.ts|wxml|wxss`, `tests/search-page.test.cjs`.

- [x] Write behavior tests using production compilation and actual page/component methods, mocking only the WeChat runtime and HTTP boundary. Run them before implementing.
- [x] Consume all history, collapse its rendered area to two fixed-height chip rows, measure natural tag height to show expansion only when needed; clear the expansion state after successful clearing.
- [x] Refresh history when returning to the page, retaining input; avoid duplicate history requests on first load.
- [x] Limit endpoint recommendations to six keywords, three questions and a compact alumni row; preserve ordinary search terms and content routes.
- [x] Add an opt-in orange theme and submit-on-right-action mode to the search input component; retain old defaults for other callers.
- [x] Initialize navigation metrics with safe fallback; the back action should use the existing cancel/navigation behavior.
- [x] Run `node --test tests/search-page.test.cjs` and `npm run typecheck`.

### Task 3: Integration and review

**Files:** `docs/verification/2026-10-07-search/README.md` and actual runtime screenshots/evidence where available.

- [x] Run appropriate existing mini-program tests once after integration (18/18).
- [ ] Complete all native interaction checks: actual data/counts, zero likes, right-action submit and history expansion passed; return/content/profile chain and clear-confirm UI remain unverified. Behavior tests cover changed input/history methods. See README for backend/automation limits.
- [x] Verify the other input-bar consumer keeps its defaults (behavior test).
- [x] Independently review only the scoped diff and fix material issues.
- [x] Record passed checks separately from simulator/device limitations; deliver the actual screenshot and changed file links.

### Task 4: Shared loading failure presentation (user-added scope)

**Files:** `miniprogram/components/state-block/index.wxml`, `index.wxss`, `assets/network-quanta.svg`.

**Spec:** User's attached home-page screenshot shows the old red circle graphic and green dashed retry button.

- [x] Replace the network/error illustration with restrained apricot line art matching the redesigned pages.
- [x] Apply #20243a title, #747b8a copy and a light orange solid pill action for errors, including rateLimited/forbidden states.
- [x] Keep empty/finished illustrations, error copy, HTTP classification and action-event bindings unchanged.
- [x] Run native WXML/WXSS compilation, inspect the illustration and verify the existing retry action still fires (native rateLimited render fixture, original handler called once).
- [x] Independently review the narrow presentation diff. This is a style-only change; no source-text or CSS-mirroring tests.
