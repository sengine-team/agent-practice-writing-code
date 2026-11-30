---
example_toolchain:
  node: "24.19.0"
  typescript: "6.0.3"
  eslint: "10.8.1"
  typescript_eslint: "8.67.0"
  test_runner: "vitest@4.1.11"
  dependencies:
example_proofs:
---

# Test state ownership and contested outcomes

State tests should prove which owner wins when events overlap.

A happy-path render does not cover races, cancellation, cache replacement, optimistic rollback, machine paths, or cross-tier retries.

## Write ownership assertions first

For each important value, name the authoritative owner and every derived observer. Add an ownership assertion that proves a mutation reaches the owner and observers do not become writable copies.

A useful test can state: one authoritative owner remains after navigation, refetch, retry, and remount.

Test these observable invariants:

- A late response cannot overwrite a newer result.
- Aborted work cannot commit, even after cancellation. Prove both an abort-aware transport and a current-request or `signal.aborted` check before client state commits. Cancellation is cooperative.
- The previous cache value is restored after an optimistic failure.
- Cache keys separate every input that changes a result.
- Every permitted machine path reaches its intended state, and forbidden events do not bypass guards.
- A retry sends the same idempotency key for one logical operation.
- A cross-tier contract round-trips every status, version, progress value, and error shape.

Use a controllable deferred promise or fake transport for ordering. Assert visible state and public snapshots. Do not test races with arbitrary sleeps.

Pass `AbortSignal` to cancellable work. Assert both the abort and the absence of a late commit. A transport may ignore cancellation or finish concurrently, so guard the client commit with the current request identity or the signal state. MDN documents the browser [AbortController](https://developer.mozilla.org/en-US/docs/Web/API/AbortController) contract.

For TanStack Query, create a fresh client per test and seed the cache. Disable retries unless the test concerns retries. Assert cache contents before and after mutation callbacks.

Follow the official [testing guide](https://tanstack.com/query/latest/docs/framework/react/guides/testing), [query cancellation guide](https://tanstack.com/query/latest/docs/framework/react/guides/query-cancellation), and [optimistic updates guide](https://tanstack.com/query/latest/docs/framework/react/guides/optimistic-updates).

```ts
// example: good
import { expect, test } from "vitest";

interface Project { readonly id: string; readonly name: string }

async function renameOptimistically(
  cache: Map<string, Project>,
  next: Project,
  save: () => Promise<Project>,
): Promise<void> {
  const previous = cache.get(next.id);
  cache.set(next.id, next);
  try {
    cache.set(next.id, await save());
  } catch (error: unknown) {
    if (previous === undefined) cache.delete(next.id);
    else cache.set(next.id, previous);
    throw error;
  }
}

test("the previous cache value is restored after optimistic rollback", async () => {
  const cache = new Map([["p1", { id: "p1", name: "Old" }]]);
  const operation = renameOptimistically(
    cache,
    { id: "p1", name: "Optimistic" },
    () => Promise.reject(new Error("rejected")),
  );
  expect(cache.get("p1")?.name).toBe("Optimistic");
  await expect(operation).rejects.toThrow("rejected");
  expect(cache.get("p1")?.name).toBe("Old");
});
```

## Cover machines and contracts as paths

Generate a table of machine path cases from public events: start state, event sequence, expected state, effects, and rejected transitions. Cover cancellation and retry branches as well as terminal states.

Do not call private guards as a substitute for transition tests.

Run cross-tier contract tests on both producer and consumer fixtures. Assert unknown status rejection, version ordering, repeated idempotency keys, cancellation races, and stale progress after completion.

These tests protect the shared boundary without prescribing server framework implementation.

**Preferred pattern:** Test contested ordering and public outcomes. Use isolated caches, explicit event sequences, controllable promises, and shared serialized fixtures.

**Gate coverage:** TypeScript proves contract shapes and exhaustive cases. Application tests must cover race winners, cancellation, cache-key behavior, machine paths, ownership assertions, and cross-tier contracts. Document proof: the executable example proves optimistic cache write and rollback to the previous value after rejection.

**Version boundary:** AbortController is a web platform API. Query and machine test helpers vary by installed major, so inspect package metadata before using them. The executable proof uses only TypeScript, Vitest, and standard collections.
