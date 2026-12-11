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
  unowned-rejection:
    file: "unowned-rejection.test.ts"
    test: "observes the rejected background operation"
  ignored-cancellation:
    file: "ignored-cancellation.test.ts"
    test: "stops work after cancellation"
  ignored-timeout:
    file: "ignored-timeout.test.ts"
    test: "cancels a hanging call"
  unbounded-concurrency:
    file: "unbounded-concurrency.test.ts"
    test: "keeps peak active calls within the limit"
---

# Give every asynchronous operation an owner

Who awaits completion, handles rejection, and stops the work when its result is no longer needed? Promise ownership must be explicit at every boundary.

## Promise ownership includes rejection and lifetime

A floating promise can reject out of sequence or after its caller has finished. The [typescript-eslint `no-floating-promises` rule](https://typescript-eslint.io/rules/no-floating-promises/) detects many unhandled statements and warns that `void` does not change runtime behavior.

**Preferred pattern:** Return or await the promise. For deliberate background work, create a named owner that attaches rejection handling and controls shutdown.

**Gate coverage:** Typed ESLint catches apparent floating promises. It cannot prove that a `.catch` policy is correct or that a long-lived owner shuts down, so tests cover those decisions.

**Version boundary:** Promise behavior is stable throughout TypeScript 5.5+; lint behavior depends on the installed typescript-eslint configuration.

```ts
// example: bad-behavior
// example-id: unowned-rejection
// expect-proof: unowned-rejection
export const start = (work: () => Promise<void>): void => {
  void work();
};
```

## Async-to-void callbacks hide completion

TypeScript permits a value-returning function where a `void` callback is expected. An async callback therefore fits some synchronous APIs even though the API does not await it. The [typescript-eslint `no-misused-promises` rule](https://typescript-eslint.io/rules/no-misused-promises/) detects these positions.

**Preferred pattern:** Keep the callback synchronous and call an owned async function, or change the API contract to return and await `Promise<void>`.

**Gate coverage:** Typed lint covers configured async-to-void sites. Tests still prove sequencing and rejection behavior.

**Version boundary:** The assignability rule applies throughout the supported TypeScript 5.5+ range.

## Cancellation must reach the operation

An `AbortSignal` is useful only when code observes it and releases resources. Node documents signal-based cancellation for event waits in [`events.on`](https://nodejs.org/api/events.html#eventsonemitter-eventname-options).

**Preferred pattern:** Accept a signal at the owning boundary, check it before work, pass it to cancellable APIs, and clean up listeners in `finally`.

**Gate coverage:** Types can require a signal parameter but cannot prove that the implementation responds to it. A behavior test must cancel during work.

**Version boundary:** Confirm signal support for each Node API against the package's minimum Node version.

```ts
// example: bad-behavior
// example-id: ignored-cancellation
// expect-proof: ignored-cancellation
export async function delayedValue(signal: AbortSignal): Promise<number> {
  await new Promise((resolve) => setTimeout(resolve, 20));
  return signal.aborted ? 42 : 42;
}
```

```ts
// example: illustrative
// reason: The surrounding callback API and its error-reporting owner determine the correct adapter.
declare const register: (callback: () => void) => void;
declare const save: () => Promise<void>;
register(() => {
  void save().catch((error: unknown) => console.error(error));
});
```

## Decide what cancellation promises the caller

The [cancellation proof](proofs/ignored-cancellation.test.ts) starts a delayed read, aborts it before the timer fires, and expects rejection. Returning 42 after the abort breaks that contract even if the view ignores the result. For a delay owned by this caller, pass its signal to a cancellable timer and return the resulting promise. The caller now has a rejection to handle, and cancelling also releases the pending wait.

If two views share one read, decide who owns its lifetime before wiring either view's signal to the transport. When closing one view should leave the other waiting, let the shared owner control cancellation. Test the distinction with two subscribers and a deferred response. Close the first view, resolve the read, and check that the second view receives the value and the first receives no update.

## Protect a check and its write across awaits

Each `await` yields control, even for an already fulfilled promise. If two callers can both observe the last available slot before either reserves it, reserve it synchronously before awaiting. For shared storage, put the check and write in one conditional update at the store.

## Bound outbound calls and waiting work

Pass a per-call deadline to the transport. Start it after admission so waiting for a slot does not consume the transport budget. Combine it with an owner's signal using `AbortSignal.any` when both can cancel the call. Limit the waiting queue as well as active calls, and define what the caller sees when the queue is full.

```ts
// example: bad-behavior
// example-id: ignored-timeout
// expect-proof: ignored-timeout
export function call(
  transport: (signal: AbortSignal) => Promise<void>,
  deadline: AbortSignal,
): Promise<void> {
  deadline.throwIfAborted();
  return transport(new AbortController().signal);
}
```

```ts
// example: bad-behavior
// example-id: unbounded-concurrency
// expect-proof: unbounded-concurrency
export async function runAll(jobs: readonly (() => Promise<void>)[]): Promise<void> {
  await Promise.all(jobs.map(job => job()));
}
```

Hand the released slot directly to the oldest waiter. Incrementing the available count before waking the waiter would let a new arrival take its slot.

```ts
// example: good
import { expect, test } from "vitest";

function client(
  transport: (signal: AbortSignal) => Promise<void>,
  deadlineMs: number,
  limit: number,
  queueLimit: number,
): () => Promise<void> {
  if (!Number.isSafeInteger(limit) || limit < 1 ||
      !Number.isSafeInteger(queueLimit) || queueLimit < 0) {
    throw new RangeError("invalid client limits");
  }
  let available = limit;
  const queue: (() => void)[] = [];
  return async () => {
    if (available > 0) {
      available--;
    } else {
      if (queue.length >= queueLimit) throw new Error("queue full");
      await new Promise<void>(resolve => queue.push(resolve));
    }
    try {
      await transport(AbortSignal.timeout(deadlineMs));
    } finally {
      const next = queue.shift();
      if (next) next();
      else available++;
    }
  };
}

function parkedTransport() {
  const release = new AbortController();
  const counts = { started: 0, active: 0, peak: 0, cancelled: 0, completed: 0 };
  async function call(signal: AbortSignal): Promise<void> {
    counts.started++;
    counts.active++;
    counts.peak = Math.max(counts.peak, counts.active);
    const wake = AbortSignal.any([signal, release.signal]);
    try {
      if (!wake.aborted) {
        await new Promise<void>(resolve => {
          wake.addEventListener("abort", () => { resolve(); }, { once: true });
        });
      }
      if (signal.aborted) counts.cancelled++;
      signal.throwIfAborted();
      counts.completed++;
    } finally {
      counts.active--;
    }
  }
  return { call, counts, release: () => { release.abort(); } };
}

test("timeout cancels the transport and returns its slot", async () => {
  const fake = parkedTransport();
  const run = client(fake.call, 5, 1, 0);
  await expect(run()).rejects.toMatchObject({ name: "TimeoutError" });
  expect(fake.counts).toMatchObject({ active: 0, cancelled: 1, completed: 0 });
  fake.release();
  await run();
  expect(fake.counts).toMatchObject({ started: 2, active: 0, completed: 1 });
}, 900);

test("two slots serve all five calls", async () => {
  const fake = parkedTransport();
  const run = client(fake.call, 500, 2, 3);
  const all = Promise.all(Array.from({ length: 5 }, run));
  expect(fake.counts).toMatchObject({ active: 2, peak: 2 });
  await expect(run()).rejects.toThrow("queue full");
  fake.release();
  await all;
  expect(fake.counts).toMatchObject({ active: 0, peak: 2, started: 5, completed: 5 });
}, 900);
```
