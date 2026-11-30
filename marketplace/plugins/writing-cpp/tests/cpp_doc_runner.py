"""Run one marked C++ doc example and report whether its marker matches reality.

Each document gets its own scratch directory holding one ``compile_commands.json``
for all of its blocks and the shipped ``.clang-tidy`` and ``.clang-format``.
`run_block` adds its block to that database and checks the layers its kind asserts:
format, compiler (strict ``clang++`` and ``g++``), tidy.

A program runs only when `may_execute` says so: a plain ``good`` block that
defines ``main`` (it must exit 0), or a ``bad-behavior`` block that names a
sanitizer (the sanitizer build must exit with a positive code). Every child gets
a zero core-file limit and an explicit environment, and a child that ends on a
signal is a `HarnessError`, never a pass.
"""

from __future__ import annotations

import json
import os
import re
import resource
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Final

if TYPE_CHECKING:
    from collections.abc import Sequence

    from cpp_doc_markers import DocExample

SKILL_DIR: Final = Path(__file__).resolve().parent.parent / "skills" / "writing-cpp"
STRICT_TIDY: Final = SKILL_DIR / "strict-tidy.yaml"
EXAMPLE_CLANG_FORMAT: Final = SKILL_DIR / "example.clang-format"

SANITIZER_SUFFIX: Final = ".san"
PLAIN_SUFFIX: Final = ".run"
COMMAND_TIMEOUT: Final = 180.0
# Group-readable output: scratch trees can be read by the host and by containers.
SHARED_TREE_UMASK: Final = 0o002

_COMMON_WARNINGS: Final = (
    "-Wall",
    "-Wextra",
    "-Wpedantic",
    "-Wconversion",
    "-Wsign-conversion",
    "-Wshadow",
    "-Wold-style-cast",
    "-Wnon-virtual-dtor",
    "-Woverloaded-virtual",
    "-Wnull-dereference",
    "-Wdouble-promotion",
    "-Wformat=2",
    "-Wcast-align",
    "-Werror",
)
_CLANG_ONLY: Final = ("-Wimplicit-fallthrough",)
_GNU_ONLY: Final = (
    "-Wuseless-cast",
    "-Wduplicated-cond",
    "-Wduplicated-branches",
    "-Wlogical-op",
    "-Wsuggest-override",
)
_SANITIZER_FLAGS: Final = {
    "asan": ("-fsanitize=address",),
    "ubsan": ("-fsanitize=undefined", "-fno-sanitize-recover=undefined"),
    "tsan": ("-fsanitize=thread",),
}
# Each sanitizer exits with a code (not a signal) once told its exit code.
_SANITIZER_ENV: Final = {
    "ASAN_OPTIONS": "exitcode=1:detect_leaks=1",
    "UBSAN_OPTIONS": "exitcode=1:print_stacktrace=0",
    "TSAN_OPTIONS": "exitcode=66",
}
# Layers that must pass for a bad-gate block to blame only the named layer.
_INDEPENDENT_OF: Final = {"tidy": ("compiler",), "format": ("compiler", "tidy")}
_MAIN_RE: Final = re.compile(r"\b(?:int|auto)\s+main\s*\(")
_ERROR_RE: Final = re.compile(r"^.*?: (?:fatal )?error: (?P<message>.*)$")
_MISSING_HEADER_RE: Final = re.compile(r"'(?P<header>[^']+)' file not found")
_TOLERATED_RE: Final = re.compile(
    r"unknown type name|use of undeclared identifier|no member named|"
    r"no matching function|undefined reference"
)


class HarnessError(RuntimeError):
    """The harness itself failed: a child ended on a signal, or timed out."""


@dataclass(frozen=True)
class BlockResult:
    """Whether a block's marker matches reality, and why not when it does not."""

    ok: bool
    reason: str = ""
    failed_layers: tuple[str, ...] = ()
    skip_reason: str = ""


def child_environment() -> dict[str, str]:
    """Return the environment every child runs with, as a plain dict.

    It starts from the current environment minus any sanitizer option strings and the
    pytest bookkeeping variables (``PYTEST_CURRENT_TEST`` carries the running test's
    name, which a child never needs), then sets only the exit codes. A sanitizer must end the process with a code, never a
    signal, so no option here asks it to abort.
    """
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.endswith("SAN_OPTIONS") and not key.startswith("PYTEST_")
    }
    environment.update(_SANITIZER_ENV)
    return environment


def limit_core() -> None:
    """Disable core dumps in the child process."""
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def run_command(command: Sequence[str], cwd: Path) -> subprocess.CompletedProcess[str]:
    """Run *command* in *cwd* with no core files, the explicit environment and a timeout."""
    try:
        return subprocess.run(
            list(command),
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
            timeout=COMMAND_TIMEOUT,
            env=child_environment(),
            umask=SHARED_TREE_UMASK,
            preexec_fn=limit_core,
        )
    except subprocess.TimeoutExpired as error:
        msg = f"{command[0]} timed out after {COMMAND_TIMEOUT:.0f}s"
        raise HarnessError(msg) from error


def _checked(
    done: subprocess.CompletedProcess[str],
) -> subprocess.CompletedProcess[str]:
    """Return *done*, or raise `HarnessError` when the child ended on a signal."""
    if done.returncode < 0:
        msg = f"{done.args!r} ended on signal {-done.returncode}"
        raise HarnessError(msg)
    return done


def _defines_main(example: DocExample) -> bool:
    return _MAIN_RE.search(f"{example.hidden}\n{example.body}") is not None


def may_execute(example: DocExample) -> bool:
    """Whether the harness may run this block's program: the only two safe cases."""
    if example.kind == "good":
        return _defines_main(example)
    return (
        example.kind == "bad-behavior"
        and example.sanitizer is not None
        and _defines_main(example)
    )


def _source_name(example: DocExample) -> str:
    return f"{example.slug}.cpp"


def write_compile_commands(example: DocExample, scratch: Path) -> Path:
    """Write the block's source and upsert its entry into the scratch database.

    The scratch directory also receives the shipped tidy and format configuration.
    """
    scratch.mkdir(parents=True, exist_ok=True)
    _ = shutil.copyfile(STRICT_TIDY, scratch / ".clang-tidy")
    _ = shutil.copyfile(EXAMPLE_CLANG_FORMAT, scratch / ".clang-format")
    source = _source_name(example)
    text = "\n".join(part for part in (example.hidden, example.body) if part) + "\n"
    _ = (scratch / source).write_text(text, encoding="utf-8")
    database = scratch / "compile_commands.json"
    entries: list[dict[str, object]] = []
    if database.is_file():
        loaded: object = json.loads(database.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            entries = [
                entry
                for entry in loaded  # pyright: ignore[reportUnknownVariableType]
                if isinstance(entry, dict) and entry.get("file") != source  # pyright: ignore[reportUnknownMemberType]
            ]
    entries.append(
        {
            "directory": str(scratch),
            "file": source,
            "arguments": ["clang++", f"-std=c++{example.std}", "-c", source],
        }
    )
    _ = database.write_text(json.dumps(entries, indent=2), encoding="utf-8")
    return scratch / source


def _flags(compiler: str, example: DocExample) -> list[str]:
    extra = _GNU_ONLY if compiler == "g++" else _CLANG_ONLY
    return [compiler, f"-std=c++{example.std}", "-O1", *_COMMON_WARNINGS, *extra]


def _format_ok(source: str, scratch: Path) -> bool:
    done = _checked(
        run_command(
            ["clang-format", "--dry-run", "-Werror", "--style=file", source], scratch
        )
    )
    return done.returncode == 0


def _compiler_ok(example: DocExample, source: str, scratch: Path, stem: str) -> bool:
    """Compile with strict clang++ and g++; link the clang build when it has a main."""
    ok = True
    for compiler in ("clang++", "g++"):
        command = [
            *_flags(compiler, example),
            "-c",
            source,
            "-o",
            f"{stem}.{compiler[:1]}.o",
        ]
        ok = _checked(run_command(command, scratch)).returncode == 0 and ok
    return ok


def _tidy_ok(source: str, scratch: Path) -> bool:
    command = [
        "clang-tidy",
        "-p",
        str(scratch),
        "--warnings-as-errors=*",
        "--quiet",
        source,
    ]
    return _checked(run_command(command, scratch)).returncode == 0


def _layers(example: DocExample, scratch: Path) -> dict[str, bool]:
    source = _source_name(example)
    return {
        "format": _format_ok(source, scratch),
        "compiler": _compiler_ok(example, source, scratch, example.slug),
        "tidy": _tidy_ok(source, scratch),
    }


def _failed(layers: dict[str, bool]) -> tuple[str, ...]:
    return tuple(name for name, passed in layers.items() if not passed)


def _build_program(
    example: DocExample, scratch: Path, flags: Sequence[str], suffix: str
) -> subprocess.CompletedProcess[str]:
    """Compile and link the block into one program. Nothing runs here."""
    program = f"{example.slug}{suffix}"
    return _checked(
        run_command([*flags, _source_name(example), "-o", program], scratch)
    )


def _run_program(
    example: DocExample, scratch: Path, suffix: str
) -> subprocess.CompletedProcess[str]:
    """Run the built program. Callers check `may_execute` first."""
    return _checked(run_command([str(scratch / f"{example.slug}{suffix}")], scratch))


def _run_good(example: DocExample, scratch: Path) -> BlockResult:
    layers = _layers(example, scratch)
    failed = _failed(layers)
    if failed:
        return BlockResult(False, f"good block failed {', '.join(failed)}", failed)
    if may_execute(example):
        built = _build_program(
            example, scratch, _flags("clang++", example), PLAIN_SUFFIX
        )
        if built.returncode != 0:
            return BlockResult(
                False, f"good program build failed: {built.stderr.strip()}"
            )
        done = _run_program(example, scratch, PLAIN_SUFFIX)
        if done.returncode != 0:
            return BlockResult(
                False, f"good program exited {done.returncode}: {done.stderr.strip()}"
            )
    return BlockResult(True)


def _run_bad_gate(example: DocExample, scratch: Path) -> BlockResult:
    named = example.gate or ""
    layers = _layers(example, scratch)
    failed = _failed(layers)
    if layers.get(named, False):
        return BlockResult(
            False,
            f"bad-gate block: named layer {named} passed (failed: {failed or 'none'})",
            failed,
        )
    # A compile error also fails tidy, and tidy never checks layout, so a block must clear
    # the layers its named layer depends on or it passes for the wrong reason.
    required = _INDEPENDENT_OF.get(named, ())
    broken = tuple(layer for layer in required if not layers[layer])
    if broken:
        return BlockResult(
            False,
            f"bad-gate gate={named} block also fails {', '.join(broken)}, "
            f"so {named} is not the reason it fails",
            failed,
        )
    return BlockResult(True, failed_layers=failed)


def _run_bad_behavior(example: DocExample, scratch: Path) -> BlockResult:
    failed = _failed(_layers(example, scratch))
    if failed:
        return BlockResult(
            False, f"bad-behavior block failed {', '.join(failed)}", failed
        )
    if example.sanitizer is None:
        return BlockResult(True)
    if not _defines_main(example):
        return BlockResult(
            False, "sanitizer block defines no main, so there is nothing to run"
        )
    flags = [*_flags("clang++", example), "-g", *_SANITIZER_FLAGS[example.sanitizer]]
    built = _build_program(example, scratch, flags, SANITIZER_SUFFIX)
    if built.returncode != 0:
        return BlockResult(False, f"sanitizer build failed: {built.stderr.strip()}")
    done = _run_program(example, scratch, SANITIZER_SUFFIX)
    if done.returncode <= 0:
        return BlockResult(
            False, f"{example.sanitizer} sanitizer run exited {done.returncode}"
        )
    return BlockResult(True)


def _is_third_party(header: str, text: str) -> bool:
    """Whether *header* is an angle-bracket include that is not a standard-library header.

    A name with a directory or a C++ header extension is third-party. A quoted include
    is the project's own header and is never skipped.
    """
    angled = re.search(rf"#\s*include\s*<{re.escape(header)}>", text) is not None
    return angled and ("/" in header or header.endswith((".hpp", ".hxx", ".hh")))


def _syntax_only(
    example: DocExample, scratch: Path, source: str
) -> subprocess.CompletedProcess[str]:
    command = [
        "clang++",
        f"-std=c++{example.std}",
        "-fsyntax-only",
        "-fno-color-diagnostics",
        source,
    ]
    return _checked(run_command(command, scratch))


def _error_messages(stderr: str) -> list[str]:
    return [
        match.group("message")
        for line in stderr.splitlines()
        if (match := _ERROR_RE.match(line)) is not None
    ]


def _run_illustrative(example: DocExample, scratch: Path) -> BlockResult:
    """Check an illustrative block parses; a missing third-party header skips it.

    clang stops at a missing header (a fatal error), so everything after that
    ``#include`` goes unchecked, including a real syntax error. Stripping the line and
    rechecking does not help, because the library's macros (``TEST``) then cause
    syntax errors of their own. So a missing third-party header skips the whole block,
    with the header named in ``skip_reason``. A missing standard-library header, or a
    quoted one, still fails.
    """
    done = _syntax_only(example, scratch, _source_name(example))
    if done.returncode == 0:
        return BlockResult(True)
    text = (scratch / _source_name(example)).read_text(encoding="utf-8")
    errors = _error_messages(done.stderr)
    if not errors:
        return BlockResult(
            False, f"illustrative block failed without an error line: {done.stderr}"
        )
    for message in errors:
        found = _MISSING_HEADER_RE.search(message)
        if found is not None and _is_third_party(found.group("header"), text):
            header = found.group("header")
            return BlockResult(True, skip_reason=f"header not installed: {header}")
    for message in errors:
        if message.startswith("expected ") or _TOLERATED_RE.search(message) is None:
            return BlockResult(
                False, f"illustrative block has a syntax-level error: {message}"
            )
    return BlockResult(True)


def run_block(example: DocExample, scratch: Path) -> BlockResult:
    """Check *example* against what its kind asserts, inside *scratch*."""
    _ = write_compile_commands(example, scratch)
    if example.kind == "good":
        return _run_good(example, scratch)
    if example.kind == "bad-gate":
        return _run_bad_gate(example, scratch)
    if example.kind == "bad-behavior":
        return _run_bad_behavior(example, scratch)
    return _run_illustrative(example, scratch)
