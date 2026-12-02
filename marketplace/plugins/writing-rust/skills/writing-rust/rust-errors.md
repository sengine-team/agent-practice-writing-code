# Errors: thiserror, anyhow, and when to panic

Use `thiserror` for a library's errors and `anyhow` for a binary's, because the two have different
callers.

A library's caller is code: it branches on what happened. It matches an error's variant and picks
a different recovery per case — retry, prompt for a missing field, fall back to a default.

A binary's caller is a person at a terminal. Nothing downstream of `main` matches on the failure;
it needs one message and a nonzero exit.

`thiserror` gives a library named variants its callers can match on. `anyhow` lets a binary's top
level report an error without carrying a type nobody downstream needs to name.

**A note on what compiles here.** This plugin's test harness checks every marked code block
against a real compiler. But it writes no `[dependencies]` section into the crates it generates,
so an external crate never resolves. `thiserror` and `anyhow` are both external crates, so every
block that touches either is marked `illustrative`: checked for valid syntax only, never compiled
or run.

A helper attribute like `#[error(...)]` or `#[source]` only becomes valid syntax once its derive
macro expands. An unresolved crate never expands its macro. Keeping such an attribute in an
illustrative block would turn a coded, tolerated "unresolved crate" error into an uncoded
"unrecognized attribute" error instead. The affected examples below leave those attributes out of
the compiled skeleton and name them in a comment.

Every behavioral claim next to an `illustrative` block instead rests on a real, verified run in a
scratch crate outside this plugin's shipped gate. That scratch crate was built and run on this
machine under rustc 1.98.0.

## `thiserror` gives a library matchable variants

`thiserror`'s derive macro writes `Display`, `Error`, and (with `#[from]`) `From` conversions for
a hand-written enum. That lets a library expose exactly the variants its callers need to match on,
without hand-writing that boilerplate.

The example below leaves `#[error("...")]` and `#[source]` out of the compiled skeleton and names
them in a comment instead, for the reason described above:

```rust
// illustrative
use std::path::PathBuf;
use thiserror::Error;

// A real crate writes `#[error("missing required field `{field}`")]` above
// this variant and `#[error("could not read config file {path:?}")]` plus
// `#[source]` on the `source` field of the next one. Both attributes need
// the derive macro to expand before they parse, which needs the crate
// resolved, which this offline harness cannot do — so this skeleton shows
// the shape without them.
#[derive(Debug, Error)]
pub enum ConfigError {
    MissingField { field: &'static str },
    Read { path: PathBuf, source: std::io::Error },
}

/// Reports a short, user-facing description for `err`.
///
/// A library caller matches on the enum's variants to decide how to react:
/// retry, prompt for the missing field, or give up.
pub fn describe(err: &ConfigError) -> &'static str {
    match err {
        ConfigError::MissingField { .. } => "fill in the missing field and retry",
        ConfigError::Read { .. } => "check the file path and permissions",
    }
}
```

A scratch crate outside this plugin's shipped gate restored both omitted attributes, with
`thiserror = "2.0.20"` as a genuine dependency. It built and ran clean under rustc 1.98.0 on this
machine. That is the same technique `rust-serde.md` and `rust-unsafe.md` each use to check a claim
this offline harness cannot check on its own.

```text
$ cargo run --quiet
display: missing required field `port`
debug: MissingField { field: "port" }
source: None
describe: fill in the missing field and retry
display: could not read config file "/etc/app.toml"
debug: Read { path: "/etc/app.toml", source: Os { code: 2, kind: NotFound, message: "No such file or directory" } }
source display: No such file or directory (os error 2)
describe: check the file path and permissions
chain: [0] could not read config file "/etc/app.toml" [1] No such file or directory (os error 2)
```

Both `#[error("...")]` strings interpolate exactly as written. The backticked `{field}` in the
first becomes `` `port` ``, and `{path:?}` in the second becomes the `PathBuf`'s `Debug` form,
`"/etc/app.toml"`.

`#[source]` does what it promises, too. `source()` on the `Read` variant returns the wrapped
`io::Error`. Walking the chain reaches both the wrapper's message and the underlying `No such file
or directory` in turn. An `anyhow`-based reporter uses that same technique.

`describe` is the point of deriving `thiserror::Error` in the first place. A caller matches on
`ConfigError::MissingField` versus `ConfigError::Read` and reacts differently to each — something
no amount of string formatting on a single opaque error type could offer.

`#[from]` additionally generates a `From` conversion, on top of the `Display` and `Error` impl
every variant already gets from the derive. That is a distinct mechanism from `#[source]`: a real
version of the skeleton uses `#[source]`, which wires `source()` but generates no `From` impl.

A second enum in the same scratch crate wraps a `std::num::ParseIntError` behind `#[from]` instead,
isolating the `From`-generation behavior. The only way `?` can convert that `ParseIntError` into
the enum's own type is if `#[from]` really did generate `From<ParseIntError>` for it.

```text
$ cargo run --quiet
from display: parse failed: invalid digit found in string
from debug: Parse(ParseIntError { kind: InvalidDigit })
from source: Some(ParseIntError { kind: InvalidDigit })
```

That confirms both halves of the intro's claim. `#[from]` sets `source()` exactly like `#[source]`
does, and it additionally supplies the `From` impl that let `?` compile in the first place.

## `anyhow` lets a binary report without a matching type

A binary's `main` does not match on its own errors — it reports them and exits.

`anyhow::Result` erases the concrete error type behind one boxed trait object. `.with_context()`
attaches a human-readable step description as errors propagate up through `?`, with no matching
enum variant for the caller to ever inspect:

```rust
// illustrative
use anyhow::{Context, Result};

fn load_config(path: &str) -> Result<String> {
    std::fs::read_to_string(path).with_context(|| format!("reading config at {path}"))
}

fn main() -> Result<()> {
    let contents = load_config("app.toml")?;
    println!("{contents}");
    Ok(())
}
```

This block is also `illustrative` for the same reason as the one above: `anyhow` is an external
crate the harness cannot resolve. Unlike the `thiserror` block, nothing here trips the
unrecognized-attribute problem. `.with_context()` is an ordinary method call, so an unresolved
`anyhow` produces only coded errors (an unresolved import, then no such method), which
`illustrative` tolerates.

This section's claims rest on a real, verified run too: a scratch crate with `anyhow = "1.0.104"`
as a genuine dependency. It ran the exact functions shown above against a `load_config("app.toml")`
call, where `app.toml` does not exist, under the same rustc 1.98.0 used for the `thiserror` crate
above.

```text
$ cargo run --quiet
display: reading config at app.toml
alternate: reading config at app.toml: No such file or directory (os error 2)
debug: reading config at app.toml

Caused by:
    No such file or directory (os error 2)
--- chain ---
[0] reading config at app.toml
[1] No such file or directory (os error 2)
```

Plain `Display` (`{err}`) shows only `.with_context()`'s own message, "reading config at
app.toml" — no matching enum variant anywhere in sight, exactly as the paragraph above claims.

The underlying `io::Error` is still reachable, though not through that plain format. The alternate
formatter (`{:#}`) appends it after a colon, `{:?}` prints it under a `Caused by:` section, and
`.chain()` walks it explicitly, link by link. All three reach the same two-link history
`with_context` built. That is the same behavior the "Keeping the cause reachable through `source`,
and losing it" section below describes for `anyhow`'s `Context` and `{:#}` formatting.

## Keeping the cause reachable through `source`, and losing it

A wrapper error that keeps its cause reachable through `std::error::Error::source` lets `anyhow`'s
`Context`, `{:#}` formatting, and any other chain-walking reporter print the entire history of
what went wrong. `source` returns `Option<&(dyn Error + 'static)>`.

`thiserror`'s `#[source]` (or `#[from]`) wires this up automatically — the same attribute the
skeleton above left out. A hand-rolled type has to implement `source` itself, and it is easy to
forget:

```rust
// good
# use std::error::Error;
# use std::fmt;
# #[derive(Debug)]
# pub struct ConfigError {
#     input: String,
#     source: std::num::ParseIntError,
# }
# impl fmt::Display for ConfigError {
#     fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
#         write!(f, "could not parse `{}` as a port number", self.input)
#     }
# }
# impl Error for ConfigError {
#     fn source(&self) -> Option<&(dyn Error + 'static)> {
#         Some(&self.source)
#     }
# }
/// Parses a TCP port number from `input`.
///
/// # Errors
///
/// Returns [`ConfigError`] if `input` is not a valid decimal integer. The
/// original [`std::num::ParseIntError`] stays attached as the source, so a
/// caller printing the chain sees both this wrapper and the underlying parse
/// failure.
pub fn parse_port(input: &str) -> Result<u16, ConfigError> {
    input.parse().map_err(|source| ConfigError {
        input: input.to_owned(),
        source,
    })
}
```

The version below looks nearly identical from the call site (same signature, same general
wording). But it flattens the underlying `ParseIntError` into a string at construction time
instead of keeping it as a typed field, so `source` has nothing left to return.

Clippy pedantic catches none of this: the type still implements `Error` correctly, `Display`
still produces a sensible message, and the crate still compiles clean.

The only symptom shows up downstream. An `anyhow`-based reporter that walks the chain to print
every step now stops after one line, because there is no next link to follow:

```rust
// bad-behavior
# use std::fmt;
# #[derive(Debug)]
# pub struct ConfigError {
#     message: String,
# }
# impl fmt::Display for ConfigError {
#     fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
#         write!(f, "{}", self.message)
#     }
# }
# impl std::error::Error for ConfigError {}
/// Parses a TCP port number from `input`.
///
/// # Errors
///
/// Returns [`ConfigError`] if `input` is not a valid decimal integer.
pub fn parse_port(input: &str) -> Result<u16, ConfigError> {
    input.parse().map_err(|source| ConfigError {
        message: format!("could not parse `{input}` as a port number: {source}"),
    })
}
```

Both blocks above build clean under this plugin's clippy pedantic gate. The difference is not
something a lint can see — it is only visible by reading the type and asking whether `source`
has anything to return.

## When a panic is the right call

A panic says "this program has a bug," not "the caller handed something invalid." A broken
internal invariant (a state the type's own methods should have made impossible) is worth a
panic. The alternative is silently returning a nonsensical value while the real bug goes
unnoticed.

A bad user input is never worth a panic; it is worth a `Result`, because the caller supplied it
and is the one who can act on being told it was wrong.

`NonEmptyStack` below promises, through its own API, that it is never empty: the only constructor
takes a first element, and nothing removes items. `top` panics if that promise is ever broken, but
reaching that panic means a bug exists inside `NonEmptyStack` itself, not that a caller passed bad
input:

```rust
// good
/// A stack that is never empty once constructed.
pub struct NonEmptyStack<T> {
    items: Vec<T>,
}

impl<T> NonEmptyStack<T> {
    /// Creates a stack containing `first`.
    pub fn new(first: T) -> Self {
        Self { items: vec![first] }
    }

    /// Pushes `item` onto the stack.
    pub fn push(&mut self, item: T) {
        self.items.push(item);
    }

    /// Returns the top item.
    ///
    /// # Panics
    ///
    /// Never panics through the public API: `items` starts with one element
    /// and only ever grows. A panic here means the invariant broke inside
    /// this type, not that a caller passed bad input, so it surfaces the bug
    /// immediately instead of returning a nonsensical default.
    pub fn top(&self) -> &T {
        self.items
            .last()
            .expect("NonEmptyStack invariant violated: items is empty")
    }
}
```

The function below panics for the opposite reason: `input` comes straight from outside the
program, and any string that is not a valid `u32` reaches `.unwrap()`. That is bad input, not a
broken invariant, so this should have returned a `Result` instead of panicking.

Clippy pedantic's `missing_panics_doc` still flags it — a public function that can panic needs a
`# Panics` section, same as the one above has:

```rust
// bad-gate
/// Parses a timeout in seconds from `input`.
pub fn parse_timeout(input: &str) -> u32 {
    input.parse().unwrap()
}
```

Adding a `# Panics` section here would make clippy stop complaining, but that only proves the lint
checks for a missing doc comment, not for the underlying design mistake. The fix that matters
is returning `Result<u32, ParseIntError>` and letting the caller decide what to do with
bad input — the same shape as `parse_port` above.

## Document every fallible function with `# Errors`

Every public function that returns a `Result` needs a `# Errors` section explaining when it
returns `Err`. This plugin's defect corpus lists `clippy::missing_errors_doc` as one of the ten
defects clippy pedantic catches, per the measurements in
`docs/measurements/2026-08-21-clippy-levels.md` (in the source repository, not the installed
plugin). A reader who writes a public fallible function
without one hits this lint on the very first `cargo clippy` run. The wrong form:

```rust
// bad-gate
# #[derive(Debug)]
# pub struct DivideByZeroError;
# impl std::fmt::Display for DivideByZeroError {
#     fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
#         write!(f, "cannot divide by zero")
#     }
# }
# impl std::error::Error for DivideByZeroError {}
/// Divides `numerator` by `denominator`.
pub fn checked_divide(numerator: i64, denominator: i64) -> Result<i64, DivideByZeroError> {
    if denominator == 0 {
        return Err(DivideByZeroError);
    }
    Ok(numerator / denominator)
}
```

The right form adds the section, naming every condition that produces `Err` — and there are two,
not one. `numerator / denominator` panics with "attempt to divide with overflow" at
`i64::MIN / -1`: `i64::MIN`'s magnitude has no positive `i64` counterpart, so the mathematical
result does not fit the return type, and integer division panics on overflow in both debug and
release builds, unlike `+` or `*`, which only panic in debug. A function named `checked_divide`
that still panics on some input is not checked. Using `i64::checked_div`, which reports
overflow the same way it already reports division by zero, fixes the defect instead of documenting
around it:

```rust
// good
# use std::fmt;
#[derive(Debug)]
pub enum DivideError {
    DivisionByZero,
    Overflow,
}

impl fmt::Display for DivideError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            DivideError::DivisionByZero => write!(f, "cannot divide by zero"),
            DivideError::Overflow => write!(f, "division overflows i64"),
        }
    }
}

impl std::error::Error for DivideError {}

/// Divides `numerator` by `denominator`.
///
/// # Errors
///
/// Returns [`DivideError::DivisionByZero`] if `denominator` is zero, or
/// [`DivideError::Overflow`] if the division overflows `i64` (as with
/// `i64::MIN / -1`).
pub fn checked_divide(numerator: i64, denominator: i64) -> Result<i64, DivideError> {
    numerator.checked_div(denominator).ok_or(if denominator == 0 {
        DivideError::DivisionByZero
    } else {
        DivideError::Overflow
    })
}
```
