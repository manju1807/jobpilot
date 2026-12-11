# Frontend interview bank and rubric

Generalised question bank for frontend, UI and web engineering roles. Select topics that
the job description names; skip the rest. Levels: J = junior (0–2 years), M = mid
(2–5), S = senior (5+). Behavioural questions are in `behavioral.md`.

## Contents

1. Typical loop
2. Question bank by topic
3. Practical and take-home tasks
4. Scoring rubric

## 1. Typical loop

Recruiter screen → JavaScript/TypeScript fundamentals or online test → UI coding round
(build a component) → frontend system design (M/S) → behavioural or hiring manager round.

## 2. Question bank by topic

**JavaScript and TypeScript**
- (J) Explain `let`, `const` and `var`, and hoisting.
- (J) What is a closure? Give a practical use.
- (J/M) Explain the event loop: call stack, microtasks and macrotasks. Order the output of a snippet with `setTimeout`, `Promise.then` and `queueMicrotask`.
- (M) Implement `debounce` and `throttle`. When would you use each?
- (M) Explain `this` binding rules and arrow functions.
- (M) Implement `Promise.all` or a concurrency-limited task runner.
- (M/S) TypeScript: generics, utility types (`Partial`, `Pick`, `Record`), discriminated unions, `unknown` vs `any`.

**Browser and web platform**
- (J) What happens between typing a URL and seeing the page?
- (M) Critical rendering path; reflow vs repaint; how to avoid layout thrashing.
- (M) Event delegation, bubbling and capturing.
- (M) Storage options: cookies, localStorage, sessionStorage, IndexedDB; security trade-offs.
- (S) Service workers, caching strategies and offline support.

**HTML, CSS and accessibility**
- (J) Semantic HTML; why it matters for accessibility and SEO.
- (J/M) Flexbox vs grid; build a responsive layout.
- (M) Specificity, the cascade, stacking contexts and `z-index` bugs.
- (M) Accessibility: keyboard navigation, focus management in a modal, ARIA roles, colour contrast (WCAG 2.2 AA).

**Frameworks (React, Vue, Angular, Svelte: match the JD)**
- (J) Props vs state; controlled vs uncontrolled inputs.
- (M) React: rendering and reconciliation, keys, `useEffect` dependencies and cleanup, memoisation (`useMemo`, `useCallback`, `memo`).
- (M) State management: local state, context, a store (Redux, Zustand, Pinia); when to use which.
- (M/S) Server-side rendering, static generation, hydration, and server components.
- (S) Diagnosing a slow page: profiling, bundle analysis, code splitting.

**Performance**
- (M) Core Web Vitals (LCP, INP, CLS) and how to improve each.
- (M) Image optimisation, lazy loading, preloading and HTTP caching headers.
- (S) Rendering 10,000 rows: virtualisation and its trade-offs.

**Testing and quality**
- (J/M) Unit vs integration vs end-to-end tests; testing a component by behaviour (Testing Library).
- (M) Mocking network calls; flaky end-to-end tests and how to fix them.

**Security**
- (M) XSS and how frameworks escape output; when `dangerouslySetInnerHTML` or `v-html` is risky.
- (M) CSRF, CORS, Content Security Policy, and where to keep auth tokens.

**Frontend system design (M/S)**
- Design an autocomplete or typeahead (debouncing, caching, race conditions, accessibility).
- Design an infinite news feed (pagination, virtualisation, optimistic updates).
- Design a design-system component library (API, theming, versioning, accessibility).
- Design a real-time collaborative editor or chat UI (WebSockets, conflict handling).

## 3. Practical and take-home tasks

- Build a searchable, sortable data table with loading and error states.
- Build an accessible modal, tabs or dropdown component.
- Fetch from an API, paginate, and cache results.
- Fix a bug in an unfamiliar component and explain the root cause.

## 4. Scoring rubric

Score 1–4 per dimension (1 weak, 2 developing, 3 solid, 4 strong).

| Dimension | What "3 – solid" looks like |
|---|---|
| Fundamentals | Correct explanation of JS, browser and CSS behaviour, with an example |
| Problem solving | Clarifies requirements, states the approach before coding, handles edge cases |
| Code quality | Readable names, small functions, no global state leaks, types where relevant |
| UI craft and accessibility | Keyboard and screen-reader support, loading, empty and error states |
| Performance awareness | Names the cost of renders and network calls; measures before optimising |
| Communication | Thinks aloud, takes hints, explains trade-offs |
| Design (M/S) | Covers data flow, state, caching, failure modes and accessibility, and justifies choices |

Interview-ready: average 3.0 or more, with no dimension below 2.
