# Services: `axum` handlers, `tower` layers, `tracing` spans, and shutdown

Getting `axum`, `tower`, or `tracing` backwards produces one of two outcomes. Either the code
compiles clean but misbehaves at runtime, or it fails with an error message that does not say what
went wrong. This document tells those two outcomes apart before a reader has to.

A service built on `axum` leans on three crates, each owning one concern. `axum` turns an HTTP
request into typed arguments and a typed response. `tower` composes middleware around that
conversion. `tracing` records what happened along the way.

Every outbound call needs a deadline, and every queue needs a bound. Set the `reqwest` client or
request timeout explicitly so the call carries its deadline. Use `tokio::sync::mpsc::channel` with
a capacity when work can accumulate. Choose the capacity from the service's load budget, then decide
whether a full queue waits, rejects work, or sheds it. An unbounded channel only moves the overload
into memory.

**A note on what compiles here.** `axum`, `tower`, and `tracing` are all external crates. This
plugin's test harness writes no `[dependencies]` section into the crates it generates (the same
limitation `rust-errors.md` describes in full), so every block that touches one of the three is
marked `illustrative`: checked for valid syntax only, never compiled, linted, or run.

Every behavioral claim next to such a block instead rests on a real, verified run in a scratch
crate outside this plugin's shipped gate. That scratch crate used genuine dependencies (`axum =
"0.8.9"`, `tower = "0.5.3" (features = ["util"])`, `tokio = "1.53.1" (features = ["full"])`, `serde
= "1.0.229" (features = ["derive"])`, `serde_json = "1.0.151"`, `http-body-util = "0.1.5"`,
`tracing = "0.1.44"`, and `tracing-subscriber = "0.3.23"`), and it was built, run, and checked
against `strict-lints.toml`'s `[lints.clippy]` table on this machine under rustc 1.98.0. Every
transcript below was recaptured from that exact, gate-passing source.

Some claims need no external crate at all: a trait bound demonstrated with a hand-rolled stand-in,
`std::sync::Arc` for shared state ownership, and `std::sync::MutexGuard` for holding a guard across
an `.await`. Those blocks are ordinary compiled Rust, checked for real by the harness like every
other document in this set.

This document assumes `rust-async.md`'s Tokio material (cancellation safety, never blocking
inside a task, the message-passing-versus-lock judgment call) and does not repeat it. Every
handler and middleware example below runs on Tokio underneath; nothing here contradicts it.

## What makes a type a valid extractor

An `axum` handler's parameters are not read off the request positionally. Each one is pulled out
by calling a trait method on its own type. `Path<String>` knows how to read itself from a
request. `Json<Payload>` knows how to read itself from a different part of the same request.
Neither one knows anything about the other. Two separate traits govern which part a parameter is
allowed to read.

`FromRequestParts` reads only the request's parts (its URI, its headers, its extensions) and
never touches the body. `Path`, `Query`, and header extractors all implement it.

`FromRequest` reads the whole request, body included, by taking ownership of it. `Json`, `Bytes`,
and `Form` all implement it. A handler may take at most one such extractor, because taking
ownership of the whole request leaves nothing behind for anything to run afterward.

That split is the entire reason for the ordering rule. Every extractor before the last one must
implement `FromRequestParts`, borrowing the request instead of consuming it. Only the last one is
allowed to be a `FromRequest` extractor that takes the whole thing by value. The shape below is
not axum's own machinery. It is a hand-rolled stand-in for the same two traits, small enough to
compile and check as ordinary Rust with no external crate at all:

```rust
// good
pub struct Request {
    pub uri: String,
    pub body: Vec<u8>,
}

/// A stand-in for `axum::extract::FromRequestParts`: borrows the request
/// and leaves the rest of it -- including the body -- untouched.
pub trait FromParts: Sized {
    fn from_parts(request: &mut Request) -> Option<Self>;
}

/// A stand-in for `axum::extract::FromRequest`: consumes the whole
/// request, body included.
pub trait FromBody: Sized {
    fn from_body(request: Request) -> Option<Self>;
}

pub struct RequestId(pub String);

impl FromParts for RequestId {
    fn from_parts(request: &mut Request) -> Option<Self> {
        Some(Self(request.uri.clone()))
    }
}

pub struct Payload(pub Vec<u8>);

impl FromBody for Payload {
    fn from_body(request: Request) -> Option<Self> {
        Some(Self(request.body))
    }
}

/// Mirrors the shape every two-argument axum handler takes: a `FromParts`
/// extractor before a `FromBody` extractor, never the reverse. `from_body`
/// takes the whole `Request` by value, so once it runs there is no request
/// left for a `FromParts` extractor to borrow afterward.
pub fn dispatch<P: FromParts, B: FromBody>(mut request: Request) -> Option<(P, B)> {
    let parts = P::from_parts(&mut request)?;
    let payload = B::from_body(request)?;
    Some((parts, payload))
}
```

Swap the two calls inside `dispatch`, and the same program stops compiling. This is not a matter
of style: `request` is already gone by the time the second call needs it:

```rust
// bad-gate
pub struct Request {
    pub uri: String,
    pub body: Vec<u8>,
}

pub trait FromParts: Sized {
    fn from_parts(request: &mut Request) -> Option<Self>;
}

pub trait FromBody: Sized {
    fn from_body(request: Request) -> Option<Self>;
}

pub struct RequestId(pub String);

impl FromParts for RequestId {
    fn from_parts(request: &mut Request) -> Option<Self> {
        Some(Self(request.uri.clone()))
    }
}

pub struct Payload(pub Vec<u8>);

impl FromBody for Payload {
    fn from_body(request: Request) -> Option<Self> {
        Some(Self(request.body))
    }
}

// Body-consuming `from_body` moved before `from_parts`.
pub fn dispatch_reversed<P: FromParts, B: FromBody>(mut request: Request) -> Option<(P, B)> {
    let payload = B::from_body(request)?;
    let parts = P::from_parts(&mut request)?;
    Some((parts, payload))
}
```

Real, verified `cargo build` output against that exact function:

```text
error[E0382]: borrow of moved value: `request`
  --> src/lib.rs:33:31
   |
31 | pub fn dispatch_reversed<P: FromParts, B: FromBody>(mut request: Request) -> Option<(P, B)> {
   |                                                     ----------- move occurs because `request` has type `Request`, which does not implement the `Copy` trait
32 |     let payload = B::from_body(request)?;
   |                                ------- value moved here
33 |     let parts = P::from_parts(&mut request)?;
   |                               ^^^^^^^^^^^^ value borrowed here after move
```

`B::from_body(request)` on the first line takes `request` by value, the same way a real
`FromRequest` extractor takes ownership of the whole `Request<Body>` axum hands it. Once that
call runs, `request` is gone, so `P::from_parts(&mut request)` on the next line has nothing left
to borrow. That is the real mechanism behind axum's ordering rule. A `FromRequest` extractor
consumes the entire request, including whatever a `FromRequestParts` extractor still needed. So
it can only ever run once nothing else is left to extract.

The real thing, correctly ordered, is a `Path` extractor before a `Json` extractor:

```rust
// illustrative
use axum::extract::{Json, Path};
use axum::http::StatusCode;
use axum::routing::post;
use axum::Router;
use serde::{Deserialize, Serialize};

#[derive(Debug, Deserialize)]
struct NewWidget {
    weight_g: u32,
}

#[derive(Debug, Serialize)]
struct Widget {
    id: String,
    weight_g: u32,
}

// `Path<String>` implements `FromRequestParts`; `Json<NewWidget>` implements
// `FromRequest`. The body-consuming extractor is last.
async fn create_widget(
    Path(id): Path<String>,
    Json(new): Json<NewWidget>,
) -> (StatusCode, Json<Widget>) {
    (
        StatusCode::CREATED,
        Json(Widget { id, weight_g: new.weight_g }),
    )
}

fn app() -> Router {
    Router::new().route("/widgets/{id}", post(create_widget))
}
```

Run for real against a `POST /widgets/w-1` request carrying `{"weight_g": 42}`, driven through
`tower::ServiceExt::oneshot` rather than a bound socket, so the request never leaves the process:

```text
status: 201 Created
body: {"id":"w-1","weight_g":42}
```

Swap the two parameters and the exact same program stops compiling. `Json` moved before `Path`
means the body-consuming extractor is no longer last:

```rust
// illustrative
use axum::extract::{Json, Path};
use axum::http::StatusCode;
use axum::routing::post;
use axum::Router;
use serde::{Deserialize, Serialize};

#[derive(Debug, Deserialize)]
struct NewWidget {
    weight_g: u32,
}

#[derive(Debug, Serialize)]
struct Widget {
    id: String,
    weight_g: u32,
}

// Body-consuming `Json<NewWidget>` moved before `Path<String>`. `Json`
// implements `FromRequest`, not `FromRequestParts`, so it cannot appear
// anywhere but last.
async fn create_widget(
    Json(new): Json<NewWidget>,
    Path(id): Path<String>,
) -> (StatusCode, Json<Widget>) {
    (
        StatusCode::CREATED,
        Json(Widget { id, weight_g: new.weight_g }),
    )
}

fn app() -> Router {
    Router::new().route("/widgets/{id}", post(create_widget))
}
```

Real, verified `cargo build` output against that exact program, trimmed of the parts that only
name a local temp-file path:

```text
error[E0277]: the trait bound `fn(Json<NewWidget>, Path<...>) -> ... {create_widget}: Handler<_, _>` is not satisfied
   --> src/main.rs:35:47
    |
 35 |     Router::new().route("/widgets/{id}", post(create_widget))
    |                                          ---- ^^^^^^^^^^^^^ the trait `Handler<_, _>` is not implemented for fn item `fn(Json<NewWidget>, Path<String>) -> ... {create_widget}`
    |                                          |
    |                                          required by a bound introduced by this call
    |
    = note: Consider using `#[axum::debug_handler]` to improve the error message
note: required by a bound in `post`
   --> .../axum-0.8.9/src/routing/method_routing.rs:167:16
    |
167 |             H: Handler<T, S>,
    |                ^^^^^^^^^^^^^ required by this bound in `post`
```

Nothing here mentions "body" or "order" by name, and the error shape differs from
`dispatch_reversed`'s. axum generates its `Handler` implementations for tuples of extractors ahead
of time, with the body-consuming bound relaxed only in the last position. So `post(create_widget)`
never gets as far as trying the extractors in order — it fails to find a matching `Handler` impl
at all and reports that instead.

The root cause underneath both errors is the same one. `create_widget`'s `Json` extractor would
need to consume the whole request before `Path` got a chance to borrow it — exactly the ordering
`dispatch_reversed` demonstrated failing directly.

The fix is the one this section already showed: put the body-consuming extractor last.

Every handler shown so far returns its success value directly and cannot fail. A real handler
needs a third way to report an error, distinct from the two `rust-errors.md` already covers. Those
two: a library caller matching a `thiserror` enum's variants, and a binary caller reading a
message `anyhow` put on a terminal. Neither applies here — nothing reads a handler's error from a
terminal, and nothing further up the call stack matches it as a Rust value. It has to become an
HTTP response instead, and `axum::response::IntoResponse` is the trait that does that conversion.

A handler can return `Result<T, E>` when both `T` and `E` implement `IntoResponse`. An `Err` then
turns into a response through `E::into_response` (a status code and a body), the same way an `Ok`
turns into one through `T`.

The output below is real and verified: a handler returning `Result<Json<Widget>, AppError>`, where
`AppError::into_response` maps its one variant to `(StatusCode::NOT_FOUND, "widget not found")`.
It ran against a request for a widget that exists and one that does not:

```text
w-1: status=200 OK body={"id":"w-1","weight_g":42}
w-missing: status=404 Not Found body=widget not found
```

## Ownership in a shared application state type

Every handler in a real service needs to reach some shared state — a database pool, an
in-memory cache, configuration read once at startup. `axum` hands each handler a clone of that
state through `axum::extract::State`, once per request, so the state type's own `Clone` impl runs
on every request the service handles. What that clone costs is an ownership decision, not an
axum decision.

```rust
// good
use std::collections::HashMap;
use std::sync::{Arc, Mutex};

pub struct Config {
    pub max_connections: u32,
}

/// The state handed to every handler through `axum::extract::State`. Only
/// `cache` is genuinely mutated per request; `config` is set once at
/// startup and read from every handler afterward.
#[derive(Clone)]
pub struct AppState {
    pub config: Arc<Config>,
    pub cache: Arc<Mutex<HashMap<String, u64>>>,
}

/// Reads a value set once at startup. Needs no lock at all.
pub fn max_connections(state: &AppState) -> u32 {
    state.config.max_connections
}

/// # Panics
///
/// Panics if `state.cache`'s mutex is poisoned.
pub fn cached_len(state: &AppState, key: &str) -> Option<u64> {
    state.cache.lock().expect("state.cache mutex poisoned").get(key).copied()
}
```

Cloning `AppState` here costs two atomic increments (one per `Arc` field), never a copy of
`config`'s or `cache`'s actual contents. A handler that only ever calls `max_connections` never
touches a lock, because `config` does not have one.

The version below solves the same problem with one lock around everything, including the value
that never changes after startup:

```rust
// bad-behavior
use std::collections::HashMap;
use std::sync::{Arc, Mutex};

pub struct Config {
    pub max_connections: u32,
}

struct Inner {
    config: Config,
    cache: HashMap<String, u64>,
}

/// One lock guards everything, including `config`, which nothing ever
/// mutates after startup.
#[derive(Clone)]
pub struct AppState {
    inner: Arc<Mutex<Inner>>,
}

/// # Panics
///
/// Panics if `state.inner`'s mutex is poisoned.
pub fn max_connections(state: &AppState) -> u32 {
    state.inner.lock().expect("state.inner mutex poisoned").config.max_connections
}

/// # Panics
///
/// Panics if `state.inner`'s mutex is poisoned.
pub fn cached_len(state: &AppState, key: &str) -> Option<u64> {
    state.inner.lock().expect("state.inner mutex poisoned").cache.get(key).copied()
}
```

This compiles clean and passes clippy pedantic exactly like the first version — nothing here is a
defect a lint catches. It is `SKILL.md`'s third ownership trap again, wearing a request-handler
shape instead of a worker-thread shape. Reaching for `Arc<Mutex<T>>` around the *whole* state
serializes every request that merely reads `config.max_connections` behind every request that
mutates `cache`, for no reason connected to what `config` needs. Split the lock down to the field
that is genuinely mutated, and a read-only field costs nothing to read concurrently.

## `tower` layer order depends on how the layers are added

A `tower::Layer` wraps a service in another service. Handing several layers to a `Router` builds
a stack of wrappers around the handler. Which wrapper ends up on the outside (the one a request
reaches first and a response reaches last) depends on how the layers were added. That order is
easy to get backwards.

Calling `Router::layer` more than once, one layer per call, is the version that surprises
readers. Each call wraps the *entire* router built so far in one more layer, so the
most-recently-added call becomes the new outermost wrapper. A layer added last runs first.

```rust
// illustrative
use axum::extract::Request;
use axum::middleware::{self, Next};
use axum::response::Response;
use axum::routing::get;
use axum::Router;

async fn a_mw(request: Request, next: Next) -> Response {
    println!("a: entering");
    let response = next.run(request).await;
    println!("a: leaving");
    response
}

async fn b_mw(request: Request, next: Next) -> Response {
    println!("b: entering");
    let response = next.run(request).await;
    println!("b: leaving");
    response
}

async fn c_mw(request: Request, next: Next) -> Response {
    println!("c: entering");
    let response = next.run(request).await;
    println!("c: leaving");
    response
}

async fn handler() -> &'static str {
    println!("handler");
    "ok"
}

fn separate_calls() -> Router {
    Router::new()
        .route("/", get(handler))
        .layer(middleware::from_fn(a_mw))
        .layer(middleware::from_fn(b_mw))
        .layer(middleware::from_fn(c_mw))
}
```

Sent one request each, real output from that exact router:

```text
--- three separate .layer() calls: a, then b, then c ---
c: entering
b: entering
a: entering
handler
a: leaving
b: leaving
c: leaving
```

`c`, the layer added last, is entered first and left last — it is the outermost wrapper. `a`, the
layer added first, sits innermost, right next to the handler. Reading the chain of `.layer()`
calls top to bottom describes the wrapping order from the inside out, not the order a request
traverses.

Collecting the same three layers into one `tower::ServiceBuilder` and handing that single builder
to one `Router::layer` call produces the opposite, and matches what most readers expect on first
read:

```rust
// illustrative
use axum::extract::Request;
use axum::middleware::{self, Next};
use axum::response::Response;
use axum::routing::get;
use axum::Router;
use tower::ServiceBuilder;

async fn a_mw(request: Request, next: Next) -> Response {
    println!("a: entering");
    let response = next.run(request).await;
    println!("a: leaving");
    response
}

async fn b_mw(request: Request, next: Next) -> Response {
    println!("b: entering");
    let response = next.run(request).await;
    println!("b: leaving");
    response
}

async fn c_mw(request: Request, next: Next) -> Response {
    println!("c: entering");
    let response = next.run(request).await;
    println!("c: leaving");
    response
}

async fn handler() -> &'static str {
    println!("handler");
    "ok"
}

fn one_builder() -> Router {
    Router::new().route("/", get(handler)).layer(
        ServiceBuilder::new()
            .layer(middleware::from_fn(a_mw))
            .layer(middleware::from_fn(b_mw))
            .layer(middleware::from_fn(c_mw)),
    )
}
```

```text
--- one ServiceBuilder collecting a, then b, then c ---
a: entering
b: entering
c: entering
handler
c: leaving
b: leaving
a: leaving
```

`a`, listed first inside the builder, is entered first here — top-to-bottom reading order matches
execution order. Both transcripts above came from the same process, same `axum` and `tower`
versions, same three middleware functions; the only change was which API added them. Collecting a
middleware stack into one `ServiceBuilder` and handing it to a single `Router::layer` call keeps
the order a reader sees on the page the same as the order a request travels. That holds rather
than chaining several separate `Router::layer` calls.

## A `tracing` span guard held across an `.await` can leak onto another task

`tracing::Span::enter()` returns a guard, `Entered`, that pushes its span onto a thread-local
stack when created and pops it when dropped. Inside an ordinary, synchronous function, that guard
is dropped at the end of the scope, and the span it names covers exactly that scope.

Inside an `async fn`, dropping happens somewhere else than a reader expects. A value still in
scope at an `.await` point is saved as part of the generated future's state, not dropped, because
the function has not finished — it has only suspended. If that value is a span guard, the span
stays pushed on the thread-local stack for as long as the future sits suspended, on whatever
thread last polled it.

That is a real correctness bug, not a style complaint. An async executor is free to poll a
different task on that same thread while the first one is suspended. Every span-aware log line
that different task emits then gets attributed to the span the first task never exited.

The underlying shape needs no `tracing` at all to see for real. `std::sync::MutexGuard` behaves
the same way — held past an `.await`, it is not dropped when the function suspends, and clippy has
a dedicated lint for exactly this:

```rust
// bad-gate
use std::sync::Mutex;

/// Increments `*counter`, holding the lock across an unrelated `.await`.
///
/// # Panics
///
/// Panics if `counter`'s mutex is poisoned.
pub async fn bad_increment(counter: &Mutex<i32>) {
    let mut guard = counter.lock().unwrap();
    *guard += 1;
    std::future::ready(()).await;
    drop(guard);
}
```

Verified against the shipped gate directly: this single function fails clippy pedantic with
`this MutexGuard is held across an await point (clippy::await_holding_lock)`, and nothing else.
Ending the guard's scope before the `.await` (the same fix `tracing`'s own documentation
recommends, and the one the rest of this section builds out) passes clean:

```rust
// good
use std::sync::Mutex;

/// Increments `*counter`, releasing the lock before the unrelated `.await`.
///
/// # Panics
///
/// Panics if `counter`'s mutex is poisoned.
pub async fn good_increment(counter: &Mutex<i32>) {
    {
        let mut guard = counter.lock().expect("counter mutex poisoned");
        *guard += 1;
    }
    std::future::ready(()).await;
}
```

`tracing` ships two different guards, and only one of them gets help from the compiler.
`Span::entered(self)` consumes the span and returns an owned `EnteredSpan`, deliberately made
`!Send`. Verified directly: passing one to a function bounded by `T: Send` fails with
`` `*mut ()` cannot be sent between threads safely ``. That is the same shape of rejection
`rust-async.md`'s `Rc`-across-`.await` example gets from a multi-threaded executor's `Send` bound.
That guard is `tracing`'s own answer to this exact mistake, and it works. A future that holds an
`EnteredSpan` across an `.await` is rejected by `tokio::spawn` before it ever runs.

`Span::enter(&self)` is the other guard, and it is the one this document has been using. It
borrows the span instead of consuming it and returns `Entered`, which carries no `!Send` marker.
Verified the same way: passing one to the identical `T: Send` function compiles clean without extra
configuration. This plugin's shipped `clippy.toml` closes that gap deterministically by listing
`tracing::span::Entered` and `tracing::span::EnteredSpan` in `await-holding-invalid-types` (backed
up structurally by `ast-grep`'s `rust-span-enter-across-await`). Without that configuration, the
only sign of trouble is the trace itself:

```rust
// illustrative
use tracing::{info, info_span};

async fn bad_task() {
    let span = info_span!("bad_task");
    let _guard = span.enter(); // held across the await below
    info!("about to await, guard still entered");
    tokio::time::sleep(std::time::Duration::from_millis(20)).await;
    info!("resumed after await");
}

async fn innocent_task() {
    info!("running, unrelated to bad_task");
    tokio::task::yield_now().await;
}
```

Run for real on a single-threaded Tokio runtime. `bad_task` is spawned and yields at its `.await`
before the timer fires. `innocent_task` is then spawned and polled on that same thread while
`bad_task` sits suspended:

```text
 INFO bad_task: tracing_spans: about to await, guard still entered
 INFO bad_task: tracing_spans: running, unrelated to bad_task
 INFO bad_task: tracing_spans: resumed after await
```

The second line is `innocent_task`'s own log call — it never created or entered `bad_task`'s
span, never mentions it in source, and is tagged with it anyway. The thread-local stack still had
`bad_task` pushed on it, because `_guard` was never dropped; it was sitting inside `bad_task`'s
suspended future, waiting for that future to resume.

`#[tracing::instrument]` is the fix, and it is not merely a shorter way to write `enter()`. It
wraps the whole `async fn` in a combinator that enters the span around each individual `poll`
call and exits it before returning control to the executor. So the span is never left pushed
across a suspension point, no matter how long the future sits idle:

```rust
// illustrative
use tracing::{info, instrument};

#[instrument]
async fn good_task() {
    info!("about to await");
    tokio::time::sleep(std::time::Duration::from_millis(20)).await;
    info!("resumed after await");
}

async fn innocent_task() {
    info!("running, unrelated to good_task");
    tokio::task::yield_now().await;
}
```

The identical interleaving, real output:

```text
 INFO good_task: tracing_spans: about to await
 INFO tracing_spans: running, unrelated to good_task
 INFO good_task: tracing_spans: resumed after await
```

`innocent_task`'s log line now carries no span at all, exactly as its own source says it should.
Reach for `#[instrument]` on any `async fn` that wants a span covering its body. Reach for
`span.enter()` only inside a function with no `.await` in it anywhere. And if that is true, an
ordinary synchronous helper called from async code is usually the simpler shape anyway.

## Graceful shutdown finishes in-flight requests before the server stops

A server that stops accepting connections the instant a shutdown signal arrives can cut off a
request already in progress mid-response. `axum::serve(...).with_graceful_shutdown(signal)` takes
a future. The moment that future resolves, the server stops accepting new connections but keeps
running until every connection already open finishes on its own.

```rust
// illustrative
use axum::routing::get;
use axum::Router;
use tokio::net::TcpListener;
use tokio::sync::oneshot;

async fn slow() -> &'static str {
    tokio::time::sleep(std::time::Duration::from_millis(300)).await;
    "slow done"
}

async fn run(listener: TcpListener, shutdown: oneshot::Receiver<()>) {
    let app = Router::new().route("/slow", get(slow));
    axum::serve(listener, app)
        .with_graceful_shutdown(async {
            shutdown.await.ok();
        })
        .await
        .expect("server encountered an I/O error");
}
```

Verified against a real listener on an ephemeral port. A request to `/slow` is sent and left in
flight, and the shutdown signal fires while that request is still 300 ms from finishing. Only
after both are settled does a second connection get attempted:

```text
main: sending shutdown signal while /slow is still in flight
server task: returned
main: in-flight request finished: Ok("HTTP/1.1 200 OK")
main: new connection after shutdown rejected: Connection refused (os error 111)
main: server task joined
```

The in-flight request completes with a normal `200 OK`, even though the shutdown signal fired
while it was still running. `with_graceful_shutdown` let it finish rather than cutting the
connection out from under it.

The connection attempted afterward gets `Connection refused`: the listener has genuinely stopped
accepting, not merely stopped routing.

`axum::serve`'s own future does not resolve until both are true. That is why `server task:
returned` and the in-flight result appear close together in the transcript above — the serve
future is what is waiting on the open connection to drain.

The transcript above fires shutdown from a `oneshot::Receiver` so the timing could be controlled
precisely. A real deployment fires it from the operating system instead: `Ctrl+C`, or a `SIGTERM`
from whatever supervises the process. The future handed to `with_graceful_shutdown` only needs to
resolve on whichever of those arrives first:

```rust
// illustrative
async fn shutdown_signal() {
    let ctrl_c = async {
        tokio::signal::ctrl_c()
            .await
            .expect("failed to install Ctrl+C handler");
    };

    #[cfg(unix)]
    let terminate = async {
        tokio::signal::unix::signal(tokio::signal::unix::SignalKind::terminate())
            .expect("failed to install signal handler")
            .recv()
            .await;
    };

    #[cfg(not(unix))]
    let terminate = std::future::pending::<()>();

    tokio::select! {
        () = ctrl_c => {},
        () = terminate => {},
    }
}
```

Everything this section already verified about `with_graceful_shutdown` (in-flight requests
finish, new connections are refused once shutdown starts) holds exactly the same way regardless
of what the shutdown future is. Only the signal source changes; the draining mechanism the earlier
transcript proved is the same one either way.
