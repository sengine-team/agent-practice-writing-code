import { expect, test } from "vitest";
import { start } from "../generated/example-1.js";

test("observes the rejected background operation", async () => {
  const rejection = Promise.reject(new Error("lost"));
  start(() => rejection);
  await expect(rejection).resolves.toBeUndefined();
});
