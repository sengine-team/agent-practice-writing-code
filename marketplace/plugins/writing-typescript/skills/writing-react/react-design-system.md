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

# Extend the shared design system before replacing it

Prefer an existing shared component when composition or a focused extension point can express the product requirement. Can it meet that need? This keeps behavior, accessibility, and visual rules consistent.

## Search the shared surface first

Inspect existing components, variants, tokens, and usage before adding UI. A local copy creates a second implementation that can drift in keyboard behavior, semantics, theme support, and fixes.

**Preferred pattern:** Compose an existing component. If the requirement is reusable, add the smallest typed extension point at the shared layer and cover it there. Build a local component only when the semantics are genuinely different.

**Gate coverage:** TypeScript checks extension-point props and lint checks ordinary source rules. Neither gate detects a duplicate design-system component or proves equivalent accessible behavior. Repository search, review, and interaction tests supply that evidence.

**Version boundary:** This guidance targets React 19 but depends on the repository's current design-system API. Read the installed package and local conventions before prescribing props or variants.

```ts
// example: good
// @vitest-environment jsdom
import { createElement, type ReactNode } from "react";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";

function Notice({ action, children }: { readonly action: ReactNode; readonly children: ReactNode }) {
  return createElement("section", { role: "status" }, children, action);
}

afterEach(cleanup);

test("a named action slot preserves the shared component semantics", () => {
  const acknowledge = vi.fn();
  render(createElement(Notice, {
    action: createElement("button", { onClick: acknowledge }, "Acknowledge"),
    children: "Deployment finished",
  }));

  fireEvent.click(screen.getByRole("button", { name: "Acknowledge" }));
  expect(screen.getByRole("status").textContent).toContain("Deployment finished");
  expect(acknowledge).toHaveBeenCalledOnce();
});
```

## Prefer explicit extension points

Good extension points preserve the component's semantic responsibility. Examples include `children`, a named icon slot, a closed variant set, and event callbacks. Avoid a large collection of booleans or raw internal-element overrides that let each caller reconstruct the component.

React's [Passing Props to a Component](https://react.dev/learn/passing-props-to-a-component) and [Passing JSX as children](https://react.dev/learn/passing-props-to-a-component#passing-jsx-as-children) document the core composition model. React 19 does not prescribe a particular design-system library.

## Keep the app as a composition root

An app package wires routes, providers, themes, ownership roots, and features. Reusable feature logic belongs in focused modules, and reusable UI belongs in the design system. Do not bury application services inside a leaf visual component or move a one-screen detail into the shared library prematurely.

## Preserve semantic and behavior contracts

An extension must retain the original component's semantic element, keyboard behavior, focus ownership, disabled behavior, and accessible name. A visual match is not enough. Test the public interaction and visible result rather than internal markup.
