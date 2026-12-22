import { expect, test } from "vitest";
import { twoPassTotal } from "../generated/example-1.js";

test("does not reuse a consumed iterator", () => {
  expect(twoPassTotal(new Set([1, 2]))).toBe(4);
});
