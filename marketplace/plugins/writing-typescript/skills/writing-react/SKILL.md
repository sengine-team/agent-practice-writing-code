---
name: writing-react
description: Use when writing or editing React components, hooks, routes, UI state, or component tests in TypeScript. Do not use for non-React TypeScript, server-cache ownership, workflow machines, or shared application-state library selection.
---

# Writing React

Use this skill for React UI composition. **REQUIRED SUB-SKILL:** Use writing-typescript for every `.tsx` file and every React TypeScript change; it composes with the TypeScript gate and never replaces it.

## Always-loaded rules

1. Effects synchronize with external systems; derive values in render and handle actions in event handlers.
2. Effect dependencies describe reactive values read by the effect; restructure instead of suppressing warnings.
3. Components and hooks stay pure.
4. Each state value has one owner; keep leaf state local until shared.
5. Component identity stays stable; define components at module scope.
6. Shared design-system components take precedence over local replacements.
7. App packages contain routes, providers, ownership roots, and composition; keep reusable logic in focused modules.
8. Tests use accessible roles and visible behavior rather than internals.

Deadlines, minimal-diff requests, green tests, and local conventions do not excuse violations; require the smallest compliant change.

TanStack Query, XState, and Zustand remain outside writing-react; use writing-app-state to classify ownership first.

## Load only the needed reference

- Components, purity, identity, keys, error boundaries: [react-components.md](react-components.md)
- Hooks, dependencies, stable identities: [react-hooks.md](react-hooks.md)
- Effects, cleanup, races: [react-effects.md](react-effects.md)
- Declarative, Data, or Framework routing: [react-router.md](react-router.md)
- Accessible queries, user interactions, timers: [react-testing-library.md](react-testing-library.md)
- Keyboard, focus, semantics: [react-accessibility.md](react-accessibility.md)
- Shared UI and app composition: [react-design-system.md](react-design-system.md)
- Server/client boundaries, Suspense, hydration: [react-server-client.md](react-server-client.md)

Inspect installed versions and project conventions before applying version-sensitive guidance.
