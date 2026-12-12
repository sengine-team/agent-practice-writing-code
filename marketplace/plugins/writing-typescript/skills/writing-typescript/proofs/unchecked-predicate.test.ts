import { expect, test } from "vitest";
import { isNamedWeak } from "../generated/example-4.js";

test("rejects an unchecked type predicate", () => {
  expect(isNamedWeak({})).toBe(false);
});
