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

# Use Hooks to share stateful logic, not hidden state

Use a Hook only when it makes the logic's inputs and lifetime clearer than a plain function or component. Does this logic meet that condition? React 19 custom Hooks reuse stateful logic while each call retains independent state.

## Follow the Rules of Hooks

Call Hooks only at the top level of a function component or custom Hook. Do not call them in conditions, loops, event handlers, nested functions, or ordinary functions. Stable call order lets React associate each Hook call with its state. Configure `eslint-plugin-react-hooks` to enforce the official [Rules of Hooks](https://react.dev/reference/rules/rules-of-hooks); the shared TypeScript baseline does not install that React-specific plugin.

**Preferred pattern:** Use a plain function for a pure calculation. Extract a custom Hook when multiple components need the same stateful lifecycle. Name it with `use`, expose a small domain-shaped result, and keep the state owner visible.

**Gate coverage:** When the project configures `eslint-plugin-react-hooks`, its rules catch conditional calls and many dependency errors. TypeScript checks the public return type. Neither gate proves that a custom Hook has a useful boundary or that shared state belongs there.

**Version boundary:** This reference targets React 19. The `use` API may be called conditionally, but only inside a component or Hook and never inside `try`/`catch`. Do not generalize that exception to other Hooks.

```ts
// example: good
// @vitest-environment jsdom
import { useCallback } from "react";
import { renderHook } from "@testing-library/react";
import { expect, test, vi } from "vitest";

function useSelection(onSelect: (id: string) => void) {
  return useCallback((id: string) => {
    onSelect(id);
  }, [onSelect]);
}

test("a documented stable callback keeps its identity", () => {
  const onSelect = vi.fn<(id: string) => void>();
  const hook = renderHook(() => useSelection(onSelect));
  const first = hook.result.current;

  hook.rerender();
  hook.result.current("row-a");

  expect(hook.result.current).toBe(first);
  expect(onSelect).toHaveBeenCalledWith("row-a");
});
```

## Treat dependency lists as descriptions

An Effect, memo, or callback dependency list describes every reactive value its calculation reads. It is not a scheduling wish list. Restructure the code when a dependency causes unwanted work: move constants outside the component, move event-specific work into its event, split independent synchronization, or create short-lived objects inside the Effect. Never suppress `exhaustive-deps`. React's [dependency-removal guide](https://react.dev/learn/removing-effect-dependencies) explains how to prove a value is not reactive.

## Do not promise stable identity accidentally

State setters and ref objects have stable identity. A function returned from a custom Hook does not become stable merely because callers want it to be. Use `useCallback` only when stable identity is part of the Hook's contract or a measured render optimization requires it. Document that contract so consumers may safely use the function as a dependency.

## Keep custom Hooks focused on one process

A custom Hook can hide mechanics, but it must not hide ownership. Accept the inputs that control its process and return the values and actions a component needs. Do not turn every helper into a Hook or combine unrelated subscriptions because they happen on the same screen. The official [Reusing Logic with Custom Hooks](https://react.dev/learn/reusing-logic-with-custom-hooks) guide recommends that each Hook represent a concrete high-level use case.
