---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    "@testing-library/react": "16.3.3"
    "@testing-library/user-event": "14.6.13"
    "@types/node": "26.6.11"
    "@types/react": "19.3.3"
    "@types/react-dom": "19.3.0"
    jsdom: "31.0.1"
    react: "19.3.1"
    react-dom: "19.3.1"
    react-router: "8.5.3"
example_proofs:
---

# Detect the React Router mode before choosing APIs

Identify the router's top-level setup before changing a route. Which mode does the application already use? React Router exposes additive Declarative, Data, and Framework modes, but their data and type-generation APIs are not interchangeable.

## Detect the mode from the application boundary

Use imports and top-level router creation as evidence. Do not infer the mode from a desired feature.

| Mode | Detection signal | Available route APIs |
| --- | --- | --- |
| Declarative | `<BrowserRouter>`, `<HashRouter>`, or another component router wraps rendered routes | Matching, links, navigation, location, and active state |
| Data | `createBrowserRouter` or another data router creates a router passed to `<RouterProvider>` | Declarative APIs plus loaders, actions, fetchers, revalidation, and pending UI |
| Framework | The React Router Vite plugin and `routes.ts` define route modules | Data APIs plus generated route types, type-safe route-module props, code splitting, and rendering strategies |

Do not recommend loaders, actions, or generated route types until the application has established Data or Framework mode. Loaders and actions work in Data and Framework mode. Generated route types described by `./+types/...` are a Framework mode facility. Do not introduce a mode migration as an incidental route edit.

React Router's official [mode guide](https://reactrouter.com/start/modes) defines these boundaries. Its [route module type-safety guide](https://reactrouter.com/how-to/route-module-type-safety) requires generated files and a type-generation step.
React's [`<Activity>` guidance](https://react.dev/reference/react/Activity) is separate from router pending state and does not establish a router mode.

**Preferred pattern:** Preserve the established mode. Put reads in loaders and writes in actions only when a data router already owns that lifecycle. Render pending state from router navigation or fetcher state instead of adding a second loading flag.

**Gate coverage:** TypeScript checks route configuration and available imports. Framework type generation checks route-module params and loader data after the generation command runs. Tests must prove navigation, pending UI, URL changes, and revalidation.

**Version boundary:** This reference targets React Router 8.5.3. Confirm the installed major and the application's mode before copying an API.

```tsx
// example: good
// @vitest-environment jsdom
import { createElement } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import {
  Link,
  MemoryRouter,
  Outlet,
  Route,
  Routes,
  useLocation,
} from "react-router";
import { afterEach, expect, test } from "vitest";

function Layout() {
  return createElement(
    "main",
    null,
    createElement(Link, { to: "/report?range=week" }, "Weekly report"),
    createElement(Outlet),
  );
}

function Report() {
  const range = new URLSearchParams(useLocation().search).get("range") ?? "day";
  return createElement("h1", null, `${range} report`);
}

afterEach(cleanup);

test("navigation renders URL-owned state", async () => {
  const user = userEvent.setup();
  render(
    createElement(
      MemoryRouter,
      { initialEntries: ["/"] },
      createElement(
        Routes,
        null,
        createElement(
          Route,
          { path: "/", Component: Layout },
          createElement(Route, {
            index: true,
            Component: () => createElement("h1", null, "Home"),
          }),
          createElement(Route, { path: "report", Component: Report }),
        ),
      ),
    ),
  );

  await user.click(screen.getByRole("link", { name: "Weekly report" }));

  expect((await screen.findByRole("heading", { name: "week report" })).textContent).toBe("week report");
});
```

## Keep route reads, writes, and pending UI together

A loader reads route data. An action handles a route mutation. Submissions revalidate loader data according to the selected mode's rules. Use `useNavigation` for navigation-wide pending UI and `useFetcher` for work that should not navigate. Keep the previous useful screen visible when a local pending affordance communicates progress more clearly.

Test the boundary a user can observe: the submitted values, disabled or busy control, pending message, resulting content, error UI, and URL. Do not test private router internals when a role, visible name, or location proves the outcome.

## Give shareable URL state to the URL

Route segments and search parameters own state that must survive reloads, browser history, bookmarks, or shared links. A component may derive controls from `useSearchParams`, but it must not keep a second unsynchronized copy. Broader ownership decisions belong to `writing-app-state`; this reference only explains the router boundary.
