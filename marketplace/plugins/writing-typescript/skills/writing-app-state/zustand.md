---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    zustand: "5.1.0"
example_proofs:
---

# Keep Zustand stores narrow and client-owned

Zustand 5 can preserve an existing shared client-state owner without forcing a repository-wide migration. First determine whether the value truly needs shared client ownership or already has a more specific owner.

## Require evidence before adding a store

An installed Zustand dependency is not evidence for a new store. Before adding one, record:

- which consumers need the value;
- who writes it;
- why local state cannot own a leaf interaction;
- why URL state cannot own a bookmarkable navigation or filter value;
- why TanStack Query cannot own a server record or remote status; and
- why XState cannot own workflow transitions.

Do not force existing Zustand stores into a broad migration without a scoped benefit and rollback plan. Keep their current public selectors stable while moving one misclassified value at a time. Never copy Query data into Zustand to make access look uniform.

## Subscribe through narrow selectors

Select the smallest value a component needs. Calling a store hook without a selector subscribes the component to every state change. A narrow selector, such as `state => state.profile.name`, limits updates to changes in that selected result.

Zustand compares selector output with `Object.is`. A selector that creates a new array or object therefore changes on every store notification. Use separate primitive selectors first. Use `useShallow` only when the returned collection is shallowly comparable and nested identity is already stable. A shallow comparison does not detect mutation within the same nested object. It also does not make an expensive selector cheap. See the official [selector guide](https://zustand.docs.pmnd.rs/learn/guides/prevent-rerenders-with-use-shallow) and [`useShallow` reference](https://zustand.docs.pmnd.rs/reference/hooks/use-shallow).

## Copy every changed nested level

Treat stored objects and arrays as immutable. Zustand's `set` merges at only one level. It does not recursively merge nested objects. Copy each changed nested level, or replace that whole branch intentionally. Passing `true` as the replace flag replaces the complete store and can remove actions.

```ts
// example: good
import { createStore } from "zustand/vanilla";
import { expect, test } from "vitest";

interface PreferencesStore {
  profile: {
    readonly name: string;
    readonly preferences: { readonly contrast: "normal" | "high" };
  };
  rename: (name: string) => void;
}

const store = createStore<PreferencesStore>()((set) => ({
  profile: {
    name: "Ada",
    preferences: { contrast: "high" },
  },
  rename: (name) => {
    set((state) => ({
      profile: { ...state.profile, name },
    }));
  },
}));

test("an immutable nested update preserves its sibling branch", () => {
  const previousPreferences = store.getState().profile.preferences;
  store.getState().rename("Grace");

  expect(store.getState().profile).toEqual({
    name: "Grace",
    preferences: { contrast: "high" },
  });
  expect(store.getState().profile.preferences).toBe(previousPreferences);
});
```

**Preferred pattern:** Keep actions beside client-owned state. Read with narrow selectors. Return stable primitives where possible. Copy every changed nested level during an immutable nested update.

**Gate coverage:** TypeScript checks action inputs and selector results, and `ast-grep` flags whole-store subscriptions (`use*Store()`), un-memoized object-literal selectors, `replace=true` calls, and module-level `export const ... = createStore(...)`. Runtime tests prove nested sibling preservation, replacement behavior, selector notification boundaries, and request isolation.

**Version boundary:** This example targets stable Zustand 5.1.0. Inspect the nearest installed package metadata before choosing APIs. The official [immutable update guide](https://zustand.docs.pmnd.rs/learn/guides/immutable-state-and-merging) defines the one-level merge behavior used here.

## Create one store per SSR request

Do not put a mutable Zustand store in server module scope. A server handles requests concurrently, so a module singleton can share one user's state with another. Create a vanilla store per request. Initialize the matching client store with the same data, and provide it through context at the client boundary. React Server Components must not read from or write to the store.

```ts
// example: good
import { createStore } from "zustand/vanilla";
import { expect, test } from "vitest";

interface RequestState {
  viewerId: string;
}

const createRequestStore = (viewerId: string) =>
  createStore<RequestState>()(() => ({ viewerId }));

test("each request receives an isolated store", () => {
  const first = createRequestStore("viewer-a");
  const second = createRequestStore("viewer-b");

  first.setState({ viewerId: "viewer-a-updated" });
  expect(first.getState().viewerId).toBe("viewer-a-updated");
  expect(second.getState().viewerId).toBe("viewer-b");
});
```

The official [server-rendering guide](https://zustand.docs.pmnd.rs/learn/guides/nextjs) requires a per-request store and matching hydration data. Framework details differ, but request isolation does not.

## Prove replacement and selector boundaries

Test the store operations that TypeScript cannot prove. A replacement must remove omitted state intentionally. A narrow selector must remain silent for unrelated updates and notify for a selected-value change.

```ts
// example: good
import { subscribeWithSelector } from "zustand/middleware";
import { createStore } from "zustand/vanilla";
import { expect, test, vi } from "vitest";

test("replacement removes omitted state", () => {
  const store = createStore<{ count: number; label?: string }>()(() => ({
    count: 1,
    label: "draft",
  }));

  store.setState({ count: 2 }, true);
  expect(store.getState()).toEqual({ count: 2 });
});

test("a narrow selector notifies only when its output changes", () => {
  const store = createStore(
    subscribeWithSelector(() => ({ count: 1, label: "draft" })),
  );
  const notifications = vi.fn();
  const unsubscribe = store.subscribe((state) => state.count, notifications);

  store.setState({ label: "ready" });
  expect(notifications).not.toHaveBeenCalled();
  store.setState({ count: 2 });
  expect(notifications).toHaveBeenCalledOnce();
  unsubscribe();
});
```
