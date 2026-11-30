import { expect, test } from "vitest";
import { delayedValue } from "../generated/example-2.js";

test("stops work after cancellation", async () => {
  const controller = new AbortController();
  const result = delayedValue(controller.signal);
  controller.abort();
  await expect(result).rejects.toThrow();
});
