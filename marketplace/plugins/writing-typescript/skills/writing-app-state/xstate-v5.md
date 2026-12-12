---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    "@types/node": "26.6.11"
    xstate: "5.33.4"
example_proofs:
---

# Use XState v5 for workflows with meaningful transitions

XState v5 is useful when events, guards, cancellation, retries, or concurrent work form a real workflow. Use it only when the feature is complex enough that naming transitions makes its valid behavior easier to verify.

## Reject a machine for a trivial local toggle

A disclosure with only open and closed states is local visual state. Keep that trivial local toggle in the nearest component. An installed XState dependency or an organization-wide preference does not justify a machine.

Choose XState when the model has meaningful invalid transitions or coordinated work. Examples include a submission that can be cancelled, a guarded approval, parallel uploads, or a retry policy. First record the events, guards, invoked work, and terminal states. If that list is only `toggle`, use local state.

## Define types and implementations with setup

Use `setup({ ... }).createMachine({ ... })` for XState v5. Put context, events, input, actor sources, guards, actions, and typed parameters in `setup`. This gives named sources one typed definition and lets the machine refer to them by name.

Use a pure guard. A guard reads the supplied context, event, and `params`, then returns a boolean. It must not fetch, mutate context, write storage, log as required behavior, or send events. Put effects in actions or actors.

The official [setup guide](https://stately.ai/docs/setup), [TypeScript guide](https://stately.ai/docs/typescript), and [guard guide](https://stately.ai/docs/guards) define these v5 APIs.

```ts
// example: illustrative
// reason: Demonstrates the public typed v5 API while the pinned declaration incompatibility is documented below.
import { createActor, fromPromise, setup } from "xstate";
import { expect, test } from "vitest";

interface Receipt {
  readonly id: string;
}

const checkoutMachine = setup({
  types: {
    context: {} as { total: number },
    events: {} as { type: "submit" } | { type: "cancel" },
  },
  guards: {
    canSubmit: ({ context }, params: { minimum: number }) =>
      context.total >= params.minimum,
  },
  actors: {
    chargeCard: fromPromise<Receipt, { total: number }>(
      async ({ input, signal }) => {
        signal.throwIfAborted();
        await Promise.resolve();
        return { id: `receipt-${String(input.total)}` };
      },
    ),
  },
}).createMachine({
  context: { total: 20 },
  initial: "editing",
  states: {
    editing: {
      on: {
        submit: {
          guard: { type: "canSubmit", params: { minimum: 1 } },
          target: "submitting",
        },
      },
    },
    submitting: {
      invoke: {
        src: "chargeCard",
        input: ({ context }) => ({ total: context.total }),
        onDone: "complete",
        onError: "failed",
      },
      on: { cancel: "editing" },
    },
    complete: { type: "final" },
    failed: { on: { submit: "submitting" } },
  },
});

test("the guarded workflow reaches its final state", async () => {
  const actor = createActor(checkoutMachine).start();
  actor.send({ type: "submit" });
  await new Promise<void>((resolve) => {
    const subscription = actor.subscribe((snapshot) => {
      if (snapshot.status === "done") {
        subscription.unsubscribe();
        resolve();
      }
    });
  });
  expect(actor.getSnapshot().value).toBe("complete");
});
```

**Preferred pattern:** Define event and context types, pure named guards, actor logic, and typed parameters in `setup`. Create and start an actor at the ownership boundary. Send domain events instead of changing context from outside.

**Gate coverage:** TypeScript proves event, input, output, and parameter shapes, and `ast-grep` flags legacy typegen, standalone `createMachine()`, and `fetch()` inside `guards`. Runtime tests traverse allowed and rejected paths through public events rather than calling internal helpers.

**Version boundary:** This example targets stable XState v5.33.4 with TypeScript 6.0.3. XState v5.32.5 needed TypeScript 5.9.3 because its declarations did not pass this family's `exactOptionalPropertyTypes` gate under TypeScript 6.0.3; v5.33.4 passes it. Inspect installed package metadata and run the project gate before changing either version. Typegen is not supported in XState v5. Remove v4-generated type files and use `setup` inference instead.

## Invoke work so leaving the state cancels it

Use an invoked actor for work whose lifetime belongs to a state. XState starts invoked work on entry and stops it on exit. Promise actor logic receives an `AbortSignal`; pass it to APIs such as `fetch`. The promise may continue when the underlying work ignores that signal. XState still ignores its eventual result.

```ts
// example: illustrative
// reason: Shows the AbortSignal contract directly; the executable probe below proves the runtime behavior.
import { createActor, fromPromise, setup } from "xstate";
import { expect, test, vi } from "vitest";

const stopped = vi.fn();

const searchMachine = setup({
  actors: {
    search: fromPromise<never, { query: string }>(({ signal }) =>
      new Promise<never>((_resolve, reject) => {
        signal.addEventListener("abort", () => {
          stopped();
          reject(signal.reason);
        });
      }),
    ),
  },
}).createMachine({
  initial: "idle",
  states: {
    idle: { on: { search: "searching" } },
    searching: {
      invoke: { src: "search", input: { query: "typed" } },
      on: { cancel: "idle" },
    },
  },
});

test("leaving a state aborts its invoked promise actor", async () => {
  const actor = createActor(searchMachine).start();
  actor.send({ type: "search" });
  actor.send({ type: "cancel" });
  await vi.waitFor(() => expect(stopped).toHaveBeenCalledOnce());
  expect(actor.getSnapshot().value).toBe("idle");
});
```

The official [invoke guide](https://stately.ai/docs/invoke) documents actor lifetime and typed `input`. Test cancellation, failure, retry, and late completion. A happy-path snapshot alone does not prove a workflow.

The following runtime proof loads the pinned XState package through Node. This avoids hiding the current declaration incompatibility with `skipLibCheck` while still proving that state exit aborts invoked work.

```ts
// example: good
import { execFileSync } from "node:child_process";
import { expect, test } from "vitest";

const cancellationProbe = `
  import { createActor, fromPromise, setup } from "xstate";
  let aborted = false;
  const machine = setup({
    actors: {
      work: fromPromise(({ signal }) => new Promise((_resolve, reject) => {
        signal.addEventListener("abort", () => {
          aborted = true;
          reject(signal.reason);
        });
      })),
    },
  }).createMachine({
    initial: "idle",
    states: {
      idle: { on: { start: "working" } },
      working: {
        invoke: { src: "work" },
        on: { cancel: "idle" },
      },
    },
  });
  const actor = createActor(machine).start();
  actor.send({ type: "start" });
  actor.send({ type: "cancel" });
  await new Promise((resolve) => setTimeout(resolve, 0));
  console.log(JSON.stringify({ aborted, state: actor.getSnapshot().value }));
`;

test("state exit aborts invoked work in pinned XState", () => {
  const output = execFileSync(
    process.execPath,
    ["--input-type=module", "--eval", cancellationProbe],
    { encoding: "utf8" },
  );
  expect(output.trim()).toBe('{"aborted":true,"state":"idle"}');
});
```

Run guarded transitions against the pinned package too. The rejected actor must remain in the editing state, while the allowed actor must reach the final state.

```ts
// example: good
import { execFileSync } from "node:child_process";
import { expect, test } from "vitest";

const guardProbe = `
  import { createActor, fromPromise, setup } from "xstate";
  const machine = setup({
    guards: {
      canSubmit: ({ context }, params) => context.total >= params.minimum,
    },
    actors: {
      charge: fromPromise(async () => ({ receipt: "paid" })),
    },
  }).createMachine({
    context: ({ input }) => ({ total: input.total }),
    initial: "editing",
    states: {
      editing: {
        on: {
          submit: {
            guard: { type: "canSubmit", params: { minimum: 1 } },
            target: "submitting",
          },
        },
      },
      submitting: {
        invoke: { src: "charge", onDone: "complete" },
      },
      complete: { type: "final" },
    },
  });
  const rejected = createActor(machine, { input: { total: 0 } }).start();
  rejected.send({ type: "submit" });
  const allowed = createActor(machine, { input: { total: 20 } }).start();
  allowed.send({ type: "submit" });
  await new Promise((resolve) => {
    const subscription = allowed.subscribe((snapshot) => {
      if (snapshot.status === "done") {
        subscription.unsubscribe();
        resolve();
      }
    });
  });
  console.log(JSON.stringify({
    rejected: rejected.getSnapshot().value,
    allowed: allowed.getSnapshot().value,
  }));
`;

test("guards reject and allow the intended paths", () => {
  const output = execFileSync(
    process.execPath,
    ["--input-type=module", "--eval", guardProbe],
    { encoding: "utf8" },
  );
  expect(output.trim()).toBe('{"rejected":"editing","allowed":"complete"}');
});
```

## Migrate v4 machines one boundary at a time

Read the official [v5 migration guide](https://stately.ai/docs/migration). Move source implementations into `setup` and replace service terminology with actors. Use `invoke.input` and put dynamic action or guard data under `params`. Remove v4 typegen rather than retaining generated declarations. Keep the old and new machine behind the same domain interface while path tests establish equivalent behavior.
