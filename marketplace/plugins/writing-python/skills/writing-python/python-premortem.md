# Python pre-mortem (lazy)

Run a short pre-mortem **before** high-impact Python changes — not instead of the gate.

## Hard non-goals

- No heavy process ceremony or multi-page risk report for tiny mechanical edits.
- No substitute for the mandatory lint/type/scoped-test gate.
- No security product skill; for threat-shaped work use the adversarial-review path when required.

## When

Use for: public API changes, persistence, concurrency, migrations, auth/secrets edges,
destructive ops, hard rollbacks. Skip for pure renames and config typos once risk is clearly low.

## Five questions (write answers in the PR or session notes)

1. **What fails first in production?** Name the most likely break.
2. **How do we detect it?** Metrics, logs, tests, or user report.
3. **How do we roll back?** Revert, feature flag, migrate down — one sentence each.
4. **What data is at risk?** None / read-only / write / irreversible.
5. **Who else breaks?** Callers, jobs, other services.

## After coding

Re-read the five answers. If the change made a worse path easier, stop and fix before DONE.
Still run the project gate + scoped tests; pre-mortem never green-lights silence.
