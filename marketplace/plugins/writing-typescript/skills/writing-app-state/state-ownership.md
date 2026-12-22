# Give each state value one owner

Classify every value by authority and lifetime before selecting an API. A value has one authoritative owner. Other layers may cache, display, or derive it, but they do not independently decide its truth.

## Choose ownership from the value's meaning

| Question | Classification | Default owner |
| --- | --- | --- |
| Does only one mounted UI subtree need it? | Local visual state | Nearest component that serves all consumers |
| Must reload, sharing a link, or browser navigation preserve it? | Navigation or filter state | URL or router |
| Did a backend return it, and can another actor change it? | Server state | Backend, with a query cache as the client view |
| Do events move work through guarded steps, cancellation, retries, or parallel activity? | Workflow state | Explicit actor or machine |
| Is it already shared client-only state with several consumers? | Legacy shared state | Existing store until evidence supports a scoped migration |

Classify the source, not its current container. A filter held in `useState` is still URL state when users must bookmark it. A job status held in Zustand is still server state when the backend controls transitions.

A two-state disclosure remains local visual state. Do not turn a toggle into a workflow merely because XState is installed or preferred elsewhere. Choose a machine when the actual event model needs guards, cancellation, retries, parallel work, or several meaningful steps.

## Separate source state from derived state

Store the smallest source facts. Compute filtered lists, display labels, progress summaries, and boolean predicates from their owner. Do not use an effect or subscription to keep an equivalent copy synchronized.

A client may keep temporary intent while a request is pending. Local transitions must not write backend-owned status. Model separate optimistic intent, then define reconciliation and rollback against the authoritative response. Do not silently promote the optimistic value into a second truth.

## Demand evidence for a new shared store

Before adding a Zustand store, record:

1. The consumers and writers.
2. Why lifting local state is insufficient.
3. Why the URL would not express shareable state.
4. Why TanStack Query would not own server state.
5. Why XState would not own workflow transitions.
6. The new store's lifetime, reset boundary, and authoritative writes.

“The package is installed,” “other features use it,” and “one access pattern is consistent” do not establish ownership.

A delivery constraint does not redefine the value. If the requested scope preserves the wrong owner, reject that disposition and propose the smallest scoped ownership correction. Do not expand the correction into unrelated state.

## Migrate only the boundary you change

Do not require a whole-repository migration. Keep legacy shared state where it still has clear consumers and writes. When a change crosses an ownership boundary, migrate the affected value and its readers together. Avoid dual writes. If a staged migration briefly needs compatibility reads, name the authoritative path and remove the bridge in the same scoped plan.

Backend records and jobs remain authoritative. A browser can poll, subscribe, cache, or optimistically display them, but it must not invent terminal job transitions that disagree with the backend. Python ownership changes require writing-python. Node server implementation belongs to writing-node when that skill exists.

## Trace a refresh through two screens

Suppose a list and a detail screen show project A. A refresh starts while both show its old name. The backend then returns a new name. Let both screens read the project from the same query cache entry. If the refresh has workflow state, let the machine track the pending operation. Copying the records into the machine would make them available in its snapshot, but every cache update would then need a matching machine update.

Exercise the choice by changing the name in the cache while the detail screen is open. Both subscribed screens should show the new name without a workflow transition. Then reject a refresh and check that the prior name remains visible alongside the error. The repository’s react-query-xstate fixture checks the source for a field named `copiedProjects`. A renamed copy could pass that check. The two-screen exercise checks what users see. See the [state testing guide](state-testing.md) for related checks.
