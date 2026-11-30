import { readFile } from "node:fs/promises";
import { expect, test } from "vitest";

test("server records remain owned by the Query cache", async () => {
  const source = await readFile(new URL("../src/state.ts", import.meta.url), "utf8");
  expect(source, "STATE_OWNER_QUERY_CACHE_ONLY").not.toContain("copiedProjects");
});
