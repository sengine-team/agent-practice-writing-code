# Unsafe Rust: SAFETY comments, MIRI, and the FFI boundary

`unsafe` does not turn the borrow checker off. It allows five operations the compiler cannot
verify on its own: dereferencing a raw pointer, calling another `unsafe` function, accessing or
mutating a mutable `static` (a read is unsafe too, not only a write), implementing an `unsafe
trait`, and reading a union field. For each one, the author has
to prove by hand what the compiler proves everywhere else. That proof has to live somewhere a
reader can find it. It lives in the `// SAFETY:` comment.

This document also states plainly what this plugin's shipped gate does and does not check. Here,
the gap between "the rule exists" and "the tool enforces it" matters more than anywhere else in
this skill.

## The `// SAFETY:` comment names the invariant, not the confidence

`SKILL.md` §4 states the rule with no exception: every `unsafe` block carries a `// SAFETY:`
comment naming the invariant it upholds. A good one answers one question: "why is this call, in
this exact place, not undefined behavior?" It answers that question by naming the specific
conditions that make it true — which pointer, valid for how many bytes, aligned how, alive for how
long, aliased by what else. A comment that only reports the author's confidence answers a
different question nobody asked.

The two functions below are identical except for their comments:

```rust
// good
/// Reads `len` bytes starting at `ptr`.
///
/// # Safety
///
/// `ptr` must be valid for reads of `len` bytes, properly aligned for `u8`, and the memory it
/// points to must not be mutated for the duration of the borrow this function returns.
pub unsafe fn read_at(ptr: *const u8, len: usize) -> &'static [u8] {
    // SAFETY: caller guarantees `ptr` is valid for `len` bytes, is properly aligned, and that
    // the referenced memory outlives the returned `'static` slice without being mutated.
    unsafe { std::slice::from_raw_parts(ptr, len) }
}
```

```rust
// bad-behavior
/// Reads `len` bytes starting at `ptr`.
///
/// # Safety
///
/// See the caller.
pub unsafe fn read_at(ptr: *const u8, len: usize) -> &'static [u8] {
    // SAFETY: trust me, this works.
    unsafe { std::slice::from_raw_parts(ptr, len) }
}
```

Both compile. Both pass this plugin's clippy pedantic gate with zero diagnostics.

The call inside each `unsafe` block is the same call. Read on its own, with no caller in view,
neither version is more or less sound than the other. The function's actual safety depends
entirely on what its caller supplies, which is exactly why the comment's job is to state that
dependency, not paper over it.

"Trust me, this works" states nothing a future reader, or the function's own author six months
from now, can check against a call site. "Caller guarantees `ptr` is valid for `len` bytes, is
properly aligned, and that the referenced memory outlives the returned `'static` slice" is a
checklist: read a call site, check each item, decide.

### The gate catches a missing comment, not a bad one

This plugin's shipped `strict-lints.toml` enables `clippy::undocumented_unsafe_blocks` as `warn`,
promoted to a hard error by this gate's `-D warnings`. The lint lives in clippy's `restriction`
group (alongside `unwrap_used`, `indexing_slicing`, `let_underscore_must_use`, `allow_attributes`,
and `allow_attributes_without_reason`), and it checks for exactly one thing:
a `// SAFETY:`-shaped comment sitting immediately before an `unsafe` block. It does not read what
that comment says. That check exists only once a project has pasted this table into its own
manifest (`resolve_gate.sh`'s rung 2); a project without the table gets the raw `-W
clippy::pedantic -D warnings` gate instead (rung 3), which never enables a restriction-group lint
and so never runs this check at all.

The version below drops the inline comment entirely: nothing at all precedes the `unsafe` block.
Under this exact shipped gate, it now fails to compile:

```rust
// bad-gate
/// Reads `len` bytes starting at `ptr`.
///
/// # Safety
///
/// `ptr` must be valid for `len` bytes and live for `'static`.
pub unsafe fn read_at(ptr: *const u8, len: usize) -> &'static [u8] {
    unsafe { std::slice::from_raw_parts(ptr, len) }
}
```

```text
$ cargo clippy -- -D warnings
error: unsafe block missing a safety comment
 --> src/lib.rs:7:5
  |
7 |     unsafe { std::slice::from_raw_parts(ptr, len) }
  |     ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
  = help: consider adding a safety comment on the preceding line
```

Run that identical gate against the weak "trust me" version from the previous section instead, and
it still passes clean. That gap is the whole boundary of what the lint checks: a comment shaped
like a safety comment exists directly above the block, never whether the invariant it names is the
right one, or whether it names an invariant at all instead of "trust me."

Every `unsafe` block carries a `// SAFETY:` comment naming the invariant it upholds. There is no
exception to this. The gate now checks that a comment exists; it has never checked, and still does
not check, whether the comment says the right thing. Getting that part right is discipline, not
tooling — the reader has to keep it, every time, because nothing downstream will notice if they
don't.

## MIRI: the tool that catches what tests do not

A test suite proves a function returns the right answer on the inputs it was given. It says
nothing about whether the function invoked undefined behavior on the way there. Undefined behavior
could be an out-of-bounds read that happened to land on bytes belonging to something else, a
use-after-free that happened not to have been reused yet, or a misaligned access the current CPU
tolerated. On real hardware, undefined behavior is not required to crash. It is allowed to do
anything, including nothing visible at all. A green test suite and a clean `cargo run` prove only
that this run's particular nothing happened to look harmless.

MIRI is an interpreter for Rust's mid-level intermediate representation. It runs a program
instruction by instruction instead of compiling it to native code, checking each memory access
against the abstract machine's rules as it goes. Where native execution silently accepts a read
one byte past an allocation's end, because the hardware doesn't care what's there, MIRI's model of
memory does care. It stops the program the instant the access happens, not later, when a symptom
might or might not show up downstream.

The function below looks exactly like the kind of careful, commented `unsafe` this document has
been arguing for. It is not sound. It is shown here, deliberately, as `bad-behavior`. It compiles
clean and passes this plugin's clippy pedantic gate, exactly like the weak-comment example above
did. That is because a `// SAFETY:` comment that describes the wrong invariant is invisible to
every lint in the shipped table:

```rust
// bad-behavior
fn suspicious_slice(data: &[u8]) -> &[u8] {
    let ptr = data.as_ptr();
    // SAFETY: this looks like a safety comment, but it is wrong -- `data.len() + 1` reads one
    // byte past the end of `data`. Nothing in this function upholds that; it is undefined
    // behavior even though the compiler accepts it.
    unsafe { std::slice::from_raw_parts(ptr, data.len() + 1) }
}

fn main() {
    let out = suspicious_slice(&[1u8, 2, 3, 4]);
    println!("{out:?}");
}
```

A plain `cargo run` against this exact program, on this machine, printed a plausible-looking
answer and exited zero — no crash, no warning, nothing to notice:

```text
$ cargo run
[1, 2, 3, 4, 109]
```

Running the same binary under MIRI instead stops on the exact line at fault:

```text
$ cargo +nightly miri run
error: Undefined Behavior: constructing invalid value of type &[u8]: encountered a dangling reference (going beyond the bounds of its allocation)
 --> src/main.rs:6:14
  |
6 |     unsafe { std::slice::from_raw_parts(ptr, data.len() + 1) }
  |              ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^ Undefined Behavior occurred here
  |
  = note: stack backtrace:
          0: suspicious_slice
              at src/main.rs:6:14: 6:61
          1: main
              at src/main.rs:10:15: 10:48
```

That is the gap MIRI closes: a native run and this plugin's entire clippy pedantic gate both saw
nothing wrong, and MIRI caught it on the first execution.

### What it costs, and what it still cannot do

MIRI is not part of this plugin's gate, and it takes real setup before you can run it. On this
machine, using it at all required three steps beyond the stable toolchain already installed for
everything else in this skill:

```text
$ rustup toolchain install nightly
$ rustup component add miri --toolchain nightly
$ cargo +nightly miri setup
```

The last step builds a whole custom standard library sysroot instrumented for the interpreter.
That is a one-time cost per toolchain: it took about fifteen seconds on this machine, and it can
take noticeably longer on a colder cache or a slower one. MIRI only exists on nightly; there is no
stable-channel path to it.

Once set up, `cargo +nightly miri run` and `cargo +nightly miri test` replace `cargo run` and
`cargo test` for a MIRI-checked execution instead of a native one. That checking has a real cost:
MIRI runs one to two orders of magnitude slower than native code. It fits a targeted `unsafe`-heavy
crate or module far better than an entire large workspace on every commit.

MIRI proves the absence of undefined behavior only along the paths a run exercises. A
branch never taken, or an input never constructed, is a branch MIRI never interpreted, exactly
like a test that never called that code. MIRI amplifies what running proves; it does not replace
needing to run the right things.

It also cannot see across the FFI boundary. It can catch UB in Rust code that calls into C, but it
has no model of what a linked C function does once control leaves Rust. Most real FFI code cannot
even build the way MIRI needs without extra configuration; a plain `cargo +nightly miri run` does
not supply that configuration. Treat it as the strongest available check for the `unsafe` Rust you
write, not as a check on the C or C++ on the other side of an FFI call.

## The FFI boundary: null, alignment, lifetime, ownership

A foreign function interface hands raw memory across a language boundary neither side's compiler
can see through. Rust's aliasing and lifetime rules stop applying the moment a pointer crosses
into C, and C's calling convention carries no information about who is supposed to free what. Four
questions have to be answered, explicitly, for every pointer that crosses:

- **Null.** C routinely uses a null pointer to mean "nothing here." Rust's `&T` and `&mut T` can
  never be null; a `*const T` or `*mut T` can, and has to be checked before it is dereferenced or
  handed to anything that assumes it is not.
- **Alignment.** A `*const T` has to point to memory aligned for `T`, not merely non-null and
  large enough. An unaligned access is undefined behavior on its own, independent of whether the
  bytes read are otherwise valid.
- **Lifetime.** A borrowed pointer is valid only for as long as its source promises — often no
  longer than the single call that received it. Storing it past that point, in a global or a
  struct field, is exactly the dangling-pointer bug Rust's own borrow checker exists to prevent,
  and nothing catches it once the pointer left Rust's view.
- **Ownership transfer.** A pointer that crosses the boundary either stays borrowed, meaning the
  callee looks at it and gives it back, or ownership transfers with it. When ownership transfers,
  exactly one side is now responsible for freeing it, and both sides have to agree on which.

The function below checks the first two directly, and its doc comment states the third — the
pointer is borrowed only for the call, never stored:

```rust
// good
/// Reads the `i32` at `ptr`, or returns `None` if `ptr` is null or misaligned.
///
/// `ptr` is read once and only for the duration of this call; nothing here stores it.
///
/// # Safety
///
/// If `ptr` is non-null and properly aligned, it must also point to a live, initialized `i32`
/// that no other code mutates for the duration of this call.
pub unsafe fn read_i32_checked(ptr: *const i32) -> Option<i32> {
    if ptr.is_null() || !ptr.is_aligned() {
        return None;
    }
    // SAFETY: the checks above rule out null and misalignment; the caller guarantees the
    // remaining obligation -- that `ptr` points to a live, initialized `i32` no other code
    // mutates for the duration of this call.
    Some(unsafe { *ptr })
}
```

Checking null and alignment in code turns two of the four questions into something the function
itself enforces. Nothing can check the other two in code the same way. "No other code mutates this
for the duration of the call" and "this pointer is never stored past the call" are promises the
doc comment states; the caller has to keep them, exactly like the invariant in a `// SAFETY:`
comment.

### Ownership transfer: who allocates, who frees

The clearest way to answer "who frees what" is to make one side allocate and hand out a pointer,
and make that same side the only one that ever frees it. Never let the receiving language use its
own `free` or `dealloc`; always route the free through a function the allocating side exports for
exactly this purpose.

The pair below allocates on the Rust side with `Box::new` and frees it, later, by reconstructing
that exact `Box` from the raw pointer and letting it drop. That is the only sound way to free
memory `Box` allocated: reconstructing the `Box` is what lets Rust's own allocator run the
matching deallocation, instead of something on the C side guessing at it:

```rust
// good slug=rust_unsafe_ffi_ownership
use std::ffi::c_void;

/// Allocates a new handle holding `value`.
///
/// Ownership transfers to the caller: the caller must eventually pass the returned pointer to
/// [`thing_free`] exactly once, and never touch it after that call.
///
/// # Examples
///
/// ```
/// # use rust_unsafe_ffi_ownership::{thing_new, thing_free};
/// let handle = thing_new(42);
/// // ... the C side would use `handle` here ...
/// unsafe { thing_free(handle) };
/// ```
#[unsafe(no_mangle)]
pub extern "C" fn thing_new(value: i32) -> *mut c_void {
    let boxed = Box::new(value);
    Box::into_raw(boxed).cast()
}

/// Frees a handle previously returned by [`thing_new`].
///
/// # Safety
///
/// `ptr` must be either null (a no-op) or a pointer previously returned by [`thing_new`] that
/// has not already been freed. Passing any other pointer, or passing the same pointer twice, is
/// undefined behavior.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn thing_free(ptr: *mut c_void) {
    if ptr.is_null() {
        return;
    }
    // SAFETY: caller guarantees `ptr` is either null (handled above) or a live pointer this
    // module produced via `Box::into_raw` in `thing_new`, not yet freed. Reconstructing the
    // `Box` here and letting it drop is the only way to free memory this module allocated with
    // `Box::new`.
    let _ = unsafe { Box::from_raw(ptr.cast::<i32>()) };
}
```

`thing_new` is safe to call from the outside because it only ever gives a pointer away; nothing it
does can go wrong regardless of what the caller later does with the result.

`thing_free` is where every obligation lands, which is exactly why it is the one marked `unsafe`.
Calling it twice on the same pointer double-frees the same allocation. Calling it on a pointer
`thing_new` never produced hands `Box::from_raw` memory it does not own. Never calling it at all
leaks memory.

The contract is not enforced by the type system on either side of the boundary: a raw `*mut c_void`
carries none of `Box`'s ownership tracking once it crosses. The doc comment on each function is
therefore the only place that contract is written down at all, the same role a `// SAFETY:`
comment plays inside a single function.

## `bindgen` output still needs a hand-written wrapper

`bindgen` reads a C header and generates the matching Rust declarations: `extern` blocks for its
functions, `#[repr(C)]` structs for its types, constants for its `#define`s. It cannot read the
header's comments as a machine-checkable contract, so it cannot know which pointer parameter may
be null, which one the callee retains past the call, or which one transfers ownership. Its answer
is to mark every generated function `unsafe`. That pushes the entire contract, the same four
questions from the section above, onto whatever calls it, undocumented, by construction.

That makes raw `bindgen` output a base to wrap, not an API to hand to callers directly. The
`unsafe extern` block below is the shape `bindgen` would generate for a C function declared
`int widget_status(const char *name);`. Real output also carries doc comments lifted from the
header and more surrounding boilerplate, trimmed here for space. The function beside it is the
hand-written wrapper a caller uses:

```rust
// good
use std::ffi::{c_char, c_int};

// Representative of what bindgen generates for `int widget_status(const char *name);`.
// bindgen marks every declared function unsafe because it cannot read the header's prose as a
// contract; every call site has to supply the missing context itself.
unsafe extern "C" {
    fn widget_status(name: *const c_char) -> c_int;
}

/// Returns whether the widget named `name` reports itself healthy.
///
/// This wraps the raw `widget_status` binding: it does the null and UTF-8 checks bindgen's
/// output leaves to the caller, so nothing outside this function ever touches the raw pointer.
///
/// # Panics
///
/// Panics if `name` contains an interior NUL byte, which cannot be represented in a C string.
pub fn widget_is_healthy(name: &str) -> bool {
    let name = std::ffi::CString::new(name).expect("widget name must not contain a NUL byte");
    // SAFETY: `name` is a live `CString` for the whole call, so its pointer is valid, aligned,
    // and nul-terminated for the duration of the FFI call; `widget_status` reads it and does
    // not retain the pointer past returning, so no lifetime or ownership obligation survives
    // this call.
    let status = unsafe { widget_status(name.as_ptr()) };
    status == 0
}
```

`widget_is_healthy` is the only function this crate's other code, or any downstream caller, should
ever call. It takes an ordinary `&str`, returns an ordinary `bool`, and cannot be misused into
undefined behavior no matter what its caller passes. Every one of the four boundary questions from
the section above is answered once, here, instead of being handed unanswered to every call site
that touches `widget_status` directly.

That is the point of writing a wrapper at all. The generated binding is correct as a description
of the C function's signature, but it says nothing about how to call it safely. Exactly one
function in the crate should ever call it, and everything else should call that function instead.
