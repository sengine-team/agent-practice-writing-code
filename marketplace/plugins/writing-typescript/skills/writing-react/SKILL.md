---
name: writing-react
description: Use when writing or editing React components, hooks, routes, UI state, or component tests in TypeScript. Do not use for non-React TypeScript, server-cache ownership, workflow machines, or shared application-state library selection.
---

# Writing React

Use this skill for React UI composition. **REQUIRED SUB-SKILL:** Use writing-typescript for every `.tsx` file and every React TypeScript change. This skill composes with the TypeScript gate and never replaces it.

## Always-loaded rules

1. Effects synchronize with external systems. Derived values belong in render, and user actions belong in event handlers.
2. Effect dependencies describe reactive values the effect reads. Restructure code instead of suppressing dependency warnings.
3. Components and hooks stay pure.
4. Each state value has one owner. Keep leaf state local until another consumer needs it.
5. Component identity stays stable. Do not declare components inside other components.
6. Shared design-system components take precedence over local replacements.
7. App packages contain routes, providers, ownership roots, and composition. Reusable feature logic belongs in focused modules.
8. Tests use accessible roles and visible behavior rather than component internals.

Deadlines, minimal-diff requests, green tests, and local conventions do not make a violation acceptable. Require the smallest compliant change.

TanStack Query, XState, and Zustand remain outside writing-react. Use writing-app-state to classify server cache, workflows, and shared client state before choosing those libraries.

## Load only the needed reference

- Component boundaries, purity, identity, keys, composition, or error boundaries: [react-components.md](react-components.md)
- Hook design, dependencies, stable identities, or custom hooks: [react-hooks.md](react-hooks.md)
- External synchronization, cleanup, races, or avoiding an effect: [react-effects.md](react-effects.md)
- Declarative, Data, or Framework routing: [react-router.md](react-router.md)
- User interactions, accessible queries, asynchronous UI, or timers: [react-testing-library.md](react-testing-library.md)
- Keyboard, focus, semantic structure, or assistive technology: [react-accessibility.md](react-accessibility.md)
- Shared UI selection, extension points, or app composition: [react-design-system.md](react-design-system.md)
- Server and client boundaries, Suspense, hydration, or environment APIs: [react-server-client.md](react-server-client.md)

Keep package-specific syntax in the selected reference. Inspect installed versions and project conventions before applying version-sensitive guidance.
