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

# Define keyboard, focus, and semantic contracts

Specify how each interaction works without a pointer and where focus belongs after every transition. Can a keyboard and assistive-technology user discover, operate, and understand the same feature? Accessibility is part of component behavior, not a later annotation pass.

## Start with native HTML semantics

Use native HTML elements for their intended behavior: buttons for actions, links for navigation, labels and controls for input, headings for structure, and landmarks for page regions. Native elements supply keyboard behavior, focusability, roles, and states that custom controls must otherwise reproduce. Give every control an accessible name through visible text or an associated label. Use ARIA to add missing names, relationships, and states, not to replace correct HTML or conflict with its semantics.
React renders standard [built-in browser components](https://react.dev/reference/react-dom/components) and their accessibility semantics; prefer those elements before adding ARIA or custom keyboard code.

**Preferred pattern:** Write an interaction contract before implementing a composite widget. Name its role, accessible name, state, keyboard commands, initial focus, focus movement, dismissal behavior, and focus return target.

**Gate coverage:** `eslint.baseline.mjs` auto-enables `eslint-plugin-jsx-a11y` when installed, and the fast `oxlint` hook runs `jsx-a11y` rules (`click-events-have-key-events`, `no-static-element-interactions`, `tabindex-no-positive`, ARIA checks). Accessible Testing Library queries, keyboard walkthroughs, and assistive-technology checks still prove focus order, announcements, and complete interaction behavior.

**Version boundary:** This reference targets WCAG 2.2 and the current WAI-ARIA Authoring Practices. Product conformance requirements may demand additional platform and assistive-technology coverage.

```tsx
// example: good
// @vitest-environment jsdom
import { createElement, useRef, useState } from "react";
import { cleanup, render, screen } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { afterEach, expect, test } from "vitest";

function Disclosure() {
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  return createElement(
    "section",
    null,
    createElement("h2", null, "Account help"),
    createElement(
      "button",
      { ref: trigger, "aria-expanded": open, "aria-controls": "help-panel", onClick: () => {
        setOpen((value) => !value);
      } },
      "Show help",
    ),
    open
      ? createElement(
          "div",
          { id: "help-panel", onKeyDown: (event) => {
            if (event.key === "Escape") {
              setOpen(false);
              trigger.current?.focus();
            }
          } },
          createElement("a", { href: "/support" }, "Contact support"),
        )
      : null,
  );
}

afterEach(cleanup);

test("keyboard interaction exposes state and returns focus", async () => {
  const user = userEvent.setup();
  render(createElement(Disclosure));
  const button = screen.getByRole("button", { name: "Show help" });

  await user.tab();
  expect(document.activeElement).toBe(button);
  await user.keyboard("{Enter}");
  expect(button.getAttribute("aria-expanded")).toBe("true");
  await user.tab();
  expect(document.activeElement).toBe(screen.getByRole("link", { name: "Contact support" }));
  await user.keyboard("{Escape}");

  expect(screen.queryByRole("link", { name: "Contact support" })).toBeNull();
  expect(document.activeElement).toBe(button);
});
```

## Specify the complete keyboard behavior

Tab and Shift+Tab move through the document's sequential focus order. Enter activates links and buttons. Space activates buttons and other controls whose established pattern assigns it. Escape dismisses transient UI when that pattern supports dismissal. Composite widgets often use arrow keys internally while keeping one Tab stop. Follow the relevant [WAI-ARIA Authoring Practices pattern](https://www.w3.org/WAI/ARIA/apg/patterns/) instead of inventing key bindings.

Do not add positive `tabIndex` values to force a visual sequence. Keep DOM order meaningful and operable. WCAG 2.2 requires logical [focus order](https://www.w3.org/WAI/WCAG22/Understanding/focus-order) and keyboard-operable functionality.

## Assign focus ownership at transitions

Opening a modal moves focus inside it and keeps background content out of the focus sequence. When it closes, focus returns to the trigger or another logical target. Removing a focused item moves focus to a predictable surviving control. Route changes and validation errors need an explicit announcement and programmatic focus policy when the browser does not provide one.

Use programmatic focus only when the interaction changes context or the current focus target disappears. Do not move focus merely because content rendered. Keep focus visible and unobscured; WCAG 2.2 defines [visible focus](https://www.w3.org/WAI/WCAG22/Understanding/focus-visible) as an operability requirement.

## Test roles, names, states, keys, and focus

Assert the element's semantic role and accessible name. Exercise Tab, Enter, Space, Escape, and any pattern-specific arrow keys. Assert expanded, selected, checked, current, invalid, or busy states when users depend on them. Check where focus starts, moves, remains, and returns. A jsdom test verifies the component contract, but it does not replace a browser keyboard pass or assistive-technology testing.
