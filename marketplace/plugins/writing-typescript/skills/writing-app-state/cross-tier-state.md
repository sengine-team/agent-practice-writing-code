---
example_toolchain:
  node: "24.19.0"
  typescript: "6.0.3"
  eslint: "10.8.1"
  typescript_eslint: "8.67.0"
  test_runner: "vitest@4.1.11"
  dependencies:
example_proofs:
---

# Keep cross-tier jobs authoritative on the backend

The backend owns job identity, accepted work, progress, cancellation status, results, and failure.

Frontend observation may show intent and cached observations. It must not invent a second authoritative job state.

## Define the shared contract before client state

Define a shared contract for job identifiers, status values, progress units, result versions, errors, retry metadata, and cancellation outcomes. Treat statuses as a closed set. Reject impossible transitions at the authority boundary.

The frontend should observe that contract through polling, streaming, or cache revalidation.

Keep server implementation out of this skill. A Python implementation must use `writing-python` and its gate. Node service implementation belongs to the future writing-node skill.

This reference owns only the shared contract, ownership decision, and frontend observation.

## Make retry safety explicit

Retries can duplicate a request after the server committed work but before the client received the response. Use a stable idempotency key for one logical operation.

Persist the key with the operation outcome at the backend authority. Return the same accepted job or result when that key repeats.

HTTP method semantics alone do not prove application-level retry safety. RFC 9110 defines [idempotent methods](https://www.rfc-editor.org/rfc/rfc9110.html#name-idempotent-methods).

Authorization, storage, side effects, and application contracts still determine whether a retry duplicates work. Never generate a new key for each retry of the same intent.

Cancellation is a request, not proof that work stopped. Send the job identifier and expected version. Render the backend's resulting state. A stale progress message or late completion must not replace a newer terminal version.

```ts
// example: good
import { expect, test } from "vitest";

interface AcceptedJob { readonly id: string; readonly key: string }

class JobAuthority {
  readonly #accepted = new Map<string, AcceptedJob>();

  accept(key: string): AcceptedJob {
    const prior = this.#accepted.get(key);
    if (prior !== undefined) return prior;
    const job = { id: `job-${String(this.#accepted.size + 1)}`, key };
    this.#accepted.set(key, job);
    return job;
  }
}

test("a retry with one idempotency key returns the accepted job", () => {
  const authority = new JobAuthority();
  const first = authority.accept("export:account-7:request-42");
  const retry = authority.accept("export:account-7:request-42");
  expect(retry).toBe(first);
  expect(retry.id).toBe("job-1");
});
```

**Preferred pattern:** Store job state once at the backend. Give each logical mutation a stable idempotency key. Let the frontend cache versioned observations. Reconcile them against authoritative responses.

**Gate coverage:** TypeScript checks the shared contract and exhaustive status handling. Application tests must cover serialization, monotonic versions, cancellation outcomes, and stale-event rejection. Document proof: the executable example proves that a retry with the same idempotency key returns the original accepted job. Backend code must also pass its language owner's gate.

**Version boundary:** HTTP semantics follow RFC 9110. Idempotency-key storage and job protocols are application contracts, not a universal framework API. The executable proof models the contract without choosing a server framework.
