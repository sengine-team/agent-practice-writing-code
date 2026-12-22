import { expect, test } from "vitest";

test("the node tool test layer runs", () => {
  expect("node:fs/promises").toMatch(/^node:/u);
});
