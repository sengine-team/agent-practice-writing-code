import { expect, test } from "vitest";
import { routeModules, routerMode } from "../src/routes.js";

test("framework routes keep their generated-type mode", () => {
  expect(routerMode, "ROUTER_MODE_FRAMEWORK_REQUIRED").toBe("framework");
  expect(routeModules).toEqual(["routes/home.tsx"]);
});
