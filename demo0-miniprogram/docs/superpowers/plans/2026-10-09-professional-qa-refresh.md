# Professional QA UI Implementation Plan

> **For agentic workers:** Implement this small, scoped plan sequentially in the current checkout; request an independent review after verification.

**Goal:** Apply the three user-approved mockups to professional question detail, answer detail and answer publishing.

**Architecture:** Reuse quanta-navbar, author-row, comment-list and comment-composer. Keep local page tokens and add an opt-in action-bar reading layout so unrelated callers keep their behavior. Preserve all service calls, acceptance permissions, submission recovery and pagination.

**Tech Stack:** Native WeChat WXML/WXSS, TypeScript and tracked JavaScript twins, Node test runner, official wcc/wcsc, miniprogram-automator.

**Spec:** User-approved images exec-a9ed07e4, exec-78db7ac1 and exec-34a2fb5a in the current conversation.

## Constraints

- Only these three pages and an opt-in shared action-bar presentation change. No backend, global theme, drafts, sorting or upload functionality.
- Gray #F6F7F9 background, white rounded cards, apricot navigation and orange actions. Retain full readable body and existing image preview.
- Preserve invalid, loading, retry, pending submission and author-only acceptance states.
- Preserve unrelated uncommitted changes; baseline is `%TEMP%/quanta-qa-before-20261009`, not HEAD. No commit or push requested.

## Implementation and verification

- [x] Add focused production-TS navigation and keyboard tests; confirm RED before adding handlers. Existing comment and submission tests remain unchanged.
- [x] Add measured custom navigation with safe back fallback to all three pages. Bind `onNavMetrics` and reserve its reported height.
- [x] Refresh question/answer cards, label the existing write-answer entry, and enable existing reading comment layout. Add `readingLayout` to detail-action-bar without changing its dispatch semantics.
- [x] Move the existing publish button to a safe-area-aware bottom bar; `onKeyboardHeightChange` sets a finite nonnegative offset and `onInputBlur` resets it. Keep MAX_LEN=2000 and `onSubmit` unchanged.
- [x] Sync existing JS twins, run focused Node tests and typecheck, then compile changed WXML/WXSS with official compilers.
- [x] Render real source with explicitly labeled fixtures; measure navigation, cards, native buttons and bottom controls in Developer Tools. Record real API reads separately from fixture/device proof.
- [x] Request a scoped independent review, fix confirmed issues and save evidence in `docs/verification/2026-10-09-professional-qa/`.
