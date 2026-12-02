---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    "@testing-library/react": "16.3.3"
example_proofs:
---

# Make each test own what it changes

Make cleanup ownership visible where the test acquires its timer, listener, mock, process, file, or environment change.

Which test creates the timer, listener, mock, process, file, or environment change?

## Restore global state after every test

A test that changes shared state can make later tests depend on execution order. Node's [test runner mocking guide](https://nodejs.org/api/test.html#mocking) restores a mock through its mock context. It can also restore all mocks after a test.

| Version | Boundary |
| --- | --- |
| TypeScript 5.5+ | Supported minimum for typed test code. |
| Node 20+ | The built-in test runner is stable; individual mocking APIs have their own histories. |
| Node 26.14.0 | Example runtime. |

**Preferred pattern:** Register cleanup immediately after acquisition. Restore patched functions, environment variables, fake timers, event listeners, temporary files, servers, and workers. Prefer setup for each test over shared mutable fixtures.

**Gate coverage:** Types and lint cannot prove restoration. Run the scoped tests with randomized or reversed order when the runner supports it, and check for open handles.

**Version boundary:** Confirm each runner cleanup API against its installed version. The ownership rule does not depend on a particular runner.

```ts
// example: good
export const withTemporaryValue = async <T>(
  set: (value: string | undefined) => void,
  run: () => Promise<T>,
): Promise<T> => {
  set("test");
  try {
    return await run();
  } finally {
    set(undefined);
  }
};
```

## Advance fake timers without abandoning promises

Fake timers change scheduling behavior. Advancing the clock without awaiting asynchronous work can leave callbacks running after the assertion or cleanup.

**Preferred pattern:** Install fake timers inside one test. Await the runner's asynchronous clock advancement, settle the operation, then restore real timers in cleanup. Do not mix fake and real time within one assertion path.

**Gate coverage:** Only the test runner observes scheduling and teardown. `tsc` can check callback types but cannot establish test isolation.

**Version boundary:** Timer APIs are runner-specific. Read the installed runner's documentation before using asynchronous advancement or automatic restoration.

## Test behavior at owned boundaries

Test public outcomes, visible side effects, and failure behavior. Avoid replacing the unit's logic with mocks. Mock only boundaries the test owns and can restore.

**Preferred pattern:** Keep the smallest real dependency graph that proves the behavior. Use deterministic inputs. Use explicit time, randomness, filesystem, or network adapters when those resources matter.

**Gate coverage:** Scoped tests establish behavior. Typed ESLint and `tsc` must still run separately because passing tests cover only executed paths.

**Version boundary:** This guidance applies throughout TypeScript 5.5+. Runner-specific helpers belong in that runner's reference.
