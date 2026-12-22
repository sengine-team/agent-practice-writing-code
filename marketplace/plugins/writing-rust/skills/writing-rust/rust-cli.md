# CLI: `clap`, exit codes, and the stdout/stderr split

A CLI's real interface is not its source code. It is its help text, its exit code, and which
stream each line landed on. Those are the three things a shell script, a CI job, or a human at a
terminal reacts to. Every claim in this document about those three things is a quoted, real
transcript, not a description of what `clap` or `std::process` is supposed to do.

**A note on what compiles here.** This plugin's test harness writes no `[dependencies]` section
into the crates it generates. So `clap`, `anyhow`, and `thiserror` never resolve — the same
limitation `rust-serde.md` and `rust-errors.md` describe. Every block that touches one of those
crates is marked `illustrative`: checked for valid syntax only, never compiled, linted, or run.

Every behavioral claim next to such a block instead rests on a real, verified run in a scratch
crate outside this plugin's shipped gate. That scratch crate treated `clap = "4.6.6"`
(`features = ["derive"]`), `anyhow = "1.0.104"`, and `thiserror = "2.0.20"` as genuine
dependencies — the versions the `"4"`, `"1"`, and `"2"` requirements resolve to. It was built and
run once on this machine under rustc 1.98.0.

`linecount`, the derive-based program behind four of this document's transcripts, got one more
check: this plugin's own shipped gate. `strict-lints.toml`'s `[lints.clippy]` table was pasted
into the scratch crate's manifest and run through `cargo clippy --all-targets --all-features --
-D warnings`. It passes clean, and every transcript below was recaptured from that exact,
gate-passing source.

Some claims need no external crate at all: the exit-code and stream contract, and `ExitCode`
versus a `Result`-returning `main`. This document writes those as ordinary compiled Rust, so the
harness checks them for real — the same as every other document in this set.

## `clap` derive over builder, past two flags

`clap` offers two APIs for the same parser: a builder that assembles a `Command` from chained
`.arg()` calls, and a derive macro that reads the parser's shape off a struct. Past two flags, the
derive form wins, for a concrete reason. The builder scatters each flag's name, type, and access
path across three separate places that nothing keeps in sync.

```rust
// illustrative
use clap::{Arg, ArgAction, Command};

// The same three flags as the derive `Args` struct further down. Every
// flag's name, type, and access path now live in three separate places: the
// `Arg::new` call, the `.action`/`.value_parser` call that says how to read
// it back, and the `matches.get_one::<...>("...")` call at the point of use
// -- three chances for the string `"min"` to drift out of sync with itself,
// none of them caught by the compiler.
fn command() -> Command {
    Command::new("linecount")
        .arg(Arg::new("path").required(true))
        .arg(Arg::new("bytes").short('b').long("bytes").action(ArgAction::SetTrue))
        .arg(Arg::new("quiet").short('q').long("quiet").action(ArgAction::SetTrue))
        .arg(
            Arg::new("min")
                .short('m')
                .long("min")
                .value_parser(clap::value_parser!(u64)),
        )
}

fn read_min(matches: &clap::ArgMatches) -> Option<&u64> {
    matches.get_one::<u64>("min")
}
```

`Arg::new("min")` names the flag once, as a string. `read_min` names it again, as a second string
that the compiler never checks against the first — rename one and the program still compiles,
silently broken. The type shows up a third time, in the turbofish on `get_one`, disconnected from
where the flag was declared.

The derive form collapses all three into one field:

```rust
// illustrative
use std::path::PathBuf;
use std::process::ExitCode;

use anyhow::{Context, Result};
use clap::Parser;

/// Count lines (or bytes) in a file.
///
/// A real crate writes `#[command(version)]` above this derive, and
/// `#[arg(short, long)]` above each field below. Both are helper attributes
/// that only parse once the `Parser` derive macro expands, which needs the
/// crate resolved -- so this skeleton names them here instead.
#[derive(Parser, Debug)]
struct Args {
    /// File to read.
    path: PathBuf,

    /// Count bytes instead of lines.
    bytes: bool,

    /// Suppress the diagnostic note written to stderr.
    quiet: bool,

    /// Fail with a handled error if the count is below this threshold.
    min: Option<u64>,
}

fn run(args: &Args) -> Result<u64> {
    let contents = std::fs::read_to_string(&args.path)
        .with_context(|| format!("reading {}", args.path.display()))?;
    let count = if args.bytes {
        contents.len() as u64
    } else {
        contents.lines().count() as u64
    };
    if !args.quiet {
        eprintln!("note: read {} ({} bytes)", args.path.display(), contents.len());
    }
    if let Some(min) = args.min
        && count < min
    {
        anyhow::bail!("count {count} is below the required minimum {min}");
    }
    Ok(count)
}

fn main() -> ExitCode {
    let args = Args::parse();
    match run(&args) {
        Ok(count) => {
            println!("{count}");
            ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("Error: {err:#}");
            ExitCode::FAILURE
        }
    }
}
```

`min`'s name, its type (`Option<u64>`), and its doc comment now live in exactly one place: the
field declaration. Reading it back is `args.min`, checked by the same compiler that checked the
declaration — there is no second string for it to drift out of sync with.

The doc comment above each field is not decorative, either: it is the literal `--help` text for
that flag, verified below.

Below two flags, this reasoning does not bite as hard — a builder chain with one flag has nothing
to drift out of sync with itself. The derive form is still usually shorter even there, which is
why it is the default reached for either way. "Past two flags" is where skipping it stops being
defensible.

## Verifying `linecount`: help text and exit codes

The full program above is `linecount`. It reads a file, counts its lines (or bytes with
`--bytes`), optionally fails if the count is below `--min`, and stays quiet about what it read
when `--quiet` is set. Every transcript below is that exact program, built with the pinned
dependency versions from the top of this document and run with `cargo run --quiet --`.

```text
$ cargo run --quiet -- --help
Count lines (or bytes) in a file

Usage: linecount [OPTIONS] <PATH>

Arguments:
  <PATH>  File to read

Options:
  -b, --bytes      Count bytes instead of lines
  -q, --quiet      Suppress the diagnostic note written to stderr
  -m, --min <MIN>  Fail with a handled error if the count is below this threshold
  -h, --help       Print help
  -V, --version    Print version
```

Every flag's help line is exactly the doc comment written above its field in the `Args` struct,
word for word. The one difference: each doc comment carries a trailing period, which `clap`'s
derive drops from the rendered text.

This document set out to verify two things about `clap` rather than assume them. Here is the
first: `--help` is normal output, not a diagnostic. `--help` exited `0`, and every one of its 372
bytes landed on **stdout** — 0 bytes reached stderr in that run. A caller piping it
(`linecount --help | less`, say) sees exactly what a terminal would.

```text
$ cargo run --quiet -- --nope sample.txt
error: unexpected argument '--nope' found

  tip: to pass '--nope' as a value, use '-- --nope'

Usage: linecount [OPTIONS] <PATH>

For more information, try '--help'.
```

That is the other fact this document verified rather than assumed: `clap` treats a usage error as
a diagnostic, not output. It reserves exit code `2` for that error entirely on its own — nothing
in `Args` or `run` asked for that number anywhere. An unknown flag exited `2`. Every one of its
167 bytes landed on **stderr** — 0 bytes reached stdout.

The success and handled-failure paths, which are this program's own code rather than `clap`'s:

```text
$ cargo run --quiet -- sample.txt
note: read sample.txt (14 bytes)
3
$ cargo run --quiet -- missing.txt
Error: reading missing.txt: No such file or directory (os error 2)
$ cargo run --quiet -- --min 10 sample.txt
note: read sample.txt (14 bytes)
Error: count 3 is below the required minimum 10
```

(`sample.txt` is three lines, 14 bytes, for this run.) The first line above is interleaved output
from two different streams captured to the same terminal. `note: ...` is `run`'s diagnostic on
stderr; `3` is the counted result on stdout. The next section pulls those two streams apart to
show that split is not cosmetic.

## Results on stdout, diagnostics on stderr

`run`'s own writes follow the same split `clap` enforces on itself. `println!("{count}")` is the
program's answer; `eprintln!("note: ...")` and every reported error are commentary about how that
answer was produced. That split is what lets a shell pipeline treat `linecount`'s stdout as pure
data:

```text
$ cargo run --quiet -- sample.txt 2>/dev/null
3
$ cargo run --quiet -- sample.txt 1>/dev/null
note: read sample.txt (14 bytes)
```

Discarding stderr leaves exactly the count. Discarding stdout leaves exactly the diagnostic.
Neither redirection loses a byte the other one needed.

The same contract holds with no `clap` in the picture at all — `println!` versus `eprintln!` is
the whole mechanism. Both compile and gate clean here for real:

```rust
// good
use std::env;
use std::process::ExitCode;

/// Parses `input` as an unsigned count, or returns `None`.
fn parse_count(input: &str) -> Option<u32> {
    input.parse().ok()
}

fn main() -> ExitCode {
    let Some(input) = env::args().nth(1) else {
        eprintln!("usage: count <NUMBER>");
        return ExitCode::from(2);
    };
    if let Some(count) = parse_count(&input) {
        println!("{count}");
        ExitCode::SUCCESS
    } else {
        eprintln!("error: {input:?} is not a valid count");
        ExitCode::FAILURE
    }
}
```

```text
$ cargo run --quiet -- 41
41
$ cargo run --quiet -- forty-one
error: "forty-one" is not a valid count
$ cargo run --quiet --
usage: count <NUMBER>
```

This one program produces the full 0/1/2 exit-code contract, verified directly: `0` for success,
`1` for a failure the program understood and reported, `2` for a usage error. Three inputs
produced the three codes. `41` exits `0`, with `41` on stdout and nothing on stderr. The
unparseable `forty-one` exits `1`, with the diagnostic on stderr and nothing on stdout. No
argument at all exits `2` — a usage error this program chose to signal itself, rather than `clap`
catching it for free.

Clippy pedantic has no lint for which stream a `println!` versus an `eprintln!` belongs to — this
is a design decision, not something the gate enforces. The version below compiles exactly as
clean and passes the same gate, while breaking the contract completely:

```rust
// bad-behavior
use std::env;
use std::process::ExitCode;

/// Parses `input` as an unsigned count, or returns `None`.
fn parse_count(input: &str) -> Option<u32> {
    input.parse().ok()
}

fn main() -> ExitCode {
    let Some(input) = env::args().nth(1) else {
        println!("usage: count <NUMBER>");
        return ExitCode::from(2);
    };
    if let Some(count) = parse_count(&input) {
        eprintln!("{count}");
        ExitCode::SUCCESS
    } else {
        println!("error: {input:?} is not a valid count");
        ExitCode::FAILURE
    }
}
```

Every `println!` and `eprintln!` above is swapped from the `good` version. The exit codes are
untouched (still `0`, `1`, `2` for the same three inputs), so a caller that only checks `$?` never
notices anything wrong. A caller that pipes the output does:

```text
$ cargo run --quiet -- 41 | cat
41
$ cargo run --quiet -- 41 | cat > /tmp/out.txt
41
$ wc -c < /tmp/out.txt
0
```

The first line is the `good` binary. `cat` receives `41` on its stdin through the pipe, because
the result went to stdout where the pipe connects. The second command is the `bad-behavior`
binary, run the identical way. This time `cat`'s own stdout is redirected to a file, so anything
the terminal still shows cannot have come from `cat`. `41` shows up on the terminal anyway — that is
`eprintln!`, inherited from the parent shell, writing straight past the pipe. The `wc -c` on the
third line proves what `cat` received through the pipe: zero bytes. `41` went to stderr,
which the pipe never touches; it lands on the terminal instead, invisible to whatever was supposed
to consume it.

A script piping this program into `| wc -l` or `| jq` sees an empty input on the success path. On
the failure path, it receives the diagnostic text as data instead. That is exactly the composition
failure the good/bad split above exists to make concrete.

Piping is not only a place `println!` output can be misdirected. It is also a place `println!`
itself can fail.

A C program's default `SIGPIPE` disposition is to die the moment a write lands on a pipe with no
reader left. That is why `yes | head` ends a C `yes` silently, with no error printed anywhere.
Rust's runtime does not carry that default forward: it leaves `SIGPIPE` ignored, so the same
closed-pipe write comes back as an ordinary `EPIPE` I/O error instead of a signal.

`println!` treats any write error as unrecoverable and panics on it, rather than returning the
error to the caller the way `write!` does. Verified directly: a loop of ten million `println!`
calls, piped into `head -n1`, panics partway through and exits `101`. The panic message reads
`thread 'main' panicked at .../library/std/src/io/stdio.rs:...: failed printing to stdout: Broken
pipe (os error 32)`. Every line already written reached `head` intact, and the pipe closing early
is not a bug in the reader.

Two remedies exist, depending on what the CLI needs. The first: switch from `println!` to
`write!`/`writeln!` against a locked stdout handle, matching on the `Result` and exiting quietly,
without a panic, the moment the error kind is `std::io::ErrorKind::BrokenPipe`. The second: reset
`SIGPIPE` to its default disposition before `main` runs, restoring the plain Unix silent-death
behavior a C tool gets for free. On nightly, the unstable `-Zon-broken-pipe=kill` flag does
exactly that; on stable, the same reset takes an early, explicit call through a crate like
`libc`.

A CLI that never expects to be truncated by a downstream reader can leave this alone. One built to
sit in a pipeline next to `head`, `less`, or `grep -q` should not let an ordinary, expected
disconnection look like a crash.

## `anyhow` in the binary, `thiserror` in the library

`rust-errors.md` states the underlying rule: `thiserror` gives a library named variants its
callers can match on. `anyhow` lets a binary's top level report an error without carrying a type
nobody downstream needs to name. A CLI is the sharpest case of that rule, because a CLI binary's
caller is never code. It is a person reading a terminal, or a script that only ever inspects the
exit code.

Nothing downstream of `linecount`'s `main` matches on why `run` failed. It needs one readable line
and the right exit code — exactly what `anyhow`'s `Context` and `{:#}` formatting supplied in the
`Error: reading missing.txt: No such file or directory (os error 2)` transcript above.

A library crate underneath that same binary is a different caller's problem entirely. Split into
its own crate, `linecount`'s counting logic would want to report a typed error — the same shape
`rust-errors.md` builds for `ConfigError`. A real version would carry more than the one variant
shown below: one variant per condition a caller might react to differently (retry, prompt, fall
back). Naming a variant per condition like that is the whole point of using named variants at
all:

```rust
// illustrative
use std::path::{Path, PathBuf};

use anyhow::{Context, Result};
use thiserror::Error;

/// A library-side error. A real crate writes `#[error("could not read
/// {path:?}")]` above `Read`; the attribute only parses once the `Error`
/// derive macro expands, which needs the crate resolved -- so this
/// skeleton names it here instead. See `rust-errors.md` for the fully
/// verified attribute behavior, and for `#[source]`, left out for the same
/// reason.
#[derive(Debug, Error)]
pub enum CountError {
    Read { path: PathBuf, source: std::io::Error },
}

/// Counts the lines in the file at `path`.
///
/// # Errors
///
/// Returns [`CountError::Read`] if `path` cannot be read.
pub fn count_lines(path: impl AsRef<Path>) -> Result<usize, CountError> {
    let path = path.as_ref();
    let contents = std::fs::read_to_string(path).map_err(|source| CountError::Read {
        path: path.to_path_buf(),
        source,
    })?;
    Ok(contents.lines().count())
}

// `main` never matches on `CountError`'s variant. `?` converts it into
// `anyhow::Error` -- every `std::error::Error` type converts automatically
// -- and `with_context` attaches one more step to the report.
fn main() -> Result<()> {
    let count = count_lines("input.txt").with_context(|| "counting input.txt")?;
    println!("{count}");
    Ok(())
}
```

`count_lines` is written for a caller that inspects `CountError::Read` and decides what to do.
That could mean retrying on a transient I/O error, reporting a friendlier message, or whatever the
caller's context calls for. `main` is not that caller. It only ever needs `?` to widen
`CountError` into `anyhow::Error` and `with_context` to attach one more step to the eventual
report, exactly the way `rust-errors.md` verifies `anyhow::Context` behaves. No `match` on
`CountError`'s variant appears anywhere in `main`, because nothing downstream of a CLI's exit code
would do anything with it.

## `ExitCode` versus a `Result`-returning `main`

`main` can return `()`, `std::process::ExitCode`, or any `Result<T, E>` where `E: std::fmt::Debug`.
The three give genuinely different control, verified here rather than assumed.

`ExitCode` hands the author full control over both the number and what gets printed before it:

```rust
// good
use std::process::ExitCode;

fn main() -> ExitCode {
    eprintln!("diagnostic: nothing to do");
    ExitCode::from(1)
}
```

```text
$ cargo run --quiet
diagnostic: nothing to do
```

That run exited `1`. The message is whatever `eprintln!` was told to print, on whichever stream
the author chose, and `ExitCode::from` accepts any `u8`. That is how `linecount`'s own `main`
chose `ExitCode::SUCCESS` and `ExitCode::FAILURE`, and how the `count` example above chose
`ExitCode::from(2)` for a usage error it detected itself.

Returning a bare `Result<(), E>` trades that control for less code:

```rust
// good
use std::fmt;

#[derive(Debug)]
struct BoomError;

impl fmt::Display for BoomError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "boom")
    }
}

impl std::error::Error for BoomError {}

fn run() -> Result<(), BoomError> {
    Err(BoomError)
}

fn main() -> Result<(), BoomError> {
    run()
}
```

```text
$ cargo run --quiet
Error: BoomError
```

That run also exited `1` — verified, not assumed. Nothing in the program above wrote that
`Error: BoomError` line or chose the exit code. The standard library's `Termination` impl for
`Result` did both, automatically, the moment `main` returned `Err`.

It always prints `Error:` followed by the error value's `Debug` form (`{:?}`, not `{}` —
`BoomError`'s own `Display` impl, `"boom"`, is never consulted), and it always exits `1`. There is
no way to make a bare `Result`-returning `main` print anything on its success path, or choose what
its failure message looks like. The `Termination` impl always uses the `Err` value's `Debug` form
and always exits `1`.

That is exactly why `linecount`'s own `main` above matches on `run`'s result explicitly instead of
letting `?` propagate through it directly. The `Ok` arm needs to print the count before returning
`ExitCode::SUCCESS`, and the `Err` arm needs `{err:#}` formatting rather than a raw `Debug` dump.
The `count` example further up needed the same explicit match for a different reason. It chose
`ExitCode::from(2)` itself, for a usage error it detected on its own — a code no
`Result`-returning `main` can ever produce.

`anyhow::Result<()>` sits between the two, and it is the shape most CLI binaries want. It gives
the same automatic `Error:`-prefixed report and exit-code-`1` behavior as the plain `Result` case,
but with the full context chain `rust-errors.md` verifies for `anyhow`, for free.

Returning `anyhow::Result<()>` from `main` lets `?` propagate on its own, with no `match` and no
explicit `ExitCode`. `rust-errors.md`'s `load_config` example does exactly that: its `main`
returns `anyhow::Result<()>` and calls `load_config("app.toml")?` directly, with no match and no
explicit `ExitCode`. Run against a missing `app.toml`, it produces on this machine:

```text
$ cargo run --quiet
Error: reading config at app.toml

Caused by:
    No such file or directory (os error 2)
```

exit code `1`, entirely from `?` and the `Termination` impl — no `eprintln!`, no `ExitCode`,
written anywhere in `main` at all. That is the case for `anyhow::Result<()>` as a CLI's default
return type: it is the least code that still produces a properly chained, human-readable failure
report.

Reach for `ExitCode` explicitly only once a program needs something that default does not
provide. That means a `1` versus `2` distinction of its own, a success path that still needs to
print something after computing it, or an exit code other than `0` and `1`.
