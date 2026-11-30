---
example_toolchain:
  node: "24.19.0"
  typescript: "6.0.3"
  eslint: "10.8.1"
  typescript_eslint: "8.67.0"
  test_runner: "vitest@4.1.11"
  dependencies:
    zod: "4.4.3"
example_proofs:
---

# Parse unknown values before using them

Zod 4 turns an untrusted input into a typed output. Treat the parsed result, not the original value, as the trusted boundary.

Which value will the rest of the program use after validation?

## Return the parsed output

Zod's [basic usage guide](https://zod.dev/basics) says `.parse()` returns a typed deep clone. Zod 4.4.3 was the stable package tested on 2026-08-21; the approved minimum remains Zod 4 with TypeScript 5.5+.

```ts
// example: good
import * as z from "zod";
import { expect, it } from "vitest";

const Port = z.coerce.number().int().min(1).max(65_535);

export type PortInput = z.input<typeof Port>;
export type Port = z.output<typeof Port>;

export const parsePort = (input: PortInput): Port => Port.parse(input);

it("returns the parsed numeric output", () => {
  expect(parsePort("42")).toBe(42);
});
```

**Preferred pattern:** Accept `unknown` or the schema's `z.input` type at a boundary. Return and use the value from `.parse()` or the `data` branch from `.safeParse()`. Do not validate one object and then continue with the unparsed original.

**Gate coverage:** `tsc` proves the declared `z.input` and `z.output` types. Tests must prove accepted inputs, rejected inputs, defaults, coercions, and transforms at runtime.

**Version boundary:** The package-root import shown here is Zod 4. Zod's official [versioning guide](https://zod.dev/v4/versioning) records that `zod@4.0.0` moved Zod 4 to the package root. This reference was tested with Zod 4.4.3.

## Await schemas with asynchronous work

An asynchronous refinement or transform requires `.parseAsync()` or `.safeParseAsync()`. Calling synchronous `.parse()` on that schema throws instead of waiting, as the official [schema API](https://zod.dev/api) explains.

```ts
// example: good
import * as z from "zod";
import { expect, it } from "vitest";

const NormalizedName = z
  .string()
  .min(1)
  .transform(async (value) => Promise.resolve(value.trim().toLowerCase()));

export type NameInput = z.input<typeof NormalizedName>;
export type NameOutput = z.output<typeof NormalizedName>;

export const parseName = async (input: NameInput): Promise<NameOutput> =>
  NormalizedName.parseAsync(input);

it("awaits and returns the transformed output", async () => {
  await expect(parseName(" Ada ")).resolves.toBe("ada");
});
```

**Preferred pattern:** Make the boundary asynchronous as soon as any schema step is asynchronous. Await the parse and pass only its parsed output inward.

**Gate coverage:** Typed lint can catch an unhandled returned promise. Only a runtime test proves that asynchronous refinements and transforms resolve or reject as intended.

**Version boundary:** `.parseAsync()` is part of Zod 4.4.3. Check the installed Zod 4 release notes before adopting newer schema APIs.
