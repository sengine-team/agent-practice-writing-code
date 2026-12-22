# Serde: controlling the wire format with derive attributes

A `#[serde(...)]` helper attribute on a type or one of its fields controls every decision that
matters when converting a Rust value to and from a wire format. Every example in this document uses
JSON as that wire format. The attribute decides whether an unrecognized field is an error or a
no-op, whether a field copies its data or borrows it, and how an enum's variant name reaches the
wire. This document explains what those attributes do.

`serde`'s `Serialize` and `Deserialize` derive macros handle the mechanical conversion themselves.
They need nothing more than `#[derive(Serialize, Deserialize)]` to work. The attributes are what
this document is about, so they cannot be the part that gets short-changed to fit the harness.

**A note on what compiles here, and why serde is the hardest case in this reference set.**

The test harness writes no `[dependencies]` section into the crates it generates, so `serde` never
resolves. `rust-errors.md` describes the same limitation for `thiserror` and `anyhow`.

A helper attribute on an unresolved crate cannot appear in an `illustrative` block. It turns a
coded, tolerated "unresolved crate" error into an uncoded "unrecognized attribute" error instead.
This document checked that directly: `#[serde(rename_all = "camelCase")]` produces exactly that
failure.

`rust-errors.md` can work around the limitation by leaving its two affected attributes out of the
code and describing them only in a comment. This document cannot use that workaround, because its
entire subject is what these attributes do.

Every attribute claim below is instead grounded in a real, verified run in a scratch crate outside
this plugin's shipped gate. That crate declares `serde = "1.0.229"` and `serde_json = "1.0.151"`
as genuine dependencies. The run happened once, on this machine, under rustc 1.98.0 — the same
technique `rust-unsafe.md` uses with a separate MIRI toolchain.

A claim that needs no `serde` at all is written instead as ordinary compiled Rust, checked by the
harness for real. That is the same as every other document in this set.

## Unknown fields are ignored by default; `deny_unknown_fields` makes them an error

By default, deserializing a struct pulls only the fields it knows about off the wire value and
ignores everything else. That default is what makes additive schema evolution painless. A
producer can add a new field to a JSON payload. Every consumer's `Deserialize` impl for the old
struct keeps working: it never looked for the new field in the first place.

```rust
// illustrative
use serde::Deserialize;

// A real crate writes `#[serde(deny_unknown_fields)]` directly above this
// derive. The attribute only parses once the `Deserialize` derive macro
// expands, which needs the crate resolved -- so this skeleton names it
// here instead.
#[derive(Debug, Deserialize)]
pub struct StrictConfig {
    pub max_retries: u32,
}
```

The transcript below is from a real run. It compares a `LooseConfig` (the same one field, no
attribute) against this `StrictConfig`. Each deserializes two JSON payloads: `v1`, carrying only
`max_retries`, and `v2`, carrying one extra field a hypothetical newer producer started sending:

```text
$ cargo run --quiet
loose v1: Ok(LooseConfig { max_retries: 3 })
loose v2: Ok(LooseConfig { max_retries: 3 })
strict v1: Ok(StrictConfig { max_retries: 3 })
strict v2: Err(Error("unknown field `timeout_ms`, expected `max_retries`", line: 1, column: 31))
```

`loose v2` is the default's entire point: it deserializes `{"max_retries": 3, "timeout_ms": 500}`
exactly like `v1`, silently dropping the field it does not recognize.

`strict v2`, generated from a struct declaring `#[serde(deny_unknown_fields)]`, refuses that same
payload outright.

Choose strict parsing when an unfamiliar key makes the operation unsafe or signals a typo in
a closed configuration schema. For a viewer reading an independently updated service, accepting
an additive field keeps the old viewer working. An editor also has to decide what it will save.

### Can an older editor save a newer file without losing settings?

Use the same input for two operations. A status viewer reads `max_retries` and exits.
Ignoring an unfamiliar `timeout_ms` is sufficient there. An editor reads the same file,
changes `max_retries` from 3 to 4, and saves it. Serializing the viewer's one-field struct
silently drops the timeout. The next service restart would see a different configuration.

For a JSON editor that must preserve unfamiliar values, keep the parsed object, validate
the setting being edited, and replace just that member. This costs memory for the whole
object and preserves JSON values rather than the original whitespace or byte layout.
If the file carries a signature over the original bytes, that contract needs a different
save procedure. If the editor cannot safely interpret a newer schema, reject the edit
before opening the file for writing.

To reproduce the choice, create a scratch binary crate with Cargo, enable Serde's
`derive` feature, and add `serde_json`. The source below is for `src/main.rs`. It compares
both saved documents after parsing them again. The comparison checks the complete object,
so losing the timeout or failing to update the retry count fails the exercise.

```text
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};

#[derive(Deserialize, Serialize)]
struct ViewerSettings {
    max_retries: u32,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let input = r#"{"max_retries":3,"timeout_ms":500}"#;
    let mut viewer: ViewerSettings = serde_json::from_str(input)?;
    assert_eq!(viewer.max_retries, 3);
    viewer.max_retries = 4;
    let saved = serde_json::to_string(&viewer)?;
    assert_eq!(serde_json::from_str::<Value>(&saved)?, json!({"max_retries":4}));

    let mut document: Value = serde_json::from_str(input)?;
    let retries = document.get_mut("max_retries").ok_or("missing max_retries")?;
    u32::try_from(retries.as_u64().ok_or("expected a retry count")?)?;
    *retries = json!(4);
    let saved = serde_json::to_string(&document)?;
    assert_eq!(serde_json::from_str::<Value>(&saved)?, json!({"max_retries":4,"timeout_ms":500}));
    Ok(())
}
```

With `serde = { version = "=1.0.229", features = ["derive"] }` and
`serde_json = "=1.0.151"` under `[dependencies]`, `cargo run --quiet` exits 0
with no output. The typed viewer and the editor make different promises about saved data.

### What if an older producer omits a field?

Every payload already sitting in a queue, a log, or an older producer's response was written before
that field existed, so it is simply absent from the wire.

Deserializing that old payload into the grown struct fails outright. A struct field with no
attribute is required by default, and a missing required field is an error, not a silent gap.

`#[serde(default)]` fixes it, and giving the field type `Option<T>` instead works equivalently. A
missing field then falls back to `Default::default()` instead of failing the whole deserialize.

The transcript below shows real, verified output deserializing `{"max_retries": 3}` (a payload with
no `timeout_ms` key at all) into three shapes of a struct that all add that same field:

```text
$ cargo run --quiet
no_default (plain new field): Err(missing field `timeout_ms` at line 1 column 18)
with_default (#[serde(default)]): Ok(max_retries=3, timeout_ms=0)
with_option (Option<T>): Ok(max_retries=3, timeout_ms=None)
```

## Borrowed deserialization ties the result's lifetime to the input buffer

`#[serde(borrow)]` asks a field to borrow directly out of the input buffer, instead of copying.
Every `Deserialize` impl is already generic over a lifetime, `Deserialize<'de>`, tied to the input
the deserializer reads from. Most fields ignore that lifetime and produce an owned value instead —
a `String` copied onto the heap out of a `&str` slice of the input, for instance.

Once a field asks to borrow, the lifetime that appears on the struct is not decorative. It is the
same constraint the compiler always enforces on a borrow: the deserialized value cannot outlive the
buffer it was parsed out of. Part of it *is* that buffer.

That mechanism needs no `serde` at all to demonstrate for real. A struct with one borrowed field
next to one owned field shows the shape directly:

```rust
// good
/// An event borrowed from the buffer it was deserialized out of. A
/// deserializer using `#[serde(borrow)]` produces exactly this shape:
/// `kind` still points into the original input, so the returned value
/// cannot outlive it.
pub struct BorrowedEvent<'a> {
    pub kind: &'a str,
    pub count: u32,
}

/// The owned counterpart. Deserializing into this shape instead copies
/// every byte of `kind` onto the heap, so the result carries no lifetime
/// tied to the input at all.
pub struct OwnedEvent {
    pub kind: String,
    pub count: u32,
}

/// Returns the byte length of `event`'s borrowed field.
pub fn kind_len(event: &BorrowedEvent<'_>) -> usize {
    event.kind.len()
}
```

The consequence of that lifetime is exactly as real without `serde` in the picture. A function that
tries to hand back a `BorrowedEvent` pointing into a buffer it created locally cannot compile, for
exactly the reason `#[serde(borrow)]` exists to warn about:

```rust
// bad-gate
pub struct BorrowedEvent<'a> {
    pub kind: &'a str,
}

pub fn make_event() -> BorrowedEvent<'static> {
    let buffer = String::from("ping");
    BorrowedEvent { kind: &buffer }
}
```

`buffer` is a local `String`. `kind` borrows from it. The function then tries to return a
`'static`-lifetime reference to something about to be dropped at the end of the function. The
borrow checker rejects it with `E0515`, "cannot return value referencing local variable."

Any function that hands a `#[serde(borrow)]`-deserialized value to a caller runs into the same
wall, unless the input buffer outlives every place that value goes.

What `serde` adds on top of that plain-Rust mechanism is the field attribute and the `Deserialize<
'de>` bound the derive macro generates to go with it:

```rust
// illustrative
use serde::Deserialize;

// A real crate writes `#[serde(borrow)]` directly above `name`. The
// attribute only parses once the derive macro expands, which needs the
// crate resolved -- so this skeleton names it here instead.
#[derive(Debug, Deserialize)]
pub struct Borrowed<'a> {
    pub name: &'a str,
    pub max_retries: u32,
}
```

The real, verified behavior: deserializing `{"name": "svc", "max_retries": 3}` from a `String`
buffer into that struct, and printing the result with `{:?}`:

```text
$ cargo run --quiet
borrowed: Borrowed { name: "svc", max_retries: 3 }
```

`name` is not a copy — it is a `&str` slicing straight into the JSON text that was parsed. Nothing
about that changes once the buffer that text lives in goes out of scope. The compiler already
refused to let `Borrowed` outlive it, the same way it refused to let `BorrowedEvent` above outlive
its own buffer.

## Four ways to represent an enum on the wire

The same enum, unattributed, compiles as ordinary Rust:

```rust
// good
/// An event a client sends to the server. `Ping` carries no data; `Move`
/// carries a position.
pub enum Event {
    Ping,
    Move { x: i32, y: i32 },
}
```

Nothing about that shape says how a variant's tag and its data are supposed to land in JSON. That
is entirely a `#[serde(...)]` decision, and serde offers four of them:

```rust
// illustrative
use serde::{Deserialize, Serialize};

// The four representations below share this exact Rust shape. Only the
// attribute placed above the derive changes what JSON each one produces:
//
//   (no attribute at all, the default)       -> external
//   #[serde(tag = "type")]                   -> internal
//   #[serde(tag = "type", content = "data")] -> adjacent
//   #[serde(untagged)]                       -> untagged
//
// Each needs the derive macro to expand before it parses, which needs the
// crate resolved -- so this skeleton shows the shared shape without them.
#[derive(Debug, Serialize, Deserialize)]
pub enum Event {
    Ping,
    Move { x: i32, y: i32 },
}
```

Real, verified output serializing `Move { x: 1, y: 2 }` and `Ping` under all four:

```text
$ cargo run --quiet
--- external ---
{"Move":{"x":1,"y":2}}
"Ping"
--- internal ---
{"type":"Move","x":1,"y":2}
{"type":"Ping"}
--- adjacent ---
{"type":"Move","data":{"x":1,"y":2}}
{"type":"Ping"}
--- untagged ---
{"x":1,"y":2}
null
```

**External**, the default, wraps the data in an object keyed by the variant's name. A unit variant
with no data at all, like `Ping`, becomes the bare string `"Ping"`.

**Internal** merges a `type` field naming the variant into the same object as the variant's own
fields — the shape a lot of hand-written JSON APIs already use.

**Adjacent** keeps the tag and the data as two separate fields, `type` and `data`, instead of
merging them.

**Untagged** writes no tag at all: `Move` and `Ping` are told apart purely by what shape of JSON
value they happen to be.

### What untagged costs when nothing matches

Untagged is the only one of the four that has to guess on the way back in. The other three read a
`type` field, or, for external, the object's one key, and know immediately which variant's fields
to expect next.

Untagged has no such signal. It tries each variant, in declared order, against the whole input,
until one of them happens to parse.

That costs something the moment nothing fits. The transcript below deserializes a `Move` with a
bad `y` field (a string instead of a number). It runs first against the untagged enum, which needs
no tag at all in its input. Then it runs against the internally tagged one, which needs a `type`
field to say which variant it is even trying:

```text
$ cargo run --quiet
--- untagged failure mode ---
Err(Error("data did not match any variant of untagged enum UntaggedEvent", line: 0, column: 0))
display: data did not match any variant of untagged enum UntaggedEvent
--- internal failure mode, for comparison ---
display: invalid type: string "not a number", expected i32
debug: Err(Error("invalid type: string \"not a number\", expected i32", line: 0, column: 0))
```

For comparison, the same kind of mistake against the externally and adjacently tagged versions,
which both decode directly instead of buffering:

```text
$ cargo run --quiet
--- external failure mode, for comparison ---
debug: Err(Error("invalid type: string \"not a number\", expected i32", line: 1, column: 33))
--- adjacent failure mode, for comparison ---
debug: Err(Error("invalid type: string \"not a number\", expected i32", line: 1, column: 47))
```

Two separate failures stack here, and they are worth telling apart. The first: internally tagged
and untagged deserialization both lose *position*. Both errors in the first transcript show
`line: 0, column: 0`. That happens because serde has to buffer the value into an intermediate form
before it can inspect the tag, or try each variant in turn. That intermediate form has already
severed the tie back to where each byte sat in the original text.

Externally and adjacently tagged deserialization decode directly instead, and keep a real line and
column throughout, exactly as the second transcript shows.

Untagged pays a second cost internal does not: it also loses *which field* was the problem.
Internal still reports "invalid type: string ... expected i32". It knows exactly which constraint
the JSON failed, because it had already settled on `Move` via the `type` field before it ever got
to checking `y`.

Untagged never settles on anything. Every variant it tried failed somewhere, and by the time it
gives up, it has discarded every one of their individual failure reasons along with their
positions. All that is left to report is that nothing matched — not which variant came closest,
not which field was wrong, not where in the input the mismatch was.

That is the real price of `#[serde(untagged)]`. For as long as the input is well formed, it is the
most flexible of the four, asking nothing of the wire format beyond "one of these shapes." The
moment the input is malformed, the error a caller gets back says nothing about why. That is exactly
the diagnosis a schema-driven format like external, internal, or adjacent hands back for free.
