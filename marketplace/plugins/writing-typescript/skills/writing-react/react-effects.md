---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    "@testing-library/react": "16.3.3"
    "@types/node": "26.6.11"
    "@types/react": "19.3.3"
    "@types/react-dom": "19.3.0"
    jsdom: "31.0.1"
    react: "19.3.1"
    react-dom: "19.3.1"
example_proofs:
---

# Reserve Effects for external synchronization

Use an Effect only to keep an external system synchronized with a rendered component. Which external system must stay synchronized with this component while it is rendered? If there is none, React 19 says the component probably does not need an Effect.

## Remove Effects that only calculate or react to events

Derive display data during render. Reset a subtree with an intentional key. Update related state in one event handler. Do not copy props into state with an Effect or use an Effect to send a request that a click caused. React's [You Might Not Need an Effect](https://react.dev/learn/you-might-not-need-an-effect) guide separates render calculations, events, and external synchronization.

**Preferred pattern:** Name the external system first. Write one setup process. When setup establishes work that must be undone, return symmetric cleanup. Include every reactive dependency, then restructure code if the resulting lifecycle is wrong.

**Gate coverage:** When the project configures `eslint-plugin-react-hooks`, `exhaustive-deps` detects missing reactive dependencies. The shared TypeScript baseline does not install that React-specific plugin. No gate can decide whether code belongs in an event handler, prove cleanup symmetry, or prevent a stale network response from winning. Review and tests cover those behaviors.

**Version boundary:** This reference targets React 19. Effects run only on the client. Development Strict Mode performs an extra setup, cleanup, and setup cycle to expose incomplete cleanup.

```ts
// example: good
// @vitest-environment jsdom
import { useEffect } from "react";
import { renderHook } from "@testing-library/react";
import { expect, test, vi } from "vitest";

function useOnlineChange(onChange: () => void): void {
  useEffect(() => {
    // Effect needed: window is an external browser system that emits changes.
    window.addEventListener("online", onChange);
    return () => {
      window.removeEventListener("online", onChange);
    };
  }, [onChange]);
}

test("cleanup removes the external subscription", () => {
  const onChange = vi.fn();
  const hook = renderHook(() => {
    useOnlineChange(onChange);
  });
  window.dispatchEvent(new Event("online"));
  hook.unmount();
  window.dispatchEvent(new Event("online"));

  expect(onChange).toHaveBeenCalledTimes(1);
});
```

## Make setup and cleanup symmetric

An Effect that subscribes must unsubscribe. One that starts a timer must clear it. One that connects must disconnect. Cleanup runs before setup repeats with changed dependencies and once after removal. Write the Effect as one independent process, not as mount and unmount phases. The official [`useEffect` reference](https://react.dev/reference/react/useEffect) defines this sequence.

```tsx
// example: illustrative
// reason: Requires a React runtime and a browser event target.
import { useEffect, useState } from "react";

export function useOnline(): boolean {
  const [online, setOnline] = useState(navigator.onLine);
  useEffect(() => {
    // Effect needed: navigator is an external browser system that emits changes.
    const update = (): void => setOnline(navigator.onLine);
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);
  return online;
}
```

## Restructure dependencies instead of suppressing them

Every prop, state value, and function declared in the component is reactive. If the Effect reads it, list it. To remove a dependency, change the code so the value is no longer reactive or no longer read. Split unrelated processes, move event work to events, and create Effect-only objects inside setup. Never disable the dependency rule. See [Removing Effect Dependencies](https://react.dev/learn/removing-effect-dependencies).

## Prevent stale asynchronous results

When an Effect starts asynchronous work, cleanup must invalidate or cancel obsolete work. Prefer a framework or cache that owns data loading. For direct requests, use an `AbortController` where the API supports it and still guard result ownership when cancellation is not definitive. Cleanup must ensure an earlier request cannot overwrite newer state.
