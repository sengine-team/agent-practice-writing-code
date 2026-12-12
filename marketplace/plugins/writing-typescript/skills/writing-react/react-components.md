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

# Keep component identity and ownership explicit

Preserve the same component, state owner, and rendered meaning across every render. Will this change do so? React 19 relies on purity and stable identity to render components safely.

## Keep rendering pure

A component calculates JSX from props, state, and context. It must not mutate values it did not create or perform side effects during render. React may render more than once, pause work, or discard a render. The official [purity rule](https://react.dev/reference/rules/components-and-hooks-must-be-pure) requires idempotent rendering and places side effects outside render.

**Preferred pattern:** Calculate derived values during render. Copy caller-owned collections before changing them. Put user-triggered work in event handlers and external synchronization in Effects.

**Gate coverage:** `eslint.baseline.mjs` auto-enables `eslint-plugin-react-hooks` when installed; the fast `oxlint` hook flags `react/purity`, `react/no-unstable-nested-components`, and `react/no-array-index-key`; `ast-grep` flags random/timestamp keys (`react-no-unstable-random-key`). Review and tests cover hidden module or browser side effects.

**Version boundary:** This reference targets React 19. Purity is a React programming rule, not a new React 19 API.

```ts
// example: good
// @vitest-environment jsdom
import { createElement } from "react";
import { cleanup, render } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";

function Row({ id }: { readonly id: string }) {
  return createElement("li", null, id);
}

afterEach(cleanup);

test("stable keys preserve rendered identity when rows reorder", () => {
  const list = (ids: readonly string[]) =>
    createElement("ul", null, ids.map((id) => createElement(Row, { id, key: id })));
  const view = render(list(["a", "b"]));
  const initialA = view.getByText("a");
  const initialB = view.getByText("b");

  view.rerender(list(["b", "a"]));

  expect(view.getByText("a")).toBe(initialA);
  expect(view.getByText("b")).toBe(initialB);
});
```

## Define component types outside other components

Define component types at module scope so they keep a stable identity (`react/no-unstable-nested-components` enforces this; see [Preserving and Resetting State](https://react.dev/learn/preserving-and-resetting-state)).

Keys distinguish siblings of the same type. Use stable domain identifiers. Identifiers derived during render from stable item data are also allowed. Avoid array indices for reorderable lists and never create random or otherwise unstable keys during render (enforced by `oxlint` and `ast-grep`). Change a key deliberately only when the product requirement is to reset a subtree.

## Give each state value one closest owner

Keep leaf-only state in the leaf. When two components must coordinate, move the state to their closest common parent and pass the value and events down. React calls this a single source of truth in [Sharing State Between Components](https://react.dev/learn/sharing-state-between-components). Do not move unrelated local state into a global store.

## Compose features at explicit boundaries

App packages should contain routes, providers, ownership roots, and composition. Put reusable feature behavior in focused modules and let components receive data and callbacks. Prefer children and named slots over large boolean option surfaces.

## Place error boundaries around recoverable regions

An error boundary renders fallback UI when a descendant throws while rendering. It does not catch event-handler errors, server-rendering errors, or errors thrown inside the boundary itself. Choose a boundary at the smallest product region that can recover independently. React 19 still uses class error boundaries directly; frameworks may provide a supported wrapper. See [Catching rendering errors with an error boundary](https://react.dev/reference/react/Component#catching-rendering-errors-with-an-error-boundary).
