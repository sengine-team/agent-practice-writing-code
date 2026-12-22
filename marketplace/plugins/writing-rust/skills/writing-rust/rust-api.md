# Public API: naming, semver, feature flags, and the doctest contract

A crate's public API is a promise made to callers who will never read its source. Five things
carry that promise:

- what a method name implies about cost
- what a version bump is allowed to break
- what a feature flag is allowed to change
- which return values must be checked
- which examples the compiler proves still work

Every claim below is checked against a real compiler run, not asserted from memory of how Rust is
supposed to behave.

## `as_`, `to_`, and `into_` say what a conversion costs before a caller reads its body

Three prefixes carry a promise about cost and ownership that the type signature alone does not
make obvious:

- **`as_*` borrows and returns a borrow.** It takes `&self` and returns a reference into the
  receiver, or a cheap reinterpretation of it. No allocation, no copy. `str::as_bytes` is the
  standard-library example: the same bytes, viewed differently.
- **`to_*` borrows and returns something new.** It takes `&self` but returns an owned,
  independent value — usually built by allocating and copying. `str::to_uppercase` allocates a
  new `String`; the receiver is untouched and still usable afterward.
- **`into_*` consumes.** It takes `self` by value and moves data out of it, leaving the
  caller with nothing to call it on again. The Rust API Guidelines rate its cost "Variable," not
  free: `String::into_bytes` hands over the receiver's own buffer with no allocation, but
  `BufWriter::into_inner` can be expensive, because extracting the underlying writer requires
  "a potentially expensive flush of any buffered data" first (the guidelines' own wording), and
  `Vec::into_boxed_slice` can reallocate, when the vector's capacity does not already match its
  length. `into_*` promises ownership transfer, not a free one.

A reader who mixes these up writes code that looks fine and costs the wrong thing. They might call
what they assume is a cheap view and get a hidden allocation, or call what they assume borrows and
lose the value they still needed. The three methods below follow the convention, each correctly:

```rust
// good
pub struct Wrapper(String);

impl Wrapper {
    /// Borrows the inner string. Cheap: no allocation, no copy.
    #[must_use]
    pub fn as_str(&self) -> &str {
        &self.0
    }

    /// Builds a new, independent, uppercased copy. Allocates.
    #[must_use]
    pub fn to_uppercase(&self) -> String {
        self.0.to_uppercase()
    }

    /// Consumes `self` and hands back the inner `String`. A move, not a copy.
    #[must_use]
    pub fn into_inner(self) -> String {
        self.0
    }
}
```

The Rust API Guidelines document this convention, and clippy ships a lint for it,
`clippy::wrong_self_convention`, that is supposed to flag a `self`-consuming `as_str` or a
`&self`-borrowing `into_inner`. On a public method, in this plugin's shipped toolchain, it does
not fire, verified directly against the exact gate this plugin ships, `-D warnings` alone:

```text
$ cargo clippy --manifest-path naming/Cargo.toml -- -D warnings
    Checking naming v0.1.0 (naming)
    Finished `dev` profile [unoptimized + debuginfo] target(s) in 0.07s
```

The lint is silenced the moment the method it would flag is `pub`. No error, no warning, exit 0,
on a method named `as_i32` that takes `self` by value on a non-`Copy` struct — the same shape the
lint's own upstream test fixture uses as a should-fire example. That silence is not the lint
failing to work: clippy is declining to suggest a change that would break the public API it is
looking at. The behavior has its own name, `avoid-breaking-exported-api`, a `clippy.toml` setting
that defaults to `true` and whose documented effect is to "suppress lints whenever the suggested
change would cause breakage for other crates." `wrong_self_convention` is on the list of lints it
gates, alongside `unused_self`, `unnecessary_wraps`, and over a dozen others. Changing a public
method's `self` parameter is exactly the kind of signature change a downstream caller cannot
absorb silently, the same breakage the semver section below spends a whole section on. Rewriting
the convention example above as a *private* method, with no `clippy.toml` at all, restores the
warning immediately: privacy is what changes, nothing else.

```text
$ cargo clippy --manifest-path naming/Cargo.toml -- -D warnings
    Checking naming v0.1.0 (naming)
error: methods called `as_*` usually take `self` by reference or `self` by mutable reference
 --> src/lib.rs:4:15
  |
4 |     fn as_i32(self) -> i32 {
  |               ^^^^
  |
  = help: consider choosing a less ambiguous name
  = help: for further information visit https://rust-lang.github.io/rust-clippy/rust-1.98.0/index.html#wrong_self_convention
  = note: `-D clippy::wrong-self-convention` implied by `-D warnings`
  = help: to override `-D warnings` add `#[allow(clippy::wrong_self_convention)]`

error: could not compile `naming` (lib) due to 1 previous error
```

There is a remedy for the public case too, and it is one configuration line, not a rewrite: a
`clippy.toml` next to the crate's `Cargo.toml`, setting `avoid-breaking-exported-api = false`.
That is a threshold-style setting, not a lint level, so it belongs in `clippy.toml`, never in the
`[lints.clippy]` table this plugin ships — the same distinction `strict-lints.toml` already draws
between the two files. With that one line present, the same four public methods that compiled
silently a moment ago all fail at once, each with the specific mismatch named:

```text
$ cat clippy.toml
avoid-breaking-exported-api = false

$ cargo clippy --manifest-path naming/Cargo.toml -- -D warnings
    Checking naming v0.1.0 (naming)
error: methods called `as_*` usually take `self` by reference or `self` by mutable reference
 --> src/lib.rs:4:19
  |
4 |     pub fn as_i32(self) -> i32 {
  |                   ^^^^
  |
  = help: consider choosing a less ambiguous name
  = help: for further information visit https://rust-lang.github.io/rust-clippy/rust-1.98.0/index.html#wrong_self_convention
  = note: `-D clippy::wrong-self-convention` implied by `-D warnings`
  = help: to override `-D warnings` add `#[allow(clippy::wrong_self_convention)]`

error: methods with the following characteristics: (`to_*` and `self` type is not `Copy`) usually take `self` by reference
 --> src/lib.rs:8:19
  |
8 |     pub fn to_i32(self) -> i32 {
  |                   ^^^^
  |
  = help: consider choosing a less ambiguous name
  = help: for further information visit https://rust-lang.github.io/rust-clippy/rust-1.98.0/index.html#wrong_self_convention

error: methods called `into_*` usually take `self` by value
  --> src/lib.rs:12:21
   |
12 |     pub fn into_i32(&self) -> i32 {
   |                     ^^^^^
   |
   = help: consider choosing a less ambiguous name
   = help: for further information visit https://rust-lang.github.io/rust-clippy/rust-1.98.0/index.html#wrong_self_convention

error: methods called `is_*` usually take `self` by mutable reference or `self` by reference or no `self`
  --> src/lib.rs:16:20
   |
16 |     pub fn is_zero(self) -> bool {
   |                    ^^^^
   |
   = help: consider choosing a less ambiguous name
   = help: for further information visit https://rust-lang.github.io/rust-clippy/rust-1.98.0/index.html#wrong_self_convention

error: could not compile `naming` (lib) due to 4 previous errors
```

`as_` taking `self` by value, `to_` taking `self` by value, `into_` taking `&self`, `is_` taking
`self` by value: four different wrong shapes, four separate diagnostics, from one setting. This
plugin does not ship that `clippy.toml` line today, so a project pasting only `strict-lints.toml`
gets the same silence on public methods this document first measured. Getting `as_`, `to_`, and
`into_` right on a public item is still worth a reviewer's attention independent of that choice,
the same way several rules in `SKILL.md` §4 rely on a reviewer rather than the gate. But it is not
true that no lint-based remedy exists; it is one line away.

## Semver on public types: a field or a variant is part of the promise

Adding a public field to a struct is a breaking change the moment any caller can construct that
struct with a literal. Every existing call site that builds the struct field-by-field now omits
the new field and fails to compile. This is checkable, not merely assertable, so here it is
checked for real. A small library crate exposes `Config`; a separate consumer crate depends on it
by path. Both built clean on the first pass.

```text
$ cat applib/src/lib.rs
pub struct Config {
    pub host: String,
    pub port: u16,
}

$ cat consumer/src/main.rs
fn main() {
    let cfg = applib::Config {
        host: "localhost".to_string(),
        port: 8080,
    };
    println!("{}:{}", cfg.host, cfg.port);
}

$ cargo build --quiet
$ echo $?
0
```

Adding one field to the library is enough to break that consumer, even though nothing else
changed: no method removed, no type renamed.

```text
$ # applib/src/lib.rs: added `pub timeout_ms: u32,` to Config
$ cargo build
   Compiling applib v0.1.0 (applib)
   Compiling consumer v0.1.0 (consumer)
error[E0063]: missing field `timeout_ms` in initializer of `Config`
 --> consumer/src/main.rs:2:15
  |
2 |     let cfg = applib::Config {
  |               ^^^^^^^^^^^^^^ missing `timeout_ms`

For more information about this error, try `rustc --explain E0063`.
error: could not compile `consumer` (bin "consumer") due to 1 previous error
```

Nothing about that field was a bug fix or a rename; it was a pure addition, and it was still
breaking. A struct that intends to grow new fields without breaking every caller needs one of two
things. Either a constructor function, so callers never see field names at all, or the
`#[non_exhaustive]` treatment below, applied at the struct level.

An enum's variants are part of the same promise. Adding a variant breaks every caller that
matches the enum exhaustively, because the compiler now sees a case that arm list does not cover.
`#[non_exhaustive]`, placed on the enum, changes that. It tells the compiler that this type may
grow more variants later, so *every* match on it from outside the defining crate must carry a
wildcard arm. That includes not only a match written after a new variant lands, but every match,
from the day the attribute is added. That holds even before any variant is added:

```text
$ cat applib/src/lib.rs
#[non_exhaustive]
pub enum Event {
    Connected,
    Disconnected,
}

$ cat consumer/src/main.rs
fn main() {
    let event = applib::Event::Connected;
    match event {
        applib::Event::Connected => println!("connected"),
        applib::Event::Disconnected => println!("disconnected"),
    }
}

$ cargo build
   Compiling applib v0.1.0 (applib)
   Compiling consumer v0.1.0 (consumer)
error[E0004]: non-exhaustive patterns: `_` not covered
  --> consumer/src/main.rs:9:11
   |
 9 |     match event {
   |           ^^^^^ pattern `_` not covered
   |
note: `Event` defined here
  --> applib/src/lib.rs:7:1
   |
 7 | pub enum Event {
   | ^^^^^^^^^^^^^^
   = note: the matched value is of type `Event`
   = note: `Event` is marked as non-exhaustive, so a wildcard `_` is necessary to match exhaustively
```

Adding a wildcard arm is what `#[non_exhaustive]` forces on every downstream matcher, and it is
the only fix. There is no way to opt a specific match back into exhaustiveness from outside the
crate:

```text
$ # consumer/src/main.rs: added a `_ => ...` arm to the match
$ cargo build --quiet
$ echo $?
0
```

Declaring the enum this way, and matching it, both compile inside this plugin's own gate:

```rust
// good
#[non_exhaustive]
pub enum Event {
    Connected,
    Disconnected,
}

// `#[non_exhaustive]` restricts callers outside this crate, not code inside
// it. A match written in the same crate that defines `Event` may still be
// exhaustive with no wildcard arm.
pub fn describe(event: &Event) -> &'static str {
    match event {
        Event::Connected => "connected",
        Event::Disconnected => "disconnected",
    }
}
```

Reach for `#[non_exhaustive]` on a struct or enum whose variant or field set you expect to grow.
Leave it off a type whose shape is part of the contract on purpose, such as a coordinate pair or
a newtype, where a caller matching or constructing it exhaustively is exactly the point.

Every breakage demonstrated above — a new public field, a new enum variant with no
`#[non_exhaustive]` — is what SemVer calls a major bump: `1.2.3` becomes `2.0.0`. An addition that
cannot break an existing caller, such as a new method, a new `#[non_exhaustive]` variant, or a new
optional field behind a builder, is a minor bump instead: `1.2.3` becomes `1.3.0`. Below `1.0.0`,
Cargo's own caret matching moves that same distinction down one field: for a `0.y.z` version, `y`
plays the role `major` plays at `1.0.0` and above, and `z` plays the role `minor` plays there. A
dependency declared as `0.2.3` (Cargo's default caret requirement, equivalent to `^0.2.3`) accepts
`0.2.9` but not `0.3.0` — verified directly against the `semver` crate Cargo itself uses to resolve
requirements, `VersionReq::parse("^0.2.3").matches(&Version::parse("0.3.0"))` returns `false`,
exactly like `^1.2.3` rejects `2.0.0`. Bumping `y` in `0.y.z` is the breaking-change signal a crate
below `1.0.0` has; bumping `z` alone is not.

## A feature flag may only add, because Cargo unifies features across the whole dependency graph

A feature flag's contract is narrower than it looks: turning one on may add an item, but it must
never remove or change one. The reason is not local to the crate that defines the feature. Cargo
builds one dependency graph per compilation. If two crates in that graph depend on the same
library with different feature sets, cargo unions them: every feature either crate asked for is
turned on for the single copy of the library both link against. One crate's choice to enable a
feature becomes every other crate's reality too, silently, because neither crate necessarily knows
the other exists.

That union is only safe because a feature is additive. If enabling a feature could change or
remove existing behavior, the crate that never asked for it would still get the change. That could
happen purely because some unrelated dependency three levels away asked for the feature for its
own reasons. Verified directly: a library exposing one function unconditionally and a second
function behind a `shout` feature, built twice.

```text
$ cat featlib/src/lib.rs
#[must_use]
pub fn greet() -> &'static str {
    "hi"
}

#[cfg(feature = "shout")]
#[must_use]
pub fn greet_loud() -> String {
    greet().to_uppercase()
}
```

A consumer that depends on `featlib` without the feature cannot name `greet_loud` at all — it is
not merely disabled, it does not exist in that build:

```text
$ cat featconsumer/src/main.rs
fn main() {
    println!("{}", featlib::greet());
    println!("{}", featlib::greet_loud());
}

$ cargo build
   Compiling featlib v0.1.0 (featlib)
   Compiling featconsumer v0.1.0 (featconsumer)
error[E0425]: cannot find function `greet_loud` in crate `featlib`
 --> src/main.rs:3:29
  |
3 |     println!("{}", featlib::greet_loud());
  |                             ^^^^^^^^^^ not found in `featlib`
  |
note: found an item that was configured out
 --> featlib/src/lib.rs:8:8
  |
6 | #[cfg(feature = "shout")]
  |       ----------------- the item is gated behind the `shout` feature
7 | #[must_use]
8 | pub fn greet_loud() -> String {
  |        ^^^^^^^^^^
```

Declaring the dependency with the feature turned on compiles clean and runs both functions —
`greet` untouched, `greet_loud` added:

```text
$ # featconsumer/Cargo.toml: featlib = { path = "../featlib", features = ["shout"] }
$ cargo run --quiet
hi
HI
```

Nothing in that second build changed what `greet` returns or how it is called. That is what
"additive only" means in practice: the base API a caller who never touches the feature sees is
identical with the feature on or off. A feature that changed `greet`'s behavior, or removed it,
would break every other crate in the graph that depends on `featlib` without asking for `shout`.
That break would happen the moment anything else in the graph asked for `shout` for an unrelated
reason.

This compiles outside this plugin's own test harness. The harness generates a manifest with no
`[features]` table for any block, so `#[cfg(feature = "...")]` in a generated crate would name a
feature the manifest never declares. The block above is `illustrative` for that reason alone, the
same limitation `rust-serde.md` and `rust-cli.md` describe for an unresolvable external crate:

```rust
// illustrative
#[must_use]
pub fn greet() -> &'static str {
    "hi"
}

#[cfg(feature = "shout")]
#[must_use]
pub fn greet_loud() -> String {
    greet().to_uppercase()
}
```

## `#[must_use]`, and the one lint that will not tell you where it belongs

`#[must_use]` on a function makes discarding its return value a compiler error under `-D
warnings` — not a clippy lint, a built-in rustc one, `unused_must_use`. Verified directly:

```rust
// bad-gate
#[must_use]
pub fn compute(x: i32) -> i32 {
    x + 1
}

pub fn call_it() {
    compute(1);
}
```

```text
error: unused return value of `compute` that must be used
 --> src/lib.rs:7:5
  |
7 |     compute(1);
  |     ^^^^^^^^^^
  |
  = note: `-D unused-must-use` implied by `-D warnings`
```

Using the value instead, even trivially, satisfies it:

```rust
// good
#[must_use]
pub fn compute(x: i32) -> i32 {
    x + 1
}

pub fn call_it() -> i32 {
    compute(1) + 1
}
```

The attribute earns its place on a function whose entire job is producing a value with no other
effect, where discarding that value can never be intentional. That covers a query, a conversion, a
constructor that does not register itself anywhere, or a terminal builder method like `build()`.
It does not belong on a function whose side effect is the point and the return value is a bonus.
`Vec::push` does not return `()` by accident: a caller ignoring the new length is the common case,
not a bug.

Clippy has a lint that is supposed to find these candidates for you,
`clippy::must_use_candidate`. But this plugin's own shipped `strict-lints.toml` allows it. The
table's own comment names the reason:

```toml
# docs/measurements/2026-08-21-clippy-levels.md: fired on 15 of the 17 corpus
# functions in every pedantic-or-above run and is recorded there as corpus-wide noise, excluded
# from every defect's attribution because it flags nearly any small, side-effect-free function
# rather than anything this skill tells you to fix. Confirmed again here: it also fires on a
# two-line `pub fn add` fixture crate with no defect in it at all, and it forces an unnatural
# `#[must_use]` onto plain documentation examples.
must-use-candidate = { level = "allow", priority = 0 }
```

That allow is real, and it is easy to verify what it silences. Pedantic alone, without the shipped
table's allow entry, flags the same ordinary function used above the moment it lacks the
attribute:

```text
$ cargo clippy --manifest-path naming/Cargo.toml -- -W clippy::pedantic
warning: this function could have a `#[must_use]` attribute
 --> src/lib.rs:1:8
  |
1 | pub fn compute(x: i32) -> i32 {
  |        ^^^^^^^
  |
  = note: `-W clippy::must-use-candidate` implied by `-W clippy::pedantic`
help: add the attribute
  |
1 + #[must_use]
2 | pub fn compute(x: i32) -> i32 {
```

That is the correct suggestion here (`compute` really is a must-use candidate), but the table
turns this warning off everywhere, for every function, correct candidate or not. This plugin's own
gate will never tell you where `#[must_use]` belongs. Apply the judgment rule from three
paragraphs up by hand: side effect or none, and if none, would ignoring the result ever be
reasonable. A lint that is silenced everywhere is not evidence either way about a given function.

## A doctest is the one example a reader cannot let go stale by accident

Every other example in a crate's documentation is prose a maintainer might forget to update. A
doctest is compiled and run by `cargo test`, so it cannot drift from what the function does
without the test suite catching it. `rust-testing.md` covers the mechanics of that — how
`cargo test` runs a doctest and `cargo clippy --all-targets` never does, and how a hidden `# `
line keeps setup out of the rendered example. The point here is different. A doctest on a public
item is not a nicety on top of the API. It is part of the contract that item makes, checked the
same way a type signature is checked.

A plain comment describing `into_inner`'s behavior could say anything, updated or not, and nothing
would notice if it went stale. The doctest below cannot. It is the exact call a downstream user
would write, compiled against the real crate name. It fails the moment `into_inner`'s
behavior stops matching what it claims.

```rust
// good slug=rust_api_wrapper_contract
/// A thin wrapper around an owned `String`.
pub struct Wrapper(String);

impl Wrapper {
    /// Wraps `value`.
    #[must_use]
    pub fn new(value: String) -> Self {
        Self(value)
    }

    /// Consumes `self` and hands back the inner `String`.
    ///
    /// # Examples
    ///
    /// ```
    /// # use rust_api_wrapper_contract::Wrapper;
    /// let wrapper = Wrapper::new(String::from("hi"));
    /// let inner = wrapper.into_inner();
    /// assert_eq!(inner, "hi");
    /// ```
    #[must_use]
    pub fn into_inner(self) -> String {
        self.0
    }
}
```

Change `into_inner`'s body to return something other than the wrapped value (swap in a clone that
uppercases it, say), and this example does not silently keep claiming the old behavior. `cargo
test --doc` fails, in the same run that catches every other test, because the compiled example and
the function it documents have to agree. A public method with no doctest at all keeps that promise
in prose only, which is exactly the promise nothing enforces.
