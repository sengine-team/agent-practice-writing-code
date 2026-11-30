import { expect, test } from "vitest";
import { limit } from "../generated/example-1.js";

test("preserves an explicit zero", () => {
  expect(limit(0)).toBe(0);
});
