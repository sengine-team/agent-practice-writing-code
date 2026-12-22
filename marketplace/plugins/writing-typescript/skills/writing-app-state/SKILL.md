---
name: writing-app-state
description: Use when a TypeScript application introduces or changes URL state, server data, shared client state, workflows, jobs, retries, progress, or synchronization across tiers.
---

# Writing application state

Choose the owner before choosing a library. **REQUIRED SUB-SKILL:** Use writing-typescript for every TypeScript change; this skill composes with its gate and never replaces it.

For a Python backend change, **REQUIRED SUB-SKILL:** Use writing-python and its gate. Node backend implementation waits for writing-node; this skill owns only the shared contract and frontend observation.

## Classify state before choosing a library

| State class | Default owner |
| --- | --- |
| Local visual state | Nearest React component |
| Shareable navigation and filter state | URL or router |
| Server records and remote status | Server, via Router loader/revalidation or TanStack Query cache |
| Multi-step workflows (guards, cancellation, concurrency) | XState actor or machine |
| Existing shared client state | Existing Zustand store until scoped migration is justified |

Keep one authoritative owner and derive views instead of syncing copies. Backend records and jobs stay authoritative; local transitions must not write backend-owned status—model separate optimistic intent with reconciliation and rollback against backend responses.

A trivial toggle is local visual state; an installed library does not justify XState without real guards, cancellation, retries, or multi-step transitions.

Ticket scope does not change ownership. Green tests, local convention, or avoiding router work never preserve the wrong owner; require the smallest scoped change that fixes ownership.

Require evidence before adding a new Zustand store: document consumers, writers, and why local state, URL state, TanStack Query, and XState cannot own the value. An installed dependency or one access pattern is not evidence. Do not require a whole-repository migration; preserve an existing store when it remains the least risky owner, and use a scoped migration only where a change would otherwise create a second owner.

## Load references after classification

Use [state-ownership.md](state-ownership.md) to classify ambiguous state and plan scoped migrations. Load package references only after classification settles ownership:

- If classification identifies server data owned through TanStack Query, load [tanstack-query-v5.md](tanstack-query-v5.md).
- If classification identifies a multi-step workflow, load [xstate-v5.md](xstate-v5.md).
- If classification preserves an existing Zustand store, load [zustand.md](zustand.md).
- URL, loaders, actions, fetchers, or revalidation: [router-state.md](router-state.md)
- Jobs, progress, retries, cancellation, idempotency: [cross-tier-state.md](cross-tier-state.md)
- Races, cancellation, caches, rollback, machine paths, ownership: [state-testing.md](state-testing.md)

Run the writing-typescript gate (plus writing-python for Python backend changes) before completion.
