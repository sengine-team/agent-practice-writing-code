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

# Test React through accessible behavior

Drive the rendered interface as a user would and assert the result they can observe. Which query and interaction best match that behavior? Testing Library tests should expose missing semantics instead of hiding them behind selectors.

## Follow the accessible query priority

Start with `getByRole` and an accessible name. Use `getByLabelText` for form controls such as password inputs that have no implicit role. Then consider placeholder, text, display value, alt text, and title queries. Use `getByTestId` only when the interface has no meaningful semantic or visible selector.
React's [`act` reference](https://react.dev/reference/react/act) explains the rendering boundary that React testing utilities coordinate; Testing Library wraps ordinary renders and interactions in that boundary.

Choose the query by timing and cardinality. `getBy*` asserts that one element exists now. `queryBy*` checks absence without throwing. `findBy*` awaits one asynchronously appearing element. Use `waitFor` for a retrying assertion that is not naturally represented by a `findBy*` query. Testing Library publishes the full [query priority and retry table](https://testing-library.com/docs/queries/about/).

**Preferred pattern:** Call `userEvent.setup()` inside each test, render the component, await every interaction, and assert accessible output rather than component state or implementation calls.

**Gate coverage:** TypeScript checks query/interaction types, `oxlint` runs `vitest` rules, and `ast-grep` flags `*ByTestId` (`rtl-no-testid-query`), `fireEvent` (`rtl-no-fire-event`), and unawaited `user.*` calls (`rtl-no-unawaited-user-event`). Vitest runs behavior; keep focused browser and manual accessibility checks for critical paths.

**Version boundary:** This reference targets React Testing Library 16.3.3, user-event 14.6.13, and Vitest 5.1.2. user-event methods are asynchronous in this supported setup.

```tsx
// example: good
// @vitest-environment jsdom
import { createElement, useState } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { afterEach, expect, test } from "vitest";

function DelayedGreeting() {
  const [name, setName] = useState("");
  const [saved, setSaved] = useState("");
  return createElement(
    "form",
    {
      onSubmit(event) {
        event.preventDefault();
        setSaved(name);
      },
    },
    createElement("label", null, "Name", createElement("input", { value: name, onChange: (event) => {
      setName(event.currentTarget.value);
    } })),
    createElement("button", { type: "submit" }, "Save"),
    saved ? createElement("p", { role: "status" }, `Saved ${saved}`) : null,
  );
}

afterEach(cleanup);

test("awaits typing and submission before checking visible UI", async () => {
  const user = userEvent.setup();
  render(createElement(DelayedGreeting));

  await user.type(screen.getByRole("textbox", { name: "Name" }), "Ada");
  await user.click(screen.getByRole("button", { name: "Save" }));
  expect(screen.getByRole("status").textContent).toBe("Saved Ada");
});
```

## Await every user interaction

Create one user session with `userEvent.setup()`. Await `user.click`, `user.type`, `user.keyboard`, `user.tab`, `user.upload`, `user.selectOptions`, and other interaction methods. A shared session preserves held-key and pointer state across steps. Use `keyboard` for key behavior and `type` for editing a text control. The official [user-event setup guide](https://testing-library.com/docs/user-event/setup/) explains the shared input-device state.

Avoid raw `fireEvent` for ordinary interaction. It dispatches one event while user-event performs the event sequence and browser-like checks associated with the action. Use `fireEvent` only for a browser event that user-event cannot express, and state why.

## Integrate fake timers explicitly

Prefer real timers unless time itself is the behavior or real waiting makes the test slow. With fake timers, pass Vitest's advancement function as `advanceTimers` to `userEvent.setup`. Advance asynchronous timer callbacks with the corresponding async Vitest API. Before restoring real timers, flush only pending timers with `vi.runOnlyPendingTimers` or `vi.runOnlyPendingTimersAsync`, then call `vi.useRealTimers`. This follows Testing Library's [fake-timer cleanup guidance](https://testing-library.com/docs/using-fake-timers/) and user-event's [`advanceTimers` option](https://testing-library.com/docs/user-event/options/).

```ts
// example: illustrative
// reason: The application component determines which timer-driven outcome the test asserts.
import { userEvent } from "@testing-library/user-event";
import { screen } from "@testing-library/react";
import { afterEach, vi } from "vitest";

vi.useFakeTimers();
const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime });

afterEach(() => {
  vi.runOnlyPendingTimers();
  vi.useRealTimers();
});

await user.click(screen.getByRole("button", { name: "Save" }));
await vi.advanceTimersByTimeAsync(50);
```
