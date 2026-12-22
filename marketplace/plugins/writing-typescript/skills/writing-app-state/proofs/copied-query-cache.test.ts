import { expect, test } from "vitest";

import {
  copiedClientStore,
  projectKey,
  queryClient,
} from "../generated/example-3.js";

test("copied client-store data follows the Query cache", () => {
  const currentQueryData = queryClient.getQueryData(projectKey);

  expect(copiedClientStore?.name).toBe("Old");
  expect(currentQueryData?.name).toBe("Renamed");
  expect(copiedClientStore?.name).toBe(currentQueryData?.name);
});
