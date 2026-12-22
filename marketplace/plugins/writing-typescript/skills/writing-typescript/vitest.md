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

# Make every Vitest test restore what it changes

Vitest 5 tests stay independent when each test owns its mocks, timers, and cleanup. Detect the installed major before copying APIs from another version.

Which test creates and restores each shared-state change?

## Detect the installed major first

Vitest's official [5.1 announcement](https://vitest.dev/blog/vitest-5-1) identifies the current stable major. Vitest 5.1.2 was the stable package tested on 2026-12-02; typed test code retains the approved TypeScript 5.5+ minimum.

**Preferred pattern:** Read the lockfile and installed package version before changing configuration, mocks, or browser APIs. Review the matching migration guide when the installed major differs.

**Gate coverage:** The package manager and lockfile establish the installed version. `tsc` checks test types, while the scoped Vitest run establishes behavior.

**Version boundary:** This reference targets Vitest 5 and was tested with 5.1.2. Do not infer Vitest 5 behavior from Jest or an older Vitest major. Vitest 5 requires Node.js 22.12+ and Vite 6.4+, and its `clearMocks` option now defaults to `true`, so call history is cleared before every test.

## Hoist values used by module factories

`vi.mock()` is hoisted before imports. Values referenced by its factory must come from `vi.hoisted()`, according to the official [`vi` API](https://vitest.dev/api/vi).

```ts
// example: illustrative
// reason: The mocked module path must exist in the consuming project, so this pattern cannot execute in the standalone documentation harness.
import { vi } from "vitest";

const mocks = vi.hoisted(() => ({ readConfig: vi.fn() }));

vi.mock("./config.js", () => ({ readConfig: mocks.readConfig }));
```

**Preferred pattern:** Import `vi` directly from `vitest`. Create factory inputs in `vi.hoisted()`. Keep module mocks in test files and use literal import paths.

**Gate coverage:** Static analysis checks imports and callback types. The scoped Vitest run proves the transformed, hoisted module graph.

**Version boundary:** `vi.mock()` and `vi.hoisted()` depend on Vitest's module runner. Vitest 5.1 documents that they are not hoisted when that runner is disabled.

## Reset behavior deliberately and restore originals

Clearing calls, resetting implementations, restoring spies, and resetting the module cache are different operations. The [`vi` API](https://vitest.dev/api/vi) defines `vi.resetAllMocks()` as resetting spy history and implementations, while `vi.restoreAllMocks()` restores originals created through `vi.spyOn()`.

```ts
// example: good
import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => {
  void vi.useRealTimers();
  void vi.resetAllMocks();
  void vi.restoreAllMocks();
});

describe("delayed value", () => {
  it("settles after owned time advances", async () => {
    vi.useFakeTimers();
    const result = new Promise<string>((resolve) => {
      setTimeout(() => {
        resolve("ready");
      }, 10);
    });

    await vi.advanceTimersByTimeAsync(10);

    await expect(result).resolves.toBe("ready");
  });
});
```

**Preferred pattern:** Use `afterEach` for unconditional cleanup. Choose clear, reset, restore, or `vi.resetModules()` for the exact state that must change. Await asynchronous timer advancement, then return to real timers.

**Gate coverage:** `eslint.baseline.mjs` auto-enables `@vitest/eslint-plugin` when installed and the fast `oxlint` hook runs `vitest` correctness rules (`no-focused-tests`, `no-disabled-tests`, `no-conditional-expect`, `hoisted-apis-on-top`). Only the Vitest run observes mock state, timer scheduling, teardown, and open handles; type-check and lint remain separate required gates.

**Version boundary:** These reset and fake-timer semantics are from Vitest 5.1.2. Vitest 5 also fakes `Temporal` with `Date` when `Temporal` exists. Recheck the official API when upgrading the major.
