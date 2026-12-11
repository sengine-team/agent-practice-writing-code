import { expect, test } from "vitest";
import { call } from "../generated/example-4.js";

test("cancels a hanging call", async () => {
  const deadline = new AbortController();
  const release = new AbortController();
  let cancelled = false;
  const result = call(async signal => {
    const wake = AbortSignal.any([signal, release.signal]);
    await new Promise<void>(resolve => {
      wake.addEventListener("abort", () => { resolve(); }, { once: true });
    });
    cancelled = signal.aborted;
    signal.throwIfAborted();
  }, deadline.signal);
  deadline.abort();
  release.abort();
  await result.catch(() => undefined);
  expect(cancelled).toBe(true);
});
