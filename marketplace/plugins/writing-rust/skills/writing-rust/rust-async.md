# Concurrency: async with Tokio, and threads without it

Rust gives you two distinct concurrency models, not one model with an optional add-on. Async, with
an executor such as Tokio, multiplexes many tasks onto a small pool of worker threads. Most of
those tasks spend most of their time waiting, so this is the right shape for a program dominated
by I/O. `std::thread`, with channels or a shared lock, runs genuinely parallel work on however many
OS threads you spawn. That is the right shape for a program dominated by CPU work, or one with no
async runtime already in place.

Confusing the two causes two common mistakes. Reaching for async because a program merely runs on
more than one thread is one. Reaching for a raw thread per connection in a high-concurrency,
I/O-bound server is the other.

This plugin's `SKILL.md` sends you here for one specific judgment call. Its third ownership trap
says an `Arc<Mutex<T>>` reached for by reflex is usually a message-passing problem wearing a lock.
The last section below makes good on that — it shows the reflex version, the message-passing
version that replaces it, and the honest case where the lock is genuinely the right tool.

**A note on what compiles here.** Some code blocks below compile and run for real. Others are
checked for syntax only, because this plugin's test harness writes no `[dependencies]` section
into the crates it generates. That means an external crate never resolves (the same limitation
`rust-errors.md` describes in full). `tokio` and `rayon` are both external, so every block that
touches either is `illustrative`. `std::thread`, `std::sync::mpsc`, and `std::sync::{Arc, Mutex}`
need no external crate, so the thread half of this document compiles and passes the gate for
real. Those examples are marked `good` and `bad-behavior`, like any other example in this
plugin's reference set. Async/await syntax itself is part of the language, not part of Tokio.
That is why a few of the async examples below also compile for real, by constructing and
inspecting a future without an executor to run it on.

## Send bounds propagate through what a future holds across `.await`

An `async fn` desugars to an anonymous type implementing `Future`. Whatever is still alive at an
`.await` point has to survive the suspension, so it becomes a field of that generated type. The
type's `Send`-ness follows directly: it is `Send` only if every value alive across one of its
await points is itself `Send`.

This has nothing to do with the function's signature or its parameter types in isolation. A
`Future` can be built from perfectly `Send` inputs and still end up `!Send`, because of what it
happens to be holding at the moment it yields.

Nothing checks this until something demands it. `tokio::spawn`'s signature carries `F: Future +
Send + 'static` unconditionally. That bound is checked at compile time against the future's
type, not against which runtime flavor eventually polls it, so it applies exactly as much on a
single-threaded `current_thread` runtime as on a multi-threaded one. Only `block_on`, which polls
the future in place on the calling thread, and `spawn_local`, which is restricted to a
`LocalSet` running on that same thread, skip the `Send` bound. Nothing that ends up on
`tokio::spawn` avoids it, however single-threaded the executor running it turns out to be.

That requirement is not special to `tokio::spawn` itself — it propagates. Any function that is
generic over a future and forwards it to `spawn` has to repeat the same bound. So does every caller
further up the chain that wants to stay generic over what kind of future it accepts.

The next two blocks demonstrate the underlying mechanism without needing Tokio or any executor at
all. `require_send` stands in for the bound Tokio's own `spawn` enforces. The compiler checks it
the moment a future is handed to a function that demands `Send`, whether or not anything ever
polls that future:

```rust
// bad-gate
use std::rc::Rc;

fn require_send<T: Send>(_future: T) {}

async fn holds_rc_across_await() {
    let counted = Rc::new(0);
    std::future::ready(()).await;
    println!("{counted}");
}

fn main() {
    require_send(holds_rc_across_await());
}
```

`counted` is an `Rc`, which is `!Send`, and it is still needed after the `.await`, so it has to
survive the suspension as part of the generated future's state. That makes the whole future
`!Send`, and `require_send` rejects it — the same rejection `tokio::spawn(holds_rc_across_await())`
would produce on a multi-threaded runtime.

The fix is structural, not a suppression. End the `!Send` value's lifetime before the await point,
with an ordinary block scope, so it never becomes part of the future's saved state:

```rust
// good
use std::rc::Rc;

fn require_send<T: Send>(_future: T) {}

async fn computes_before_await() -> i32 {
    let value = {
        let counted = Rc::new(41);
        *counted + 1
    };
    std::future::ready(()).await;
    value
}

fn main() {
    require_send(computes_before_await());
}
```

`counted` now goes out of scope before the `.await`, so nothing `!Send` is left for the generated
future to hold across the suspension, and `require_send` accepts it.

The propagation itself needs Tokio to show concretely, so this next block is `illustrative`. A
generic wrapper around `tokio::spawn` has to restate the same two bounds `spawn` itself demands.
This is what "the bound propagates" means in practice: one layer at a time, up through every
function that wants to stay generic over the future it is handed:

```rust
// illustrative
fn spawn_task<F>(future: F) -> tokio::task::JoinHandle<F::Output>
where
    F: std::future::Future + Send + 'static,
    F::Output: Send + 'static,
{
    tokio::spawn(future)
}
```

`tokio::spawn` returns that `JoinHandle`, and nothing forces a caller to keep it.
`tokio::spawn(async { ... });`, with the return value discarded, is the async analogue of
`SKILL.md`'s own judgment rule about a discarded `Result` sitting in a shadowed binding. The task
still runs, detached, but whatever it produces (including a panic inside it) has nowhere left to
go. Dropping the handle does not stop the task or propagate its panic; it only gives up the one
way to observe how the task ended. Verified directly: a spawned task that panics, with its
`JoinHandle` dropped, prints the default panic message to stderr, and the panic stays confined to
that task's own worker thread. The spawning task, and the process as a whole, run to completion
and exit `0`, never seeing an `Err`. Awaiting the same handle instead turns that panic into an
ordinary `Err(JoinError)` the caller can match on. The same holds for a task whose body returns
`Err(_)` rather than panicking. With the handle dropped, that `Err` is discarded the moment the
task finishes, exactly as `let _ = result;` discards one now. Keep the handle, at minimum long
enough to await it, whenever a spawned task's success is not optional.

## Cancellation safety: what a dropped future leaves behind

`tokio::select!` polls every branch's future and, the moment one of them completes, drops every
other branch's future without polling it again. Cancellation safety is the question that dropped
future raises: what state does it leave behind at the exact point it was interrupted?

A cancel-safe operation is all-or-nothing: either it has not yet produced any side effect the
caller cannot see, or whatever it already produced is fully captured in what it already returned.
Dropping it mid-flight loses nothing.

An operation that is not cancel-safe can have already done something irreversible (consumed bytes
from a socket, for instance) without that having been reported back anywhere. Dropping it loses
that work silently.

Some `tokio` primitives commonly used inside `select!`, and where they fall:

- **Cancel-safe:** `mpsc::Receiver::recv` (an item is either fully received or never taken off the
  queue), `oneshot::Receiver` awaited as a future, `time::sleep`, `TcpListener::accept`, and
  `AsyncReadExt::read` (one call either completes and reports how many bytes it read, or is
  cancelled having consumed nothing from the source).
- **Not cancel-safe:** `AsyncReadExt::read_exact` and `AsyncWriteExt::write_all`. Both are built
  from multiple smaller operations internally. Cancelling one mid-loop can leave bytes already
  consumed from the socket, or already written to it, with no return value to tell the caller how
  far it got.

`Mutex::lock` deserves its own entry rather than a place on either list, because it fails this
document's cancel-safety test in a way the other primitives above do not. It never partially
acquires the lock, so cancelling it before it resolves never leaves the mutex half-held. But
Tokio's own source documents a real cost to cancelling it anyway: "This method uses a queue to
fairly distribute locks in the order they were requested. Cancelling a call to `lock` makes you
lose your place in the queue."

A repeated `select! { ... = mutex.lock() => ..., ... = timeout =>
... }` inside a retry loop can starve the task waiting on the lock. Every time the timeout branch
wins, the next `lock()` call re-enters the queue at the back. A task racing the same timeout
against the same lock on every iteration can then lose its place indefinitely, while less
contested tasks cut ahead of it. Read `Mutex::lock` as narrowly safe (no partial acquisition) but
not safe to race against a timeout in a loop the way `read` or `recv` are.

## `select!` and the branch that loses

The pair below makes the `read_exact` case concrete. Both are `illustrative`, because both need
`tokio::net::TcpStream`.

```rust
// illustrative
use std::time::Duration;

use tokio::io::AsyncReadExt;
use tokio::net::TcpStream;

async fn read_header_or_timeout(stream: &mut TcpStream, timeout: Duration) -> Option<[u8; 4]> {
    let mut header = [0u8; 4];
    tokio::select! {
        result = stream.read_exact(&mut header) => {
            result.ok()?;
            Some(header)
        }
        () = tokio::time::sleep(timeout) => None,
    }
}
```

If the timeout branch wins while `read_exact` has already pulled some, but not all, of the four
header bytes off the socket, those bytes are not left sitting in the socket for the next read.
Tokio's own documentation on `read_exact`'s cancel safety says plainly that "some data may already
have been read into `buf`," so the bytes it already consumed from the socket do land in `header`.

What is lost is the count: cancelling the future throws away the in-progress read before it can
report how many of the four bytes arrived. `header` itself goes out of scope the moment this
function returns `None`, discarding whatever it held. The stream is now desynchronized from the
framing the protocol expects: the bytes already consumed are gone from the socket and never
processed, and every read after this one is misaligned.

The fix does not avoid `select!` — it avoids racing a non-cancel-safe operation inside one.
`AsyncReadExt::read` is cancel-safe. Looping on it, and accumulating into a buffer that lives
across each iteration, means a lost race only drops the in-flight call, never a byte that call had
already reported:

```rust
// illustrative
use std::time::Duration;

use tokio::io::AsyncReadExt;
use tokio::net::TcpStream;

async fn read_header_or_timeout_fixed(
    stream: &mut TcpStream,
    timeout: Duration,
) -> Option<[u8; 4]> {
    let mut header = [0u8; 4];
    let mut filled = 0;
    while filled < header.len() {
        tokio::select! {
            result = stream.read(&mut header[filled..]) => {
                let n = result.ok()?;
                if n == 0 {
                    return None;
                }
                filled += n;
            }
            () = tokio::time::sleep(timeout) => return None,
        }
    }
    Some(header)
}
```

`filled` only ever advances by a count `read` reported, and `read` never reports a count without
those bytes already being safely in `header`. A lost race here means "no header yet," never "half
a header, and the stream no longer agrees with us about where the next one starts."

The same reasoning applies to `mpsc::Receiver::recv` used directly as a `select!` branch. It needs
no fix at all, because it is already cancel-safe: an item that has not been received yet stays on
the channel if this branch loses, ready for the next call.

```rust
// illustrative
use std::time::Duration;

use tokio::sync::mpsc;

async fn drain_with_timeout(mut rx: mpsc::Receiver<u32>, idle: Duration) -> u64 {
    let mut total = 0u64;
    loop {
        tokio::select! {
            maybe_item = rx.recv() => {
                match maybe_item {
                    Some(item) => total += u64::from(item),
                    None => break,
                }
            }
            () = tokio::time::sleep(idle) => break,
        }
    }
    total
}
```

## Test outbound deadlines and concurrency together

In Tokio, acquire a `tokio::sync::Semaphore` permit before starting `tokio::time::timeout` on
the outbound future. Hold the permit until that future completes or is dropped. A semaphore
limits active calls. For a stream of requests, also bound the input queue.

This doctest drives the deadline and transport by hand. The driver polls again after each
state change, so these test futures need neither timers nor wake notifications.

```rust
// good slug=rust_async_client_contract
use std::cell::Cell;
use std::future::{Future, poll_fn};
use std::pin::{Pin, pin};
use std::task::{Context, Poll, Waker};

struct Permit<'a>(&'a Cell<usize>);

impl Drop for Permit<'_> {
    fn drop(&mut self) {
        self.0.set(self.0.get() + 1);
    }
}

#[derive(Default)]
struct Fake {
    released: Cell<bool>,
    started: Cell<usize>,
    active: Cell<usize>,
    peak: Cell<usize>,
    completed: Cell<usize>,
    cancelled: Cell<usize>,
}

struct Parked<'a> {
    fake: &'a Fake,
    completed: bool,
}

impl Drop for Parked<'_> {
    fn drop(&mut self) {
        self.fake.active.set(self.fake.active.get() - 1);
        if !self.completed {
            self.fake.cancelled.set(self.fake.cancelled.get() + 1);
        }
    }
}

impl Fake {
    async fn request(&self) {
        self.started.set(self.started.get() + 1);
        self.active.set(self.active.get() + 1);
        self.peak.set(self.peak.get().max(self.active.get()));
        let mut parked = Parked {
            fake: self,
            completed: false,
        };
        poll_fn(|_| {
            if self.released.get() {
                Poll::Ready(())
            } else {
                Poll::Pending
            }
        })
        .await;
        parked.completed = true;
        self.completed.set(self.completed.get() + 1);
        drop(parked);
    }
}

#[derive(Debug, PartialEq)]
struct TimedOut;

async fn call(
    slots: &Cell<usize>,
    expired: &Cell<bool>,
    transport: impl Future<Output = ()>,
) -> Result<(), TimedOut> {
    let _permit = poll_fn(|_| match slots.get().checked_sub(1) {
        Some(left) => {
            slots.set(left);
            Poll::Ready(Permit(slots))
        }
        None => Poll::Pending,
    })
    .await;
    let mut request = pin!(transport);
    poll_fn(|cx| {
        if expired.get() {
            Poll::Ready(Err(TimedOut))
        } else {
            request.as_mut().poll(cx).map(Ok)
        }
    })
    .await
}

async fn ignores_deadline(
    slots: &Cell<usize>,
    _expired: &Cell<bool>,
    transport: impl Future<Output = ()>,
) -> Result<(), TimedOut> {
    call(slots, &Cell::new(false), transport).await
}

fn poll<F: Future>(future: Pin<&mut F>) -> Poll<F::Output> {
    future.poll(&mut Context::from_waker(Waker::noop()))
}

/// # Panics
/// Panics if the client violates the contract or a negative control fails to expose its defect.
///
/// ```
/// rust_async_client_contract::verify_contract();
/// ```
pub fn verify_contract() {
    let fake = Fake::default();
    let slots = Cell::new(1);
    let expired = Cell::new(false);
    let mut hung = pin!(call(&slots, &expired, fake.request()));
    assert!(poll(hung.as_mut()).is_pending());
    expired.set(true);
    assert_eq!(poll(hung.as_mut()), Poll::Ready(Err(TimedOut)));
    assert_eq!(
        (fake.active.get(), fake.cancelled.get(), slots.get()),
        (0, 1, 1)
    );
    fake.released.set(true);
    assert_eq!(fake.completed.get(), 0);

    let fake = Fake::default();
    let slots = Cell::new(2);
    let expired = Cell::new(false);
    let mut calls = (0..5)
        .map(|_| Box::pin(call(&slots, &expired, fake.request())))
        .collect::<Vec<_>>();
    for request in &mut calls {
        assert!(poll(request.as_mut()).is_pending());
    }
    assert_eq!((fake.active.get(), fake.peak.get()), (2, 2));
    fake.released.set(true);
    for request in &mut calls {
        assert_eq!(poll(request.as_mut()), Poll::Ready(Ok(())));
    }
    assert_eq!(
        (fake.started.get(), fake.completed.get(), fake.active.get()),
        (5, 5, 0)
    );
    assert_eq!(fake.peak.get(), 2);

    // The faulty wrapper disconnects the caller's deadline from the transport.
    let fake = Fake::default();
    let mut ignored = pin!(ignores_deadline(&slots, &expired, fake.request()));
    assert!(poll(ignored.as_mut()).is_pending());
    expired.set(true);
    assert!(poll(ignored.as_mut()).is_pending());
    assert_eq!((fake.active.get(), fake.cancelled.get()), (1, 0));

    // Bypass admission: all five transports start on their first poll.
    let fake = Fake::default();
    let mut requests = (0..5).map(|_| Box::pin(fake.request())).collect::<Vec<_>>();
    for request in &mut requests {
        assert!(poll(request.as_mut()).is_pending());
    }
    assert_eq!(fake.peak.get(), 5);
}
```

## Never block inside an async task

An async runtime multiplexes many tasks onto a small pool of worker threads. A task only yields
control at an `.await` point where it is genuinely waiting on something. Between await points, it
runs to completion on whatever worker thread picked it up.

A call that blocks that thread at the OS level blocks every other task the scheduler had queued on
that same worker, not only the one that made the call. Blocking calls include `std::thread::sleep`,
a blocking mutex, blocking file or network I/O, and enough CPU-bound computation.

Nothing about this needs Tokio to demonstrate. It is a property of calling a blocking function from
inside an async one, and it compiles and passes the gate for real:

```rust
// bad-behavior
use std::time::Duration;

/// Pretends to process `payload`, then blocks the executor thread doing so.
///
/// A real handler like this normally awaits other operations too, such as
/// reading the request or writing the response. `std::future::ready` stands
/// in for that here, just to keep this a legitimate `async fn`. The
/// CPU-bound sleep after it is the antipattern this function exists to
/// show.
pub async fn handle_request_blocking(payload: Vec<u8>) {
    std::future::ready(()).await;
    std::thread::sleep(Duration::from_secs(1));
    drop(payload);
}
```

Nothing in the gate catches this. It compiles clean and passes clippy pedantic. Blocking a thread is
not a syntax error or a lint-shaped mistake — it is a scheduling mistake. A tool that checks one
function at a time, with no model of what else might be queued on the same worker, cannot see it.

`tokio::task::spawn_blocking` is the answer. It moves the blocking closure onto a thread pool
dedicated to blocking work, separate from the runtime's async worker threads. It hands back a
`JoinHandle` the async task can `.await`. Awaiting that handle is a genuine suspension point, so the
worker thread is free to run other tasks while the blocking call runs elsewhere. This needs Tokio to
show, so it is `illustrative`:

```rust
// illustrative
use std::time::Duration;

fn cpu_heavy(payload: &[u8]) -> usize {
    std::thread::sleep(Duration::from_secs(1));
    payload.len()
}

async fn handle_request(payload: Vec<u8>) -> usize {
    tokio::task::spawn_blocking(move || cpu_heavy(&payload))
        .await
        .expect("blocking task panicked")
}
```

## Threads and channels: the default before shared state

Before reaching for a shared lock, default to `std::thread` plus a channel. Message passing keeps
ownership of every piece of data unambiguous: exactly one thread has it at a time, and handing it
off is the only way another thread gets access. That means there is no lock to contend on, forget
to release, or hold longer than intended. This needs no external crate and compiles for real:

```rust
// good
use std::sync::mpsc;
use std::thread;

fn sum_in_parallel(chunks: Vec<Vec<i64>>) -> i64 {
    let (tx, rx) = mpsc::channel();
    for chunk in chunks {
        let tx = tx.clone();
        thread::spawn(move || {
            let sum: i64 = chunk.iter().sum();
            tx.send(sum).expect("receiver dropped before all workers finished");
        });
    }
    drop(tx);
    rx.iter().sum()
}

fn main() {
    let chunks = vec![vec![1, 2, 3], vec![4, 5], vec![6]];
    println!("{}", sum_in_parallel(chunks));
}
```

Each worker thread owns its chunk outright, computes independently, and reports back exactly once.
Dropping the main thread's own `tx` after spawning is what lets `rx.iter()` end, once every worker
has sent and every clone of `tx` has gone out of scope. Without that drop, the receiver would wait
forever for a sender that will never arrive.

## `rayon` for data parallelism

Threads plus a channel suit one-off, coarse-grained parallel work: split the input, hand each piece
to a thread, collect the results. `rayon` is a better fit for parallelizing a transform over a
collection. It manages a work-stealing thread pool for you and gives iterator adapters (`par_iter`
and its relatives) that look like the sequential ones. `rayon` is an external crate, so this is
`illustrative`:

```rust
// illustrative
use rayon::prelude::*;

fn sum_in_parallel(data: &[i64]) -> i64 {
    data.par_iter().sum()
}
```

Reach for `rayon` when the parallelism is a data-parallel map or reduce over a collection you
already have in memory. Reach for `std::thread` and a channel when the work is a fixed, small
number of heterogeneous tasks that each report back once. That shape does not need a general
work-stealing pool, and a channel already handles the handoff.

## `Arc<Mutex<T>>` reached for by reflex, and the case where it's right

The version below solves the exact same problem as `sum_in_parallel` above (sum some chunks in
parallel), but reaches for a shared lock instead of a channel. It still compiles, and clippy
pedantic has nothing to say about it:

```rust
// bad-behavior
use std::sync::{Arc, Mutex};
use std::thread;

fn sum_in_parallel(chunks: Vec<Vec<i64>>) -> i64 {
    let results = Arc::new(Mutex::new(Vec::new()));
    let mut handles = Vec::new();
    for chunk in chunks {
        let results = Arc::clone(&results);
        handles.push(thread::spawn(move || {
            let sum: i64 = chunk.iter().sum();
            results
                .lock()
                .expect("worker thread never panics while holding the lock")
                .push(sum);
        }));
    }
    for handle in handles {
        handle.join().expect("worker thread panicked");
    }
    results.lock().expect("no thread holds the lock here").iter().sum()
}

fn main() {
    let chunks = vec![vec![1, 2, 3], vec![4, 5], vec![6]];
    println!("{}", sum_in_parallel(chunks));
}
```

This is the shape `SKILL.md`'s ownership trap warns about: a message-passing problem wearing a
lock. Every worker still computes independently and reports its result exactly once — the task
never needed shared state at all, only a way to send a value back.

The lock adds contention on every push, a `Vec` that every thread must serialize access to, and no
benefit over the channel version above in exchange. Nothing here is a bug; it is simply the wrong
tool for a task shaped like "each worker computes something and hands it off once."

`Arc<Mutex<T>>` earns its place when the state is not a one-time handoff. It is genuinely shared
and mutated repeatedly, by threads that do not hand ownership to each other and have no single
moment to gather a result into.

A cache that multiple worker threads read from and populate over time is the honest case. No
channel can carry this. A channel connects one sender to one receiver for a value that moves once,
but this state is read and written by every thread, in any order, for as long as the cache exists:

```rust
// good
use std::collections::HashMap;
use std::sync::{Arc, Mutex};
use std::thread;

type SharedCache = Arc<Mutex<HashMap<u32, u64>>>;

fn cached_square(cache: &SharedCache, key: u32) -> u64 {
    *cache
        .lock()
        .expect("cache mutex poisoned")
        .entry(key)
        .or_insert_with(|| u64::from(key) * u64::from(key))
}

fn main() {
    let cache: SharedCache = Arc::new(Mutex::new(HashMap::new()));
    let mut handles = Vec::new();
    for key in [3, 7, 3, 9] {
        let cache = Arc::clone(&cache);
        handles.push(thread::spawn(move || cached_square(&cache, key)));
    }
    for handle in handles {
        println!("{}", handle.join().expect("worker thread panicked"));
    }
}
```

No natural owner exists for this cache — it is not any one worker's data, handed off once and
done. Ask which shape a task has before reaching for the lock. A one-time report back to a single
owner is a channel. State with no owner, read and written for as long as it lives, is where
`Arc<Mutex<T>>` is genuinely right.

`cached_square` holds the lock exactly once per call, across the whole check-and-maybe-insert with
`HashMap::entry`, rather than locking once to check and again to insert.

An earlier version of this example released the lock between those two steps, which is a
check-then-act race. Two threads racing on the same missing key could both find it absent, both
compute it, and both insert, with the second insert winning. That race is harmless here only
because `cached_square` is pure and a duplicate computation wastes work rather than causing harm.
This is exactly the case an example should not teach as the default shape. A reader who copies it
into a case where recomputation is not free, or has a side effect, inherits a real bug.

Holding the lock across the whole `entry` call closes that race: only one thread can ever be
inside the entry for a given key at a time, so the closure passed to `or_insert_with` runs at most
once per key.
