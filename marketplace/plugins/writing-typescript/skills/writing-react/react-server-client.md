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

# Keep server and client environments explicit

Make each component's execution environment explicit, along with the APIs, data, and interactions valid there. Where does this component execute, and which APIs, data, and interactions are valid in that environment? React 19 spans server rendering, hydration, Server Components, and interactive client components, but frameworks define the build boundary.

## Separate environment-specific APIs

Browser globals, event handlers, state, and Effects belong on the client. Database drivers, private credentials, and server-only modules must stay on the server. Do not hide a mixed boundary behind `typeof window` during render. Move environment-specific work to an explicit module or framework boundary.

**Preferred pattern:** Render stable data and markup on the server. Pass serializable public data across the boundary. Add the smallest client component around interaction, and keep server-only capabilities out of its import graph.

**Gate coverage:** TypeScript checks per-project types, and `ast-grep` flags render-time `typeof window` branching (`react-no-typeof-window-in-render`) and legacy `ReactDOM.render`/`hydrate` (`react-no-legacy-reactdom-render`). Framework builds and hydration tests must still prove serializability, secret safety, and matching server/client output.

**Version boundary:** This reference targets React 19. Server Components and the `"use client"` directive require a supporting framework or bundler; they are not a plain React DOM mode switch.

```ts
// example: good
// @vitest-environment jsdom
import { act, createElement } from "react";
import { hydrateRoot, type Root } from "react-dom/client";
import { renderToString } from "react-dom/server";
import { expect, test } from "vitest";

function Greeting({ name }: { readonly name: string }) {
  return createElement("h1", null, `Hello, ${name}`);
}

test("matching server markup hydrates as the same client tree", async () => {
  const app = createElement(Greeting, { name: "Ada" });
  document.body.innerHTML = `<main>${renderToString(app)}</main>`;
  const container = document.querySelector("main");
  if (container === null) throw new Error("missing hydration container");

  let root: Root | undefined;
  const recoverableErrors: unknown[] = [];
  await act(async () => {
    root = hydrateRoot(container, app, {
      onRecoverableError(error) {
        recoverableErrors.push(error);
      },
    });
    await Promise.resolve();
  });
  if (root === undefined) throw new Error("hydration did not create a root");
  const hydratedRoot = root;

  expect(container.textContent).toBe("Hello, Ada");
  expect(recoverableErrors).toEqual([]);
  act(() => {
    hydratedRoot.unmount();
  });
});
```

## Hydrate matching markup

`hydrateRoot` attaches React to HTML already produced on the server. The initial client render must match the server output. Time, randomness, locale differences, invalid nesting, changing external data, and render-time server/client branches can cause hydration mismatches. Pass the server snapshot to the client or defer browser-only synchronization until after hydration. See [`hydrateRoot`](https://react.dev/reference/react-dom/client/hydrateRoot) and the [React 19 hydration diagnostics](https://react.dev/blog/2024/12/05/react-19#diffs-for-hydration-errors).

## Put Suspense boundaries around coherent loading regions

Suspense shows a fallback when supported work suspends, including lazy component code, `use` with a Promise, framework data sources, and streaming server HTML. It does not detect data fetched in an Effect. Place a boundary where the fallback is meaningful and avoid hiding already visible content for routine refreshes. The official [`Suspense` reference](https://react.dev/reference/react/Suspense) lists the supported activation paths.

## Use Server Components only through framework boundaries

Server Components may be async and may render client components. Client Components opt into their client module graph with `"use client"`; the directive does not mean they render only in the browser. Values passed from server to client must be serializable. Keep secrets and non-serializable capabilities behind server functions. See the React 19 [Server Components reference](https://react.dev/reference/rsc/server-components) and [`use client`](https://react.dev/reference/rsc/use-client).

## Choose the correct rendering API

Use `react-dom/client` for browser roots and hydration. Use `react-dom/server` or a framework's streaming renderer on the server. React 19 removed legacy `render` and `hydrate`; use `createRoot` and `hydrateRoot`. Streaming APIs integrate with Suspense more fully than `renderToString`, whose Suspense support is limited.
