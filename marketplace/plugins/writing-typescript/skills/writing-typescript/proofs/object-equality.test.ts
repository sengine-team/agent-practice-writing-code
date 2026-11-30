import { expect, test } from "vitest";
import { contains } from "../generated/example-2.js";

test("matches records by stable identifier", () => {
  expect(contains(new Set([{ id: "a" }]), { id: "a" })).toBe(true);
});
