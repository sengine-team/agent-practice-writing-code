# Antipatterns clippy pedantic does not catch

This document covers exactly one thing: defects that compile clean and pass `cargo clippy` at the
pedantic level, the level `strict-lints.toml` ships, and are still wrong. Everything clippy
pedantic already flags belongs to the lint output itself, not to a reference document — a reader
gets that from the compiler, not from prose.

`docs/measurements/2026-08-21-clippy-levels.md` measured all three clippy levels against this
plugin's seventeen-defect corpus, on rustc 1.98.0 and clippy 0.1.98, and a recheck on clippy
0.1.100 gave the same results. That file is in the agent-practice-writing-code source repository, not in the
installed plugin; every result this document cites from it is restated here. Default catches 4 of the 17
defects. Pedantic catches 10, adding 6 more on top of default. Nursery, measured the same way,
catches the identical 10 that pedantic already catches, nothing more. That result is the direct
evidence behind this plugin's decision to ship pedantic and leave nursery off.

The remaining 7 defects (numbers 1, 2, 4, 10, 13, 14, and 15 in that corpus) are caught by no
level at all. They are the main contents of this document. A closing note below covers an eighth
defect that looked uncaught at first and turned out not to be.

Each one below gets a wrong-then-right pair. The wrong version is marked `bad-behavior`: it
compiles, it passes `cargo clippy` at pedantic, and it is still a defect. Read the two versions
side by side and ask what a lint would need to know about the surrounding code to tell them apart
— usually more than one function's worth.

## A clone that reads no better than a borrow would

Cloning a value to read something from it, when the original is still around to read directly, is
pure waste: everything the clone offers, the original already offered. `docs/measurements/2026-08-21-clippy-levels.md`
records this as defect 1, caught by no clippy level.

```rust
// bad-behavior
/// Returns a summary length combining `label`'s length twice, once through a
/// clone and once through its owned bytes.
pub fn describe_length(label: String) -> usize {
    let cloned = label.clone();
    cloned.len() + label.into_bytes().len()
}
```

`cloned` exists only to call `.len()` on it before `label` is consumed by `.into_bytes()`. But
`label.len()` can run first, since it only borrows, and the borrow ends before `.into_bytes()`
moves `label`. The clone was never load-bearing:

```rust
// good
/// Returns a summary length combining `label`'s length twice, once through a
/// direct read and once through its owned bytes.
pub fn describe_length(label: String) -> usize {
    label.len() + label.into_bytes().len()
}
```

Nothing about this trips a lint in either direction. Clippy has no way to know whether a clone was
a deliberate cost-benefit call or an unexamined reflex; it can only see that the type supports
`Clone` and the call is syntactically valid.

## String concatenation that reallocates on every iteration

Building a string with `+=` inside a loop, with no upfront size estimate, means the buffer grows
by repeated reallocation instead of being sized once. `docs/measurements/2026-08-21-clippy-levels.md`
records this as defect 2, caught by no clippy level.

```rust
// bad-behavior
/// Joins `words` into one space-separated line.
pub fn join_words(words: &[&str]) -> String {
    let mut result = String::new();
    for word in words {
        result += word;
        result += " ";
    }
    result
}
```

`String::with_capacity`, sized from the inputs before the loop starts, turns the same loop into a
single allocation followed by pure appends:

```rust
// good
/// Joins `words` into one space-separated line.
pub fn join_words(words: &[&str]) -> String {
    let capacity = words.iter().map(|word| word.len() + 1).sum();
    let mut result = String::with_capacity(capacity);
    for word in words {
        result.push_str(word);
        result.push(' ');
    }
    result
}
```

Both versions produce the same output. The difference is only how many times the buffer moved to
grow. That difference is invisible to a lint that checks one call site at a time rather than the
shape of an entire loop.

## Collecting into a `Vec` immediately iterated again

`.collect::<Vec<_>>()` followed immediately by `.iter()` allocates a whole intermediate `Vec` to
walk it once and throw it away. `docs/measurements/2026-08-21-clippy-levels.md` records this as
defect 4, caught by no clippy level.

```rust
// bad-behavior
/// Doubles every value in `values` and sums the result.
pub fn sum_doubled(values: &[i32]) -> i32 {
    values.iter().map(|value| value * 2).collect::<Vec<_>>().iter().sum()
}
```

Dropping the `collect` and its matching `.iter()` leaves one lazy chain instead of an allocation
in the middle of it:

```rust
// good
/// Doubles every value in `values` and sums the result.
pub fn sum_doubled(values: &[i32]) -> i32 {
    values.iter().map(|value| value * 2).sum()
}
```

Both compile clean under clippy pedantic and produce the same total. Because clippy has no lint for
a wasted intermediate `Vec`, this plugin's `ast-grep/sgconfig.yml` (`rust-collect-then-iterate`)
catches `.collect::<Vec<_>>().iter()` structurally.

## A panic that isn't a call to `unwrap` or `expect`

`clippy::missing_panics_doc`, part of pedantic, catches an undocumented `unwrap()` or `expect()`
in a public function. That is how defect 5 in the corpus gets caught. But it does not catch every
way a function can panic.

Indexing past a slice's end panics too. `docs/measurements/2026-08-21-clippy-levels.md` records
that case as defect 10, caught by no default/pedantic/nursery clippy level, including
`missing_panics_doc`. This plugin's tightened `strict-lints.toml` enables the restriction lint
`clippy::indexing_slicing`, so the shipped gate now rejects it deterministically:

```rust
// bad-gate
/// Returns the first element of `values`.
pub fn first(values: &[i32]) -> i32 {
    values[0]
}
```

Call this with an empty slice and it panics. On a project without `strict-lints.toml`, no pedantic
lint warns you; with `strict-lints.toml`, `clippy::indexing_slicing` catches it at compile time
(paired with `allow-indexing-slicing-in-tests = true` in `clippy.toml`).

As `rust-errors.md` lays out, an empty slice is the caller's input, not a broken invariant inside
this function. The deeper fix isn't a doc comment. It's a signature that stops promising a value
that might not exist:

```rust
// good
/// Returns the first element of `values`, or `None` if it is empty.
pub fn first(values: &[i32]) -> Option<i32> {
    values.first().copied()
}
```

Adding `# Panics` to the first version would satisfy `missing_panics_doc`, if the lint fired here.
It doesn't fire here at all. And even where it does fire, on an `unwrap()`, documenting a panic
only describes the defect instead of removing it.

`first` returning `Option` removes the panic entirely. `rust-errors.md` makes the same structural
move for its own panicking example, `parse_timeout`, though that fix returns a `Result` rather
than an `Option`. Both replace a signature that promises a value with one that admits the value
might not be there.

## `Arc<Mutex<T>>` around work that never leaves one thread

`Arc<Mutex<T>>` is for state that is genuinely shared and mutated by more than one thread. Reached
for around a value that only one thread ever touches, it adds lock contention for no reason — the
value never needed to be shared at all. `docs/measurements/2026-08-21-clippy-levels.md` records
this as defect 13, caught by no clippy level.

```rust
// bad-behavior
use std::sync::{Arc, Mutex};

/// Collects every even value out of `values`.
pub fn collect_evens(values: &[u32]) -> Vec<u32> {
    let accumulator = Arc::new(Mutex::new(Vec::new()));
    for value in values.iter().copied().filter(|value| *value % 2 == 0) {
        if let Ok(mut guard) = accumulator.lock() {
            guard.push(value);
        }
    }
    accumulator.lock().map_or_else(|_| Vec::new(), |guard| guard.clone())
}
```

Nothing here ever spawns a second thread. The lock and the reference count exist to guard a value
that was never at risk of concurrent access. Locking it on every push adds overhead that buys
nothing. An owned `Vec`, built and returned directly, does the same job with no lock at all:

```rust
// good
/// Collects every even value out of `values`.
pub fn collect_evens(values: &[u32]) -> Vec<u32> {
    values.iter().copied().filter(|value| *value % 2 == 0).collect()
}
```

`rust-async.md` covers the same reflex at length, including the honest case where `Arc<Mutex<T>>`
is the right tool: state genuinely shared across threads with no single moment to hand a result
off. This version has no threads in it at all, so it never reaches that case.

## A quadratic scan where a lookup structure would do

Scanning one collection with `.contains()` inside a loop over another turns a linear amount of
work into a quadratic one. Every element of the outer collection walks the entire inner one.
`docs/measurements/2026-08-21-clippy-levels.md` records this as defect 14, caught by no clippy
level.

```rust
// bad-behavior
/// Counts how many values in `a` also appear in `b`.
pub fn count_shared(a: &[i32], b: &[i32]) -> usize {
    let mut count = 0;
    for x in a {
        if b.contains(x) {
            count += 1;
        }
    }
    count
}
```

Building a lookup structure out of `b` once, before the loop, turns each membership check from a
scan of `b` into a near-constant-time lookup:

```rust
// good
use std::collections::HashSet;

/// Counts how many values in `a` also appear in `b`.
pub fn count_shared(a: &[i32], b: &[i32]) -> usize {
    let lookup: HashSet<i32> = b.iter().copied().collect();
    a.iter().copied().filter(|value| lookup.contains(value)).count()
}
```

Both versions return the same count for the same inputs. Clippy has no cost model for how a
collection's `.contains()` scales. It cannot see that the first version's cost grows with the
product of the two slices' lengths, while the second's grows with their sum.

## A `Result` discarded instead of handled

Binding a fallible call's result to `_` throws away whatever error it carried, silently. The
call still runs, but nothing downstream (not the caller, not a log, not even a comment) learns
whether it succeeded. `docs/measurements/2026-08-21-clippy-levels.md` records this as defect 15,
caught by no default/pedantic/nursery clippy level. This plugin's tightened `strict-lints.toml`
enables `clippy::let_underscore_must_use`, so the shipped gate now rejects it deterministically:

```rust
// bad-gate
/// Writes `data` to `path`.
pub fn save(path: &str, data: &[u8]) {
    let _ = std::fs::write(path, data);
}
```

Propagating the `Result` (returning it rather than discarding it) hands the failure to whichever
caller is positioned to act on it. Clippy pedantic's `missing_errors_doc` (the same lint that
catches defect 9 in the corpus) requires the `# Errors` section documenting when:

```rust
// good
/// Writes `data` to `path`.
///
/// # Errors
///
/// Returns an error if the write to `path` fails.
pub fn save(path: &str, data: &[u8]) -> std::io::Result<()> {
    std::fs::write(path, data)
}
```

If a `Result` truly must be dropped, pair `let _ = ...` with an explicit
`#[expect(clippy::let_underscore_must_use, reason = "...")]` so the decision and its reason are
checked by the gate instead of silently discarded.

## A note on `float_cmp` and function names

Float equality looked like an eighth entry for this document, at first. `docs/measurements/2026-08-21-clippy-levels.md`
first recorded defect 8 (comparing two `f64` values with `==`) as caught by no clippy level, the
same as the seven defects above. That record was wrong. Its "A naming-based false negative in
defect 8" section explains what happened: clippy pedantic's `float_cmp` lint does catch this
comparison. It does not fire inside a function whose name starts or ends with the segment
`eq`.

The two functions below do the identical, wrong thing. One is named `values_eq` and passes the
gate clean. The other is named `compare_values` and fails it:

```rust
// bad-behavior
/// Reports whether `current` and `target` are exactly equal.
pub fn values_eq(current: f64, target: f64) -> bool {
    current == target
}
```

```rust
// bad-gate
/// Reports whether `current` and `target` are exactly equal.
pub fn compare_values(current: f64, target: f64) -> bool {
    current == target
}
```

Nothing about the comparison changed between the two functions above. Only the name did. That
makes this a naming-based suppression of one specific lint, not a general blind spot the way the
seven defects above are: `float_cmp` does catch float equality, in every case tested here except a
function named like an equality helper.
