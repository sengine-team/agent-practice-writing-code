---
example_toolchain:
  node: "26.14.0"
  typescript: "6.0.3"
  eslint: "10.16.0"
  typescript_eslint: "8.74.0"
  test_runner: "vitest@5.1.2"
  dependencies:
    "@testing-library/react": "16.3.3"
example_proofs:
  asserted-user:
    file: "asserted-user.test.ts"
    test: "rejects an unchecked asserted user"
  structural-options:
    file: "structural-options.test.ts"
    test: "rejects extra properties hidden by a variable"
---

# Make type claims match runtime evidence

What evidence makes the narrower type true? TypeScript is structurally typed, and several accepted constructs can still make false runtime claims.

## Assertions do not validate values

An unsafe assertion silences uncertainty without inspecting the value. Type assertions have no runtime effect, as the [TypeScript handbook](https://www.typescriptlang.org/docs/handbook/2/everyday-types.html#type-assertions) explains.

**Preferred pattern:** Accept untrusted data as `unknown`, check every required property, and return a narrowed value only after those checks.

**Gate coverage:** Typed lint can reject unnecessary or unsafe assertions. `tsc` cannot prove that an allowed assertion matches runtime data, so behavior tests must cover the guard.

**Version boundary:** This runtime limitation applies throughout the supported TypeScript 5.5+ range.

```ts
// example: bad-behavior
// example-id: asserted-user
// expect-proof: asserted-user
export type User = { name: string };
export const readName = (value: unknown): string => (value as User).name;
```

## Structural assignment can bypass an excess property check

Excess-property checks apply more strongly to fresh object literals than to values first stored in variables. The [TypeScript object-types guide](https://www.typescriptlang.org/docs/handbook/2/objects.html#excess-property-checks) documents this distinction.

**Preferred pattern:** Validate external configuration and use `satisfies` on authored literals when extra keys are mistakes. Do not treat an interface assignment as runtime validation.

**Gate coverage:** `tsc` catches a fresh literal with a misspelled property. It does not reject every structurally compatible variable, so a boundary test is required.

**Version boundary:** `satisfies` requires TypeScript 4.9 and is available throughout the supported TypeScript 5.5+ range.

```ts
// example: bad-behavior
// example-id: structural-options
// expect-proof: structural-options
export type Options = { retries: number };
const supplied = { retries: 2, retrise: 20 };
export const options: Options = supplied;
```

## Variance changes which callbacks are safe

With `strictFunctionTypes`, function-property parameters are checked contravariantly, but method parameters remain bivariant for compatibility. This exception is documented in the [TypeScript 2.6 release notes](https://www.typescriptlang.org/docs/handbook/release-notes/typescript-2-6.html#strict-function-types).

**Preferred pattern:** Use function properties for callbacks and enable `strict`. Test runtime dispatch when third-party method types expose the bivariance exception.

**Gate coverage:** `tsc` checks function properties under `strictFunctionTypes`; it deliberately permits some method assignments.

**Version boundary:** The distinction exists from TypeScript 2.6 through the supported TypeScript 5.5+ range.

```ts
// example: illustrative
// reason: The method exception needs a shared event hierarchy and runtime dispatcher that this focused reference does not define.
interface Listener<T> {
  handle(value: T): void;
}
```

## Narrow with checks tied to the value

Narrowing must preserve valid falsy values and discriminants. The [narrowing handbook](https://www.typescriptlang.org/docs/handbook/2/narrowing.html) describes built-in guards and discriminated unions. TypeScript 5.5 can infer some predicates, but an explicit predicate remains an unchecked claim.

**Preferred pattern:** Compare nullish values directly, use discriminated unions, and make user-defined guards inspect all required runtime facts.

**Gate coverage:** `strictNullChecks` and typed lint catch many unsafe truthiness checks. Tests must establish that a custom guard accepts and rejects the right values.

**Version boundary:** Inferred predicates begin in TypeScript 5.5; explicit guards work across the supported range.

```ts
// example: illustrative
// reason: This guard is shown in isolation because runtime validation requirements depend on the application's full User schema.
export function isNamed(value: unknown): value is { name: string } {
  return typeof value === "object" && value !== null &&
    "name" in value && typeof value.name === "string";
}
```
