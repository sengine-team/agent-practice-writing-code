---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    "@tanstack/eslint-plugin-query": "5.108.4"
    "@tanstack/query-core": "5.108.4"
    "@tanstack/react-query": "5.108.4"
    "@types/node": "26.6.11"
    "@types/react": "19.3.3"
    react: "19.3.1"
example_proofs:
  copied-query-cache:
    file: "copied-query-cache.test.ts"
    test: "copied client-store data follows the Query cache"
---

# Keep server data in one TanStack Query v5 cache

TanStack Query v5 owns cached server records and remote status. Components and client stores consume that cache instead of copying it. Treat the Query cache as the authoritative system for those values.

## Confirm v5 before choosing syntax

Read the nearest installed `@tanstack/react-query` package metadata or lockfile before choosing syntax. This reference was tested with TanStack Query v5.108.4 and TypeScript 6.0.3 on 2026-12-02. This skill family's approved TypeScript floor is 5.5, but TanStack Query follows a rolling support window. Check the installed package metadata and the official [TypeScript guide](https://tanstack.com/query/v5/docs/framework/react/typescript) before combining an older compiler with a current v5 release.

**Migration warning:** v5 hooks and filter-bearing client methods use one options object. Do not copy v3/v4 positional examples such as `useQuery(key, queryFn)` or `invalidateQueries(key, filters)`. Cache accessors and writers still take a query key as a positional argument, including `getQueryData(queryKey)` and `setQueryData(queryKey, value)`. Follow the official [v5 migration guide](https://tanstack.com/query/v5/docs/framework/react/guides/migrating-to-v5) when converting existing calls.

## Make keys complete and reusable

A query key is a top-level array. Every value used by the query function that can change its result belongs in the key. Keep every key JSON-serializable and unique to the returned data. Array order matters; object property order does not. These rules come from the official [query-key guide](https://tanstack.com/query/v5/docs/framework/react/guides/query-keys).

Use typed key and option factories when the same query appears in hooks, prefetching, cache reads, invalidation, or mutation callbacks. `queryOptions` preserves the relationship between `queryKey` and `queryFn`. `mutationOptions` gives mutations the same reusable object shape.

```ts
// example: good
import { QueryClient, mutationOptions, queryOptions } from "@tanstack/react-query";
import { expect, test } from "vitest";

interface Project {
  readonly id: string;
  readonly name: string;
}

const projects = {
  all: () => ["projects"] as const,
  detail: (id: string) => ["projects", "detail", { id }] as const,
};

const projectOptions = (id: string) =>
  queryOptions({
    queryKey: projects.detail(id),
    queryFn: (): Promise<Project> => Promise.resolve({ id, name: "Initial" }),
  });

const renameProjectOptions = () =>
  mutationOptions({
    mutationKey: ["projects", "rename"] as const,
    mutationFn: (project: Project): Promise<Project> => Promise.resolve(project),
  });

test("an option factory keeps the cache read typed", async () => {
  const queryClient = new QueryClient();
  const options = projectOptions("p1");
  await queryClient.query(options);

  const project = queryClient.getQueryData(options.queryKey);
  expect(project?.name).toBe("Initial");
  expect(renameProjectOptions().mutationKey).toEqual(["projects", "rename"]);
});
```

**Preferred pattern:** Define a small hierarchy of readonly key factories. Build `queryOptions` and `mutationOptions` factories from it. Pass complete option objects to hooks and filter-bearing `QueryClient` methods. Pass the factory's key to positional cache accessors and writers.

**Gate coverage:** TypeScript checks factory inputs and inferred cache data. The Query ESLint plugin checks key dependencies and option construction, and `ast-grep` flags unfiltered `invalidateQueries()`, v3/v4 positional `useQuery(key, fn)`, `useEffect` copies of `query.data`, and exported module-level `new QueryClient()`. Runtime tests prove cache separation, rollback, and race safety.

**Version boundary:** `queryOptions`, `mutationOptions`, `queryClient.query`, and the hook object syntax shown here target v5.108.4. From v5.108, `fetchQuery`, `prefetchQuery`, and `ensureQueryData` are deprecated in favor of `queryClient.query(options)`, and `@typescript-eslint/no-deprecated` reports them. Older positional hook and filter overloads are not valid v5 examples. Cache accessors and writers retain their documented positional key argument.

## Update the narrowest affected cache

Use targeted invalidation. A prefix such as `projects.all()` deliberately matches its descendants. A detail key or `exact: true` narrows the match. Avoid an unfiltered `invalidateQueries()` unless every query is known to be stale.

When a mutation response contains the authoritative new record, write it immutably with `setQueryData`. Invalidate related aggregates that the response cannot reconstruct. Return or `await queryClient.invalidateQueries(...)` from the mutation callback when pending UI must remain pending until fresh data is visible. The official [invalidation guide](https://tanstack.com/query/v5/docs/framework/react/guides/invalidations-from-mutations) states that the mutation remains pending until that returned promise settles. The [mutation-response guide](https://tanstack.com/query/v5/docs/framework/react/guides/updates-from-mutation-responses) documents immutable response updates.

```ts
// example: good
import { QueryClient } from "@tanstack/query-core";
import { expect, test } from "vitest";

interface Project {
  readonly id: string;
  readonly name: string;
}

const detailKey = (id: string) => ["projects", "detail", { id }] as const;

test("a mutation response updates only its detail record", async () => {
  const queryClient = new QueryClient();
  queryClient.setQueryData<Project>(detailKey("p1"), { id: "p1", name: "Old" });
  queryClient.setQueryData<Project>(detailKey("p2"), { id: "p2", name: "Other" });

  const response: Project = { id: "p1", name: "Renamed" };
  queryClient.setQueryData(detailKey(response.id), response);
  await queryClient.invalidateQueries({ queryKey: ["projects", "list"] });

  expect(queryClient.getQueryData<Project>(detailKey("p1"))?.name).toBe("Renamed");
  expect(queryClient.getQueryData<Project>(detailKey("p2"))?.name).toBe("Other");
});
```

Optimistic updates need the same ownership discipline. Cancel relevant reads and snapshot the previous value. Write an immutable optimistic value, roll it back on error, then invalidate after settlement. Add a race test that proves a late request cannot overwrite the intended result.

## Do not create a duplicate cache

Copying Query data into Zustand, component state, or another client store creates two caches with separate freshness and error rules. For example, `setProjects(query.data)` captures one array. A later refetch updates the Query cache but leaves that copied array stale. The UI can then show different names, depending on which owner it reads.

```ts
// example: bad-behavior
// example-id: copied-query-cache
// expect-proof: copied-query-cache
import { QueryClient } from "@tanstack/query-core";

interface Project {
  readonly id: string;
  readonly name: string;
}

export const queryClient = new QueryClient();
export const projectKey = ["projects", "detail", { id: "p1" }] as const;

queryClient.setQueryData<Project>(projectKey, { id: "p1", name: "Old" });
export const copiedClientStore = queryClient.getQueryData<Project>(projectKey);
queryClient.setQueryData<Project>(projectKey, { id: "p1", name: "Renamed" });
```

Keep server records in Query. Put only client-owned state such as a selected project ID in a client store, and derive the selected record from the Query cache. If a migration temporarily has two owners, name the authoritative owner, the synchronization boundary, and the removal condition.

## Keep QueryClient ownership stable and request-scoped

In a browser application, create one stable QueryClient for the provider lifecycle. Do not construct it during every component render. The `@tanstack/query/stable-query-client` rule detects this error.

On an SSR server, create one QueryClient per request or use a framework cache that is explicitly request-scoped. Never use a module-level server singleton. It can mix cached records between users. Dehydrate that request's cache and hydrate it on the matching client. Configure a nonzero `staleTime` when an immediate client refetch would duplicate the server fetch. The official [SSR guide](https://tanstack.com/query/v5/docs/framework/react/guides/ssr) and [advanced SSR guide](https://tanstack.com/query/v5/docs/framework/react/guides/advanced-ssr) describe these boundaries.

## Enable the official strict ESLint preset

Use the official [Query v5 ESLint plugin](https://tanstack.com/query/v5/docs/eslint/eslint-plugin-query) and its flat `flat/recommended-strict` preset when the installed versions support the repository's ESLint major. The preset covers these rules in v5.101.4:

- `@tanstack/query/exhaustive-deps`
- `@tanstack/query/no-rest-destructuring`
- `@tanstack/query/stable-query-client`
- `@tanstack/query/no-unstable-deps`
- `@tanstack/query/infinite-query-property-order`
- `@tanstack/query/no-void-query-fn`
- `@tanstack/query/mutation-property-order`
- `@tanstack/query/prefer-query-options`

Treat lint as structural evidence, not runtime evidence. Test mutation pending behavior, rollback, invalidation scope, request isolation, and stale-response races at runtime.
