import { expect, test } from "vitest";

import { answer } from "../generated/example-3.js";

test("rejects the documented answer", () => {
  expect(answer).toBe(42);
});
