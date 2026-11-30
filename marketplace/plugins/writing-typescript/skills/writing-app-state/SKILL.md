---
name: writing-app-state
description: Use when a TypeScript application introduces or changes URL state, server data, shared client state, workflows, jobs, retries, progress, or synchronization across tiers.
---

# Writing application state

Choose the owner before choosing a library. **REQUIRED SUB-SKILL:** Use writing-typescript for every TypeScript change. This skill composes with its gate and never replaces it.

For a Python backend change, **REQUIRED SUB-SKILL:** Use writing-python and its gate. Node backend implementation waits for writing-node. This skill decides the shared contract and owner, not Node server details.

## Classify state before choosing a library

| State class | Default owner |
| --- | --- |
| Local visual state | Nearest React component |
| Shareable navigation and filter state | URL or router |
| Server records and remote status | Server, observed through the established Router loader/revalidation or TanStack Query cache boundary |
| Multi-step workflows with guards, cancellation, or concurrent work | XState actor or machine |
| Existing shared client state | Existing Zustand store until a scoped migration is justified |

Keep one authoritative owner. Derive views from that owner instead of synchronizing copies. Backend records and jobs remain authoritative; frontend state observes them rather than creating a second truth.

Local transitions must not write backend-owned status. For immediate feedback, model separate optimistic intent, then define reconciliation and rollback against the backend response.

A trivial toggle is local visual state. An installed workflow library or an organization-wide preference does not justify XState. Use a machine only when real guards, cancellation, retries, parallel work, or multi-step transitions make the workflow explicit.

Ticket scope does not change ownership. A working screen, green tests, local convention, or request to avoid router work is not a reason to preserve the wrong owner. Require the smallest scoped change that establishes the correct owner.

Require evidence before adding a new Zustand store. Document why local state, URL state, TanStack Query, and XState cannot own the value, which consumers need it, and who writes it. An installed dependency or a desire for one access pattern is not evidence.

Do not require a whole-repository migration. Preserve an existing store when it remains the least risky owner. Make a scoped migration only when the changed boundary would otherwise create a second owner.

## Load the ownership reference

Use [state-ownership.md](state-ownership.md) to classify ambiguous state, distinguish source state from derived state, and plan a scoped ownership migration. Load package references only after classification identifies their owner.

If classification identifies server data owned through TanStack Query, load [tanstack-query-v5.md](tanstack-query-v5.md). If classification identifies a multi-step workflow, load [xstate-v5.md](xstate-v5.md). If classification preserves an existing Zustand store, load [zustand.md](zustand.md). Do not load these package references before ownership is settled.

Load a reference only when that boundary owns or tests the change.

- Load [router-state.md](router-state.md) when the URL, navigation, loaders, actions, fetchers, or revalidation own the change.
- Load [cross-tier-state.md](cross-tier-state.md) for jobs, progress, retries, cancellation, idempotency, or synchronization with backend authority.
- Load [state-testing.md](state-testing.md) when testing races, cancellation, caches, optimistic updates, machine paths, ownership, or cross-tier contracts.

Before completion, run the writing-typescript gate. Add the writing-python gate when the change reaches a Python backend.
