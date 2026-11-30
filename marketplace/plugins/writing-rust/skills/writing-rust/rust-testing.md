# Testing: unit, integration, doctests, and three crates that go further

Cargo gives a Rust project three ways to compile and run test code, and each draws its visibility
boundary in a different place. A unit test lives beside the code it tests and can reach anything in
the crate, private items included. An integration test lives in its own file under `tests/`. Cargo
compiles it as a wholly separate crate, so it can reach only what the crate under test marks `pub`.
A doctest lives inside a `///` comment and is compiled documentation: it proves the example in the
doc runs. This plugin's own `SKILL.md` states, and this document confirms by experiment, that
`cargo clippy --all-targets` never looks at it.

## Unit tests reach private items; integration tests reach only `pub`

A `#[cfg(test)]` module compiled inside the same file as the code it tests is still part of that
crate. `use super::*;` inside it brings the enclosing module's items into scope, private ones
included. That lets a unit test call a function nothing outside the crate is allowed to name:

```rust
// good
/// Reports whether every element of `values` is even.
pub fn all_even(values: &[i32]) -> bool {
    values.iter().all(|value| is_even(*value))
}

fn is_even(value: i32) -> bool {
    value % 2 == 0
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn all_even_true_for_empty_slice() {
        assert!(all_even(&[]));
    }

    #[test]
    fn all_even_false_when_one_is_odd() {
        assert!(!all_even(&[2, 4, 5]));
    }

    #[test]
    fn is_even_is_reachable_only_from_inside_this_crate() {
        // `use super::*` above brings `is_even` into scope because this
        // module compiles as part of the same crate. No file outside this
        // crate has any path — not `crate::`, not anything else — that
        // reaches a private item like this one.
        assert!(is_even(4));
        assert!(!is_even(5));
    }
}
```

A file under `tests/` is different in kind, not just in location. Cargo compiles each file
directly inside `tests/` as its own separate binary crate, linked against the library crate under
test. That's the same relationship any external caller of the published crate has: access through
the public API and nothing else. There is no shared compilation unit to smuggle a private item
across. An integration test can only call what the library marks `pub` — the same surface any
downstream user of the published crate sees.

The block below shows the shape of such a file. It is `illustrative`, not `good`, for a reason
specific to this plugin's test harness. The harness compiles one file at a time into its own
throwaway crate, so it has no second, separately named crate to import from. `use widget_kit::all_even;`
therefore fails exactly the way it would in a real workspace where the `widget_kit` dependency was
never declared — a coded, unresolved-crate error. That's the same kind of failure `illustrative`
already tolerates elsewhere in this plugin's reference documents:

```rust
// illustrative
use widget_kit::all_even;

#[test]
fn all_even_over_the_public_api_only() {
    assert!(all_even(&[2, 4, 6]));
    // `is_even` has no path reachable from here, at any visibility level
    // this file could ask for. It is not merely hidden by a missing
    // `use`; it is compiled into a different crate entirely.
}
```

Reach for a unit test when the behavior worth checking depends on a private helper, an internal
invariant, or a piece of state the public API never exposes directly. Reach for an integration
test when the behavior worth checking is the public API itself. That's the contract a real caller
depends on, checked the same way that caller would exercise it.

## Doctests are compiled documentation, and clippy never sees them

A doctest is not a comment that merely looks like code. `cargo test` compiles every fenced example
inside a `///` or `//!` comment on a library target as its own tiny program and runs it. It fails
the suite if the example panics or fails to compile. Only one fence marker, `ignore`, opts an
example out of being compiled at all. `no_run` still compiles the example and only skips running
it. `compile_fail` compiles the example too — it inverts the pass condition instead of skipping
compilation: the suite fails if a `compile_fail` example compiles successfully, and passes only
when it fails to compile. Measured directly: a `compile_fail`-marked example containing valid,
compiling code makes `cargo test --doc` report a failure, "Test compiled successfully, but it's
marked `compile_fail`." Absent `ignore`, that's what makes a doctest worth writing beyond its
value as documentation: an example that goes stale the moment the function's signature changes
gets caught in the same run that catches everything else.

This plugin's `SKILL.md` states two things together: `cargo test` already runs a library target's
doctests, and `cargo clippy --all-targets` does not lint them. This document checked both claims
directly against a real compiler rather than assuming them from `SKILL.md`'s wording.

A crate built from the function below, run through `cargo test`, produced a `Doc-tests` section
reporting the example passed, alongside the crate's ordinary unit tests. The same crate ran through
`cargo clippy --all-targets --all-features`, with the manifest's `[lints.clippy]` table supplying
`pedantic = warn` the same way this plugin's own generated example crates do. It produced zero
diagnostics on both a plain-warning run and the `-D warnings` gate run.

That zero-diagnostics result means something specific, not just an absence of noise. The `.clone()`
call inside the doctest below is a needless clone on a `Copy` type, which triggers
`clippy::clone_on_copy` immediately when the identical call appears as ordinary code instead of
inside a doc comment.

Clippy's `--all-targets` walks the crate's lib, bin, test, and bench targets, and a doctest is none
of those. Rustdoc compiles and runs it separately, as its own throwaway binary; only `cargo test`
(or `cargo test --doc` alone) ever triggers that:

```rust
// good slug=rust_testing_add_one
/// Adds one to `value`.
///
/// # Examples
///
/// ```
/// # use rust_testing_add_one::add_one;
/// let value = 41;
/// let doubled_check = value.clone(); // needless clone on a `Copy` type
/// assert_eq!(add_one(doubled_check), 42);
/// ```
pub fn add_one(value: i32) -> i32 {
    value + 1
}
```

Because clippy skips doctests entirely, a needless clone, a manual loop clippy would rewrite as an
iterator chain, or any other pedantic-level complaint inside a `///` example ships unchecked.
Nothing downstream of this plugin's gate catches that; the only real check the gate runs is
`cargo test` succeeding.

Rustdoc has its own convention for keeping a doctest short: a line beginning `# ` inside the
fenced block compiles as part of the example but never renders in the generated documentation.
This plugin's marker grammar reuses that same `# `-hiding convention for setup lines at the top
of every block in these reference documents, so a hidden import at the top of an example here
looks identical to a hidden import at the top of a real doctest.

The doctest above uses that convention for real: `# use rust_testing_add_one::add_one;` is the
hidden import a doctest needs, because rustdoc compiles each example as its own separate binary
linked against the crate under test through that crate's real name, not through any placeholder.
This plugin's test harness now runs `cargo test --doc` against the exact crate it generates for
this block, so that name has to resolve for real. The block's marker declares `slug=rust_testing_add_one`
so that name is stable — chosen by the author, not derived from the block's position in this
document — and the harness uses it verbatim as the generated crate's name. A reader copying this
pattern into an actual project replaces it with their own crate's name.

## `#[tokio::test]` for an `async fn` under test

A plain `#[test]` function cannot call an `async fn` directly. `.await` is only legal inside an
`async` function or block, and marking the test function itself `async` does not fix that either
— libtest runs a `#[test]` function as an ordinary synchronous call and never polls anything it
returns. Verified directly against this plugin's own gate: an `async fn` test, run through `cargo
clippy --all-targets --all-features -- -D warnings`, fails before any lint even runs, with `error:
async functions cannot be used for tests`. `#[tokio::test]` is the fix. It expands to an ordinary
`#[test]` function that spins up a Tokio runtime and blocks on the async body inside it — the same
thing `#[tokio::main]` does for `main` itself. `tokio` is an external crate this plugin's harness
cannot resolve, so this is `illustrative`, the same treatment `insta` and `proptest` get below:

```rust
// illustrative
pub async fn fetch_value() -> i32 {
    std::future::ready(41).await
}

#[tokio::test]
async fn fetch_value_returns_forty_one() {
    assert_eq!(fetch_value().await, 41);
}
```

## `insta` for snapshots

`insta` checks a value against a stored snapshot file instead of a hand-written expected value
inline in the test. That trade pays off once the expected output is large or shaped like
structured data: a rendered template, a serialized response, a diagnostic report. Writing the
expectation by hand is tedious in those cases, and a diff against a stored file is the more honest
way to review a change anyway. `cargo insta review` walks pending snapshot changes interactively
and accepts or rejects each one; nothing is silently overwritten.

`insta` is an external crate this plugin's offline test harness cannot resolve, so this is
`illustrative`. `assert_snapshot!` is called through its two-segment crate path,
`insta::assert_snapshot!`. That keeps the failure a coded "crate not found" error instead of the
uncoded "cannot find macro" error a bare, unqualified macro name produces once its defining crate
never resolved. The latter reads as a syntax failure to this harness, so this document avoids it
throughout:

```rust
// illustrative
#[test]
fn snapshot_of_greeting() {
    let greeting = format!("hello, {}", "world");
    insta::assert_snapshot!(greeting);
}
```

## `proptest` for invariants

A hand-written unit test checks one input against one expected output. `proptest` instead checks
that a property holds across many generated inputs (hundreds by default). When it finds a failing
case, it shrinks the case down to the smallest input that still fails before reporting it. That
shape suits a property that should hold for every input in a range, not just the handful a person
thought to write down. Good candidates include round-tripping through a serializer, an operation
that should be its own inverse, and an invariant a data structure is supposed to maintain no matter
what sequence of operations built it.

`proptest` is an external crate too, so this is `illustrative` as well, and for the same reason
described above the macro path stays two-segment throughout. `proptest::proptest!` wraps ordinary
`#[test]` functions whose arguments are drawn from a strategy (`0..1_000_000i64` below generates
values across that range). `proptest::prop_assert_eq!` reports a failure with the shrunk input
rather than aborting the whole run on the first panic:

```rust
// illustrative
proptest::proptest! {
    #[test]
    fn doubling_is_reversible(x in 0..1_000_000i64) {
        let doubled = x * 2;
        proptest::prop_assert_eq!(doubled / 2, x);
    }
}
```

## `criterion` for benchmarks, and why a number with no baseline is noise

`criterion` runs a closure repeatedly, controls for warm-up and measurement noise, and reports a
statistical estimate of how long it takes rather than a single wall-clock sample. That rigor is
also why a benchmark's raw output number, on its own, is close to worthless. A single run reports
how long the code took on this machine, under today's thermal state and scheduler noise, with
nothing to compare it to. The number that matters is the *change* between two runs of the same
benchmark, before a change and after it, not either number in isolation. `cargo bench -- --save-baseline before`
saves a baseline; running the same benchmark again as `--baseline before` after the change compares
against it. That comparison is what turns an isolated number into a claim worth making about a
change: faster, slower, or statistically indistinguishable from noise.

`criterion` is external, so this is `illustrative` too, with every path to it kept two-segment for
the same coded-versus-uncoded reason as above:

```rust
// illustrative
fn fib(n: u64) -> u64 {
    if n < 2 { n } else { fib(n - 1) + fib(n - 2) }
}

fn criterion_benchmark(c: &mut criterion::Criterion) {
    c.bench_function("fib 20", |b| b.iter(|| fib(20)));
}

criterion::criterion_group!(benches, criterion_benchmark);
criterion::criterion_main!(benches);
```

A benchmark target like this one is wired up in `Cargo.toml` with `harness = false`, so `cargo
bench` runs `criterion`'s own harness instead of the default one. The default libtest bench harness
is unstable outside nightly and unrelated to what `criterion` provides here.
