---
example_toolchain:
  node: "22.16.0"
  typescript: "6.0.3"
  eslint: "10.8.1"
  typescript_eslint: "8.67.0"
  test_runner: "vitest@3.2.4"
  dependencies:
    "@testing-library/react": "16.3.0"
example_proofs:
  behaviour-case:
    file: "tests/behaviour.test.ts"
    test: "renders the saved record"
---

# Executable examples

```ts
// example: good
export const answer = 42;
```

```tsx
// example: bad-gate
// expect-diagnostic: eslint:@typescript-eslint/no-floating-promises
void Promise.resolve();
```

```typescript
// example: bad-behavior
// example-id: behaviour-case
// expect-proof: behaviour-case
export const heading = "wrong";
```

```mts
// example: illustrative
// reason: The surrounding tutorial omits unrelated setup.
export const setup = true;
```

```json
{"ignored": true}
```
