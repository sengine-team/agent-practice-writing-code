# Rust versions, editions, and MSRV

Two different questions get conflated under "what Rust version do I need": which edition does a
crate opt into, and which compiler version does it require. They are not the same axis.

**An edition is opt-in per crate and changes syntax and defaults.** A crate declares its edition
in its own `Cargo.toml`. Editions exist so the language can change a default without breaking
every crate that already compiles: reserve a new keyword, tighten a safety requirement, change
how a closure captures a field. A workspace can mix a 2018-edition crate with a 2024-edition
crate. Cargo compiles each crate against the rules it asked for, and they still link together.

**A version floor changes what compiles at all, on every edition.** The compiler that turns source
into object code is not negotiated per crate the way an edition is. If a construct did not exist in
rustc 1.74, no `edition` key makes rustc 1.74 understand it. The edition and the version floor are
independent knobs. A reader who has only ever seen the edition key can mistake a version-gated
feature for an edition-gated one.

The `let-else` construct below demonstrates the difference concretely: it needs rustc 1.65, and
setting the crate's edition back to 2021 changes nothing about that requirement.

```rust
// good edition=2021
fn main() {
    let Some(value) = Some(3) else { return };
    println!("{value}");
}
```

An `unsafe extern` block demonstrates a case that is both: whether the block is *required* to
carry `unsafe` is edition-gated, but whether the `unsafe extern` syntax is *accepted* at all has
its own version floor, independent of edition — see the table below for that floor. The block
below, with a plain (non-`unsafe`) `extern "C"` block, compiles under edition 2021 on rustc
1.98.0.

```rust
// good edition=2021
extern "C" {
    fn abs(input: i32) -> i32;
}

fn main() {
    // SAFETY: `abs` has no preconditions beyond a valid i32 argument.
    let value = unsafe { abs(-4) };
    println!("{value}");
}
```

Under edition 2024, that same plain `extern "C"` block is a hard compile error: "extern blocks
must be unsafe". Edition 2024 tightened the default rule that every FFI declaration must be
wrapped in `unsafe extern`, so the safety obligation is visible at the block, not only at each
call site.

Measured directly: this exact plain `extern "C"` block, unchanged, compiles under
`edition = "2021"` and fails to compile under `edition = "2024"` on the same rustc 1.98.0 binary.

The fixed version below adds `unsafe` to the `extern` block. It compiles under both editions on
that same rustc 1.98.0 binary, confirming that within that one binary it is the edition default
that changed, not the compiler's capability. That does not hold across binaries: the `unsafe
extern` syntax itself has a version floor, so the same fixed block fails on an older-enough
toolchain regardless of edition — see below.

```rust
// good
unsafe extern "C" {
    fn abs(input: i32) -> i32;
}

fn main() {
    // SAFETY: `abs` has no preconditions beyond a valid i32 argument.
    let value = unsafe { abs(-4) };
    println!("{value}");
}
```

Measured directly: this identical `unsafe extern "C"` block, under edition 2021, fails on rustc
1.74.0 with `error: extern block cannot be declared unsafe` and compiles clean on rustc 1.98.0.
The syntax's own version floor is 1.82.0 — RFC 3484's stabilization, per that release's notes —
independent of which edition requires it. A crate on edition 2021 whose `rust-version` sits below
1.82 breaks the MSRV check described below the moment it adopts this fixed form, even though
edition 2021 never requires `unsafe extern` at all.

## The MSRV promise

`rust-version` in `Cargo.toml` is a promise to consumers of the crate: "this crate builds on this
version or newer." It is not enforced by writing it down — nothing stops a contributor from using
a newer construct unless something checks the promise against that older toolchain.

The check is:

```
cargo +<msrv> check --lib --bins --all-features
```

This deliberately covers the library and binary targets only. It leaves out tests, benches, and
examples, because those targets can pull in dev-dependencies that the crate's own `rust-version`
promise says nothing about. A dev-dependency is free to require a newer compiler than the crate it
tests. Running `--all-targets` against the MSRV toolchain would fail on a dev-dependency's floor,
not on anything the crate's own promise covers, so the MSRV check does not run it.

A `rust-version` key with no corresponding check is a claim nobody has verified. Skip the check
only when the crate declares no `rust-version` at all — there is no promise to verify in that case.

```toml
[package]
name = "widget"
version = "0.1.0"
edition = "2021"
rust-version = "1.74"
```

## Version floors by construct

Every row below was checked directly against this plugin's two installed toolchains, rustc 1.74.0
(the MSRV toolchain) and rustc 1.98.0 (the pinned toolchain), with the exact stabilization
boundary for a construct whose floor sits above 1.74 taken from published Rust release notes
rather than tested against every intermediate release. `let-else` is the one exception: its 1.65
floor sits below both installed toolchains, so only the "compiles on 1.74.0" half could be checked
directly, as that row notes.

| Construct | Minimum version | Failure mode on an older toolchain | Workaround |
| --- | --- | --- | --- |
| `let-else` | 1.65 | Parse error: an older compiler does not recognize the `else` clause on a `let` statement. Compiles on 1.74.0; below 1.65 was not tested here (no such toolchain installed). | Rewrite as `match` or `if let` with an explicit early return, or raise the toolchain floor. |
| Generic associated types (GATs) | 1.65 | An older compiler rejects an associated type that carries its own generic parameter (a lifetime or a type) as an unstable language feature. Compiles on 1.74.0; below 1.65 was not tested here (no such toolchain installed), so the exact pre-stabilization diagnostic is not quoted. | Duplicate the trait per concrete type, or return a boxed trait object (`Box<dyn Trait>`) instead of an associated type generic over a lifetime or type parameter. |
| `async fn` in traits | 1.75 | ``error[E0706]: functions in traits cannot be declared `async` ``. Measured directly: fails on 1.74.0, compiles on 1.98.0. | Use the `async-trait` crate's macro, which boxes the future, or hand-write the method as `fn(&self) -> impl Future<Output = T> + Send` once the toolchain also has return-position `impl Trait` in traits. |
| Return-position `impl Trait` in traits | 1.75 | ``error[E0562]: `impl Trait` only allowed in function and inherent method return types, not in trait method return types``. Measured directly: fails on 1.74.0, compiles on 1.98.0. | Return a boxed trait object, `Box<dyn Iterator<Item = T>>`, instead of naming the `impl Trait` return type. |
| C-string literals (`c"..."`) | 1.77 | ``error[E0658]: `c".."` literals are experimental``. Measured directly: fails on 1.74.0, compiles on 1.98.0. | Build the `&CStr` by hand with `CStr::from_bytes_with_nul` on a byte string that ends in `\0`. |
| `LazyLock` | 1.80 | `error[E0658]: use of unstable library feature 'lazy_cell'`. Measured directly: fails on 1.74.0, compiles on 1.98.0. | Use `once_cell::sync::Lazy` from the `once_cell` crate; its API matches `std::sync::LazyLock` closely enough that swapping later is a near drop-in change. |
| `unsafe extern` blocks | 1.82 | `error: extern block cannot be declared unsafe`. Measured directly: fails on 1.74.0 under edition 2021, compiles on 1.98.0; the 1.82 floor itself (RFC 3484's stabilization) is taken from Rust's release notes, not tested against every intermediate release. Version-gated independent of edition — edition 2021 never requires the syntax, but a toolchain below 1.82 cannot parse it even so. | Write the plain (non-`unsafe`) `extern "C"` form below the 1.82 floor; adopt `unsafe extern` once the crate's MSRV reaches 1.82, which edition 2024's own 1.85 floor already clears. |
| Edition 2024 itself | 1.85 | Cargo refuses to parse the manifest: "this version of Cargo is older than the `2024` edition, and only supports `2015`, `2018`, and `2021` editions." Measured directly: `cargo +1.74.0 check` on a manifest declaring `edition = "2024"` fails with that message; the same manifest checks clean on 1.98.0. | Stay on edition 2021 (or whichever edition the MSRV toolchain supports) until the crate's `rust-version` floor reaches 1.85. |
| `gen` blocks | not stabilized | Checked directly on the pinned 1.98.0 toolchain, not assumed from documentation: `gen { ... }` still fails with `error[E0658]: gen blocks are experimental`. This plugin's default edition is 2024, and edition 2024 reserves `gen` as a keyword, but reserving the keyword is not the same as stabilizing the feature — `gen` blocks remain nightly-only, behind `#![feature(gen_blocks)]`, on this toolchain. | Write the iterator by hand, implement `Iterator` directly, or build it from `std::iter::from_fn`. |

## Example code for each row above

Each block below is the exact source measured for its row in the table above. Each one runs
through this plugin's mandatory gate on the pinned 1.98.0 toolchain, except the `gen` block at the
end. That block is syntax-checked only and does not compile on this toolchain.

A generic associated type: `Container::Item` carries its own lifetime parameter, so what
`get` returns depends on the lifetime the caller asks for, not on one lifetime fixed once at the
trait's own definition. Checked under edition 2021, the same edition `let-else` above uses, so the
1.74.0 and 1.98.0 comparison isolates the language-version floor rather than the edition floor:

```rust
// good edition=2021
trait Container {
    type Item<'a>
    where
        Self: 'a;

    fn get(&self) -> Self::Item<'_>;
}

struct Wrapper(String);

impl Container for Wrapper {
    type Item<'a> = &'a str;

    fn get(&self) -> Self::Item<'_> {
        &self.0
    }
}

fn main() {
    let wrapper = Wrapper(String::from("gat"));
    println!("{}", wrapper.get());
}
```

`async fn` in a trait, with a real `.await` so the method body is not flagged as async for no
reason. It also declares the trait private rather than `pub`. A publicly-reachable `async fn` in a
trait triggers rustc's `async_fn_in_trait` lint, and this plugin's `-D warnings` gate promotes that
lint to a hard error, so a `pub` version of this exact block would fail the gate. A private trait
sidesteps the lint entirely — nothing fires for it, which is why the block below compiles cleanly:

```rust
// good
trait Fetch {
    async fn fetch(&self) -> i32;
}

struct Const(i32);

impl Fetch for Const {
    async fn fetch(&self) -> i32 {
        std::future::ready(self.0).await
    }
}

fn main() {
    let source = Const(7);
    let _pending = source.fetch();
}
```

Return-position `impl Trait` in a trait:

```rust
// good
trait Batch {
    fn items(&self) -> impl Iterator<Item = i32>;
}

struct Span(i32, i32);

impl Batch for Span {
    fn items(&self) -> impl Iterator<Item = i32> {
        self.0..self.1
    }
}

fn main() {
    let total: i32 = Span(1, 5).items().sum();
    println!("{total}");
}
```

A C-string literal:

```rust
// good
fn main() {
    let name = c"widget";
    println!("{name:?}");
}
```

`LazyLock` for one-time initialization of a static:

```rust
// good
use std::sync::LazyLock;

static CONFIG: LazyLock<Vec<i32>> = LazyLock::new(|| vec![1, 2, 3]);

fn main() {
    println!("{:?}", *CONFIG);
}
```

A `gen` block, syntax-checked only — it does not compile on this toolchain. The table above states
that plainly, rather than assuming stability from documentation:

```rust
// illustrative
fn make() -> impl Iterator<Item = i32> {
    gen {
        yield 1;
        yield 2;
    }
}
```
