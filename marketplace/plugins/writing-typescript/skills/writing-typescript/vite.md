---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    vite: "8.4.0"
example_proofs:
---

# Keep Vite transforms separate from type and runtime validation

Vite 8 transforms modules quickly, but it does not prove TypeScript types or validate environment values. Keep those checks explicit and separate.

Which tool proves each source file, type relationship, and runtime value?

## Run type-checking beside the Vite build

Vite's official [TypeScript guide](https://vite.dev/guide/features) says Vite transpiles `.ts` files without type-checking them. Vite 8.4.0 was the stable package tested on 2026-12-02; the approved typed-code minimum remains TypeScript 5.5+.

```ts
// example: illustrative
// reason: Vite's UserConfig declarations require the consuming project's Node types and compiler libraries, which this browser-neutral harness does not assume.
import type { UserConfig } from "vite";

export const appBuild: UserConfig = {
  build: { target: "es2022" },
};
```

**Preferred pattern:** Run `tsc --noEmit` as a separate gate beside `vite build`. Keep `isolatedModules` enabled because Vite transforms one file at a time without the full TypeScript type graph. Use explicit type-only imports.

**Gate coverage:** Vite proves transformation and bundling. `tsc --noEmit` proves project-wide type relationships. Typed ESLint and scoped tests remain separate gates.

**Version boundary:** This reference targets Vite 8 and was tested with 8.4.0. Vite's default transform engine and browser target can change across majors, so check the installed version before changing compiler assumptions.

## Parse public environment values at runtime

Vite's [environment guide](https://vite.dev/guide/env-and-mode) states that user-defined `import.meta.env` values are strings. A TypeScript declaration adds editor information; it cannot turn public build-time text into a number, boolean, or validated URL.

```ts
// example: good
import { expect, it } from "vitest";

export interface PublicEnvironment {
  readonly VITE_API_URL?: string;
  readonly VITE_RETRY_COUNT?: string;
}

export interface RuntimeConfig {
  readonly apiUrl: URL;
  readonly retryCount: number;
}

export const parsePublicEnvironment = (
  environment: PublicEnvironment,
): RuntimeConfig => {
  const apiUrl = new URL(environment.VITE_API_URL ?? "");
  const retryText = environment.VITE_RETRY_COUNT ?? "";
  if (!/^(?:0|[1-9]\d*)$/u.test(retryText)) {
    throw new Error("VITE_RETRY_COUNT must be a non-negative integer");
  }
  const retryCount = Number(retryText);
  if (!Number.isSafeInteger(retryCount)) {
    throw new Error("VITE_RETRY_COUNT exceeds the safe integer range");
  }
  return { apiUrl, retryCount };
};

it("returns the exact parsed public configuration", () => {
  const parsed = parsePublicEnvironment({
    VITE_API_URL: "https://api.example.com/path",
    VITE_RETRY_COUNT: "12",
  });

  expect(parsed.apiUrl.href).toBe("https://api.example.com/path");
  expect(parsed.retryCount).toBe(12);
});

it("rejects an integer with a malformed suffix", () => {
  expect(() =>
    parsePublicEnvironment({
      VITE_API_URL: "https://api.example.com",
      VITE_RETRY_COUNT: "12invalid",
    }),
  ).toThrow("VITE_RETRY_COUNT must be a non-negative integer");
});
```

**Preferred pattern:** Pass `import.meta.env` into a small runtime parser at the client boundary. Treat every `VITE_` value as public string data. Validate once, then pass the parsed config inward.

**Gate coverage:** `tsc` proves the parser's declared result. Tests must exercise missing, malformed, and valid runtime strings. Vite proves only that replacement and bundling succeed.

**Version boundary:** Vite 8.4.0 exposes `VITE_` values to client code as strings. Type augmentation changes static names, not runtime values or secrecy.

## Keep client and server secrets in different targets

`import.meta.env.VITE_*` is bundled into client code. Server-only values belong in the server runtime, such as `process.env`, and must never use a public prefix.

```ts
// example: illustrative
// reason: Client and server globals require separate tsconfig libraries and runtime entry points that the standalone documentation harness intentionally does not combine.
export const publicApiBase = import.meta.env.VITE_API_URL;
export const serverDatabasePassword = process.env.DATABASE_PASSWORD;
```

**Preferred pattern:** Give client and server entry points separate tsconfigs, globals, and validation boundaries. Pass only intentional public configuration into the browser bundle.

**Gate coverage:** Separate client and server builds catch target-specific globals, and `ast-grep` flags secret-named `import.meta.env.VITE_*` accesses (`ssr-no-vite-public-secret-name`) and env non-null assertions (`ts-no-env-nonnull`). A bundle inspection or integration test proves a secret was not emitted.

**Version boundary:** The `VITE_` exposure rule applies to Vite 8.4.0. Custom `envPrefix` values are equally public and need the same review.
