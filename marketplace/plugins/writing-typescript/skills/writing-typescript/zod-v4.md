---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    zod: "4.6.7"
example_proofs:
---

# Parse unknown values before using them

Zod 4 turns an untrusted input into a typed output. Treat the parsed result, not the original value, as the trusted boundary.

Which value will the rest of the program use after validation?

## Return the parsed output

Zod's [basic usage guide](https://zod.dev/basics) says `.parse()` returns a typed deep clone. Zod 4.6.7 was the stable package tested on 2026-12-02; the approved minimum remains Zod 4 with TypeScript 5.5+.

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

**Gate coverage:** `tsc` proves `z.input` and `z.output` types, and `ast-grep` flags discarded `.parse()` calls (`zod-no-discarded-parse`) and sync `.parse()` on async transforms (`zod-no-sync-parse-async-transform`). Tests prove accepted inputs, rejected inputs, defaults, coercions, and transforms at runtime.

**Version boundary:** The package-root import shown here is Zod 4. Zod's official [versioning guide](https://zod.dev/v4/versioning) records that `zod@4.0.0` moved Zod 4 to the package root. This reference was tested with Zod 4.6.7.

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

**Version boundary:** `.parseAsync()` is part of Zod 4.6.7. Check the installed Zod 4 release notes before adopting newer schema APIs.

## Keep unknown fields when editing a stored record

An older writer using `z.object` strips fields introduced by a newer writer. Use `z.looseObject` at each object level whose unknown fields must survive the edit. Parse the stored record, change the known field, and check the result with the newer reader.

```ts
// example: good
import * as z from "zod";
import { expect, it } from "vitest";

it("keeps a newer field through an older writer's edit", () => {
  const oldWriter = z.looseObject({ name: z.string() });
  const newReader = z.object({ name: z.string(), revision: z.number() });
  const stored = newReader.parse({ name: "Ada", revision: 3 });
  const edited = { ...oldWriter.parse(stored), name: "Jo" };
  expect(newReader.parse(edited)).toEqual({ name: "Jo", revision: 3 });
});
```
