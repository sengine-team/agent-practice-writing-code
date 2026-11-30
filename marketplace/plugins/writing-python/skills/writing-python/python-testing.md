# Python testing — craft (lazy)

Read only when SKILL.md §2 or Discipline sends you here for writing or changing tests.
Lazy by design. SKILL keeps the rule: tests run SCOPED; the full suite is serial and rare.
This file is how to write those tests without waste or false confidence.

## 1. Scoped pytest

Run only the tests that cover what you touched. Path or `-k` is enough for day-to-day work.

```bash
uv run pytest tests/parsers/                 # area you changed
uv run pytest tests/test_parse.py -k "empty" # narrower while fixing
```

Do not open with the whole tree after every edit. Lint and typecheck can stay whole-tree
because they are cheap. Tests are not.

## 2. Fixtures vs duplicated setup

Share setup with fixtures when the setup is real cost or shared state. Duplicate a few lines
when that keeps the test self-contained and easier to read.

Prefer a fixture for:

- temp dirs, sample files, DB/session handles
- objects many tests need with the same shape

Prefer inline setup when:

- the arrange step is three short lines unique to that test
- a fixture would hide the only fact the test cares about

Bad — fixture hides the interesting input:
```python
@pytest.fixture
def sample() -> dict[str, str]:
    return {"name": "x", "mode": "strict"}


def test_rejects_unknown_mode(sample: dict[str, str]) -> None:
    sample["mode"] = "nope"  # reader must open the fixture to see the base
    with pytest.raises(ValueError):
        apply(sample)
```

Good — arrange in the test; fixture only for shared plumbing:
```python
@pytest.fixture
def tmp_config(tmp_path: Path) -> Path:
    path = tmp_path / "cfg.toml"
    path.write_text("[app]\nname = 'demo'\n")
    return path


def test_rejects_unknown_mode(tmp_config: Path) -> None:
    raw = {"name": "x", "mode": "nope"}
    with pytest.raises(ValueError, match="mode"):
        apply(raw)
```

`conftest.py` is for cross-file fixtures. Keep test-local fixtures in the test module.

## 3. Parametrize

Use `@pytest.mark.parametrize` for the same assertion over many inputs. One test body, many
cases. Prefer that over copy-pasted test functions that differ only in data.

```python
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", 0),
        ("a", 1),
        ("a,b", 2),
    ],
)
def test_count_items(text: str, expected: int) -> None:
    assert count_items(text) == expected
```

Split into separate tests when the arrange steps or expected error types diverge. Parametrize
data, not control flow.

## 4. Anti-overmock

Mock only what is slow, flaky, or outside the unit under test: network, clock, subprocess,
third-party service. Do not mock the code you are trying to prove.

Bad — mocks the system under test until nothing real runs:
```python
def test_save_user(mocker: MockerFixture) -> None:
    mocker.patch("app.db.insert", return_value=1)
    mocker.patch("app.users.validate", return_value=True)
    mocker.patch("app.users.normalize", side_effect=lambda u: u)
    assert save_user({"id": 1}) == 1  # only the mock return was checked
```

Good — real logic, fake the boundary:
```python
def test_save_user_writes_row(fake_db: FakeDB) -> None:
    user = {"id": 1, "name": "Ada"}
    save_user(user, db=fake_db)
    assert fake_db.rows[-1]["name"] == "Ada"
```

Prefer fakes and in-memory doubles over deep `patch` chains. If a unit needs five mocks, the
design is probably hard to test — fix the seams, or write a smaller pure function and test that.

## 5. Full suite: serial / integration only

Reserve the full suite for:

- integration confidence
- before accept / before merge
- when scoped tests cannot cover a cross-cutting change

Run it **serially**. Never run the full parallel suite (`pytest -n auto`) across multiple agent
lanes at once — shared DB, ports, and caches race.

```bash
# one lane, full tree — before merge
uv run pytest
# or the project Makefile target: make test
```

Scoped path/`-k` work is the default while editing. Full suite is the gate at the end, not the
loop.

## 6. Hypothesis (optional)

Property-based tests with [Hypothesis](https://hypothesis.readthedocs.io/) help when the
input space is wide and hand-picked cases miss edges (parsers, codecs, round-trips). Use a
small number of properties next to example-based tests; do not replace every unit test.

```python
from hypothesis import given, strategies as st


@given(st.lists(st.integers()))
def test_sort_is_idempotent(xs: list[int]) -> None:
    once = sorted(xs)
    assert sorted(once) == once
```

Skip Hypothesis when examples already cover the contract, or when the project does not depend
on it. Never add the dependency only for one throwaway property.
