---
example_toolchain:
  node: "24.19.0"
  typescript: "6.0.3"
  eslint: "10.8.1"
  typescript_eslint: "8.67.0"
  test_runner: "vitest@4.1.11"
  dependencies:
example_proofs:
---

# Make every Vitest test restore what it changes

Vitest 4 tests stay independent when each test owns its mocks, timers, and cleanup. Detect the installed major before copying APIs from another version.

Which test creates and restores each shared-state change?

## Detect the installed major first

Vitest's official [4.1 announcement](https://vitest.dev/blog/vitest-4-1.html) identifies the current stable major. Vitest 4.1.11 was the stable package tested on 2026-08-21; typed test code retains the approved TypeScript 5.5+ minimum.

**Preferred pattern:** Read the lockfile and installed package version before changing configuration, mocks, or browser APIs. Review the matching migration guide when the installed major differs.

**Gate coverage:** The package manager and lockfile establish the installed version. `tsc` checks test types, while the scoped Vitest run establishes behavior.

**Version boundary:** This reference targets Vitest 4 and was tested with 4.1.11. Do not infer Vitest 4 behavior from Jest or an older Vitest major.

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

**Version boundary:** `vi.mock()` and `vi.hoisted()` depend on Vitest's module runner. Vitest 4.1 documents different behavior when that runner is disabled.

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

**Gate coverage:** Only the Vitest run observes mock state, timer scheduling, teardown, and open handles. Type-check and lint remain separate required gates.

**Version boundary:** These reset and fake-timer semantics are from Vitest 4.1.11. Recheck the official API when upgrading the major.
