import { expect, test } from "vitest";
import { options } from "../generated/example-2.js";

test("rejects extra properties hidden by a variable", () => {
  expect(Object.keys(options)).toEqual(["retries"]);
});
