import { expect, test } from "vitest";
import { retryCount } from "../src/config.js";

test("public Vite environment text is checked at runtime", () => {
  expect(retryCount("3")).toBe(3);
  expect(
    () => retryCount("many"),
    "VITE_PUBLIC_ENV_RUNTIME_PROOF",
  ).toThrowError("VITE_RETRY_COUNT_INVALID");
});
