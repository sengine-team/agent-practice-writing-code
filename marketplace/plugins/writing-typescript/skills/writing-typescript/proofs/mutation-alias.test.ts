import { expect, test } from "vitest";
import { firstSorted } from "../generated/example-2.js";

test("does not mutate caller-owned input", () => {
  const values = [2, 1];
  firstSorted(values);
  expect(values).toEqual([2, 1]);
});
