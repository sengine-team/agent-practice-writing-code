import { expect, test } from "vitest";
import { readName } from "../generated/example-1.js";

test("rejects an unchecked asserted user", () => {
  expect(() => readName({})).toThrow();
});
