---
title: "Sample reference"
---

# Sample reference

A minimal document exercising the marker parser.

```rust
// good
fn main() {
    println!("hi");
}
```

```rust
// bad-gate edition=2021
fn oops() -> i32 {
    "not an integer"
}
```

```rust
// good
# use std::collections::HashMap;
#[derive(Debug)]
struct Point {
    x: i32,
    y: i32,
}

fn main() {
    let mut points: HashMap<&str, Point> = HashMap::new();
    points.insert("origin", Point { x: 0, y: 0 });
}
```
