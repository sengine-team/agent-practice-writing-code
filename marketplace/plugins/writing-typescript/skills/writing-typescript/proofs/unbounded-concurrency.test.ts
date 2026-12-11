import { expect, test } from "vitest";
import { runAll } from "../generated/example-5.js";

test("keeps peak active calls within the limit", async () => {
  const release = new AbortController();
  let active = 0;
  let peak = 0;
  async function park() {
    active++;
    peak = Math.max(peak, active);
    if (!release.signal.aborted) {
      await new Promise<void>(resolve => {
        release.signal.addEventListener("abort", () => { resolve(); }, { once: true });
      });
    }
    active--;
  }
  const all = runAll(Array.from({ length: 5 }, () => park));
  release.abort();
  await all;
  expect(peak).toBeLessThanOrEqual(2);
});
