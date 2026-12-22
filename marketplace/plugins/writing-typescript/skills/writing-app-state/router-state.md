---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
example_proofs:
---

# Put shareable navigation state in the URL

URL ownership makes a view restorable, linkable, and consistent with browser navigation. Put filters, pagination, tabs, and selected resource identifiers in the URL when another person should be able to open the same view.

Keep transient visual details in the nearest component.

## Detect the router mode first

Declarative mode supplies navigation and URL APIs, but it does not supply route loaders or actions. Data or Framework mode adds loaders, actions, revalidation, `useNavigation`, and `useFetcher`.

Inspect router creation and installed package metadata before recommending those APIs. See React Router's official [mode guide](https://reactrouter.com/start/modes), [state-management explanation](https://reactrouter.com/explanation/state-management), and [race-condition explanation](https://reactrouter.com/explanation/race-conditions).

Read URL values with `URLSearchParams`. Parse and validate them at the route boundary. Serialize one canonical representation.

Do not mirror the parsed result into component state and synchronize it with an effect.

## Match pending state to the operation

Use `useNavigation` for global pending UI caused by navigation or a route submission. Use `useFetcher` for local pending UI that loads or mutates data without navigation.

A fetcher's state belongs to that fetcher. Do not turn every local operation into a global spinner.

A loader reads URL and route parameters. An action handles a route mutation. Revalidation refreshes loader data after an action or an explicit stale-data decision.

Keep these boundaries in the router. Do not add a parallel component fetch for the same record.

React Router cancels superseded client requests and ignores stale response commits. Client cancellation is not a transaction boundary.

A server may still finish an already-started request. Destructive actions still need server-side authorization and idempotency.

```ts
// example: good
import { expect, test } from "vitest";

class LatestSearch {
  #request = 0;
  #controller: AbortController | undefined;
  value: string | undefined;

  async run(load: (signal: AbortSignal) => Promise<string>): Promise<void> {
    const request = ++this.#request;
    this.#controller?.abort();
    this.#controller = new AbortController();
    const signal = this.#controller.signal;
    const value = await load(signal);
    if (request === this.#request && !signal.aborted) this.value = value;
  }
}

test("a stale response cannot replace the latest navigation result", async () => {
  const search = new LatestSearch();
  let oldSignal: AbortSignal | undefined;
  const old = search.run((signal) => new Promise((resolve) => {
    oldSignal = signal;
    signal.addEventListener("abort", () => {
      resolve("old");
    });
  }));
  await search.run(() => Promise.resolve("new"));
  await old;
  expect(oldSignal?.aborted).toBe(true);
  expect(search.value).toBe("new");
});
```

**Preferred pattern:** Give the URL one canonical schema. Use router navigation state for route transitions and fetcher state for isolated work. Use loader revalidation for router-owned server data.

**Gate coverage:** TypeScript checks parsed route contracts and loader/action results. Application tests must cover back/forward restoration, canonical serialization, and local versus global pending UI. Document proof: the executable example proves that superseding work aborts its signal and that its stale result cannot commit.

**Version boundary:** React Router APIs differ by mode and installed major. Confirm both before prescribing loaders, actions, fetchers, or generated route types. The pure race proof above uses only the pinned TypeScript and Vitest toolchain.
