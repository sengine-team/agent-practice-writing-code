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
  consumed-iterator:
    file: "consumed-iterator.test.ts"
    test: "does not reuse a consumed iterator"
  object-equality:
    file: "object-equality.test.ts"
    test: "matches records by stable identifier"
---

# Choose collections by their runtime semantics

Does this algorithm depend on repeatable iteration, value equality, insertion order, or lookup complexity? Collection types alone do not answer those questions.

## Iterator consumption is stateful

An iterator advances when `next()` is called and may be exhausted after one pass. The [ECMAScript iterator protocol](https://tc39.es/ecma262/multipage/control-abstraction-objects.html#sec-iterator-interface) defines that stateful operation.

**Preferred pattern:** Request a new iterator for each pass, or materialize a bounded iterable once when repeatable traversal is required.

**Gate coverage:** `tsc` checks the yielded value type. It does not track iterator state, so a behavior test must exercise the second pass.

**Version boundary:** Iterator helpers vary by runtime. The basic iterator protocol applies throughout the supported TypeScript 5.5+ range.

```ts
// example: bad-behavior
// example-id: consumed-iterator
// expect-proof: consumed-iterator
export function twoPassTotal(values: Set<number>): number {
  const iterator = values.values();
  return [...iterator].length + [...iterator].length;
}
```

## Equality follows the collection, not the domain

`Set` and `Map` use SameValueZero for keys, while objects compare by identity. The [ECMAScript SameValueZero algorithm](https://tc39.es/ecma262/multipage/abstract-operations.html#sec-samevaluezero) and [`Map.prototype.has`](https://tc39.es/ecma262/multipage/keyed-collections.html#sec-map.prototype.has) define those rules.

**Preferred pattern:** Key domain records by a stable primitive identifier. Define an explicit comparator when the domain needs value equality.

**Gate coverage:** Types confirm compatible key types but cannot prove the chosen equality matches the domain.

**Version boundary:** These equality semantics are stable across the supported runtimes.

```ts
// example: bad-behavior
// example-id: object-equality
// expect-proof: object-equality
export type RecordValue = { id: string };
export const contains = (values: Set<RecordValue>, sought: RecordValue): boolean =>
  values.has(sought);
```

## Collection complexity belongs in the contract

Repeated linear scans inside a loop can turn a simple operation into quadratic work. `Map` and `Set` provide sublinear average access as required by the [ECMAScript keyed-collections specification](https://tc39.es/ecma262/multipage/keyed-collections.html).

**Preferred pattern:** Build an index once when repeated lookup dominates, but include index construction and memory in the tradeoff.

**Gate coverage:** Lint and `tsc` do not establish collection complexity. Use representative benchmarks or bounded operation-count tests for important paths.

**Version boundary:** Do not assume a specific internal data structure; the standard promises average behavior, not a particular implementation.

```ts
// example: illustrative
// reason: A meaningful complexity proof requires the package's representative input sizes and performance budget.
export const indexById = <T extends { id: string }>(values: readonly T[]): Map<string, T> =>
  new Map(values.map((value) => [value.id, value]));
```

## Decide whether the input needs a second pass

The [two-pass proof](proofs/consumed-iterator.test.ts) supplies a set containing 1 and 2. Its contract counts both entries on each pass, for a total of 4. Saving one iterator gives 2 because the first traversal exhausts it. With a set that stays unchanged during both passes, iterate the set twice. Each pass gets a fresh iterator, and neither needs a copy.

Change the input contract to a one-shot stream and the choice changes. If both passes only count entries, count once and double the result. If the second pass must revisit individual entries, keep a snapshot when the input has a known size limit. A snapshot costs space proportional to that limit and preserves the first pass's values even if the source changes. For an unbounded source, establish how much history the algorithm needs before promising replay.

## Decide what counts as the same record

The [membership proof](proofs/object-equality.test.ts) stores one record with ID `a` and looks up a separately allocated record with ID `a`. A set of objects misses. For membership after a reload, store the IDs and look up the incoming ID. The lookup succeeds even when the two objects carry different display names. If two unsaved drafts can have the same placeholder ID, this choice merges them. Assign each draft its own key if the UI must select them independently.
