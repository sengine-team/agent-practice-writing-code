"""Tests for the 9-rule clang-query AST pack, Clang 23 / tidy upgrades, and gate/hook wiring."""

from __future__ import annotations

import json
import os
import re
import subprocess
from typing import TYPE_CHECKING, Final

from conftest import (
    PLUGIN_DIR,
    SHARED_TREE_UMASK,
    SKILL_DIR,
    STRICT_TIDY,
    copy_fixture,
    requires_cpp_toolchain,
    requires_tools,
    run_gate,
)
from hook_support import git_init, make_repo, opt_in

if TYPE_CHECKING:
    from pathlib import Path

_AST_RUNNER: Final = SKILL_DIR / "cpp_ast.py"
_POST_EDIT: Final = PLUGIN_DIR / "hooks" / "common" / "post_edit.sh"
_COARSE: Final = PLUGIN_DIR / "hooks" / "common" / "coarse_check.sh"
_LEDGER: Final = PLUGIN_DIR / "hooks" / "common" / "cpp_touch_ledger.py"

_ALL_NINE_RULES: Final = frozenset(
    {
        "const-smart-ptr-ref",
        "throw-e-slicing",
        "cv-wait-without-pred",
        "extern-c-without-noexcept",
        "smart-ptr-from-raw-get",
        "swallowing-catch-all",
        "container-push-back-slicing",
        "map-operator-bracket-read",
        "vector-erase-begin-in-loop",
    }
)

_HEADERS: Final = (
    "#include <condition_variable>\n#include <exception>\n#include <map>\n"
    "#include <memory>\n#include <mutex>\n#include <stdexcept>\n#include <string>\n"
    "#include <unordered_map>\n#include <vector>\n"
    "struct Base { virtual ~Base() = default; int x = 0; };\n"
    "struct Derived : Base { int y = 1; };\n"
)

_BAD_AST_CPP: Final = (
    _HEADERS
    + "void r1(const std::shared_ptr<int>& p, const std::unique_ptr<int>& q) { (void)p; (void)q; }\n"
    + "void r2() { try { throw Derived{}; } catch (const Base& e) { throw e; } }\n"
    + "void r3(std::condition_variable& cv, std::unique_lock<std::mutex>& lk) { cv.wait(lk); }\n"
    + 'extern "C" int r4(int x) { return x + 1; }\n'
    + "void r5(std::unique_ptr<int>& p) { std::unique_ptr<int> bad(p.get()); (void)bad; }\n"
    + "int g_c = 0;\n"
    + "void r6() { try { throw 1; } catch (...) { ++g_c; } }\n"
    + "void r7() { std::vector<Base> v; v.push_back(Derived{}); }\n"
    + 'int r8(std::map<std::string, int>& m) { return m["k"]; }\n'
    + "void r9(std::vector<int>& v) { while (!v.empty()) { v.erase(v.begin()); } }\n"
)

_GOOD_AST_CPP: Final = (
    _HEADERS
    + "struct Wrap { int field = 0; };\n"
    + "void g1(const int& x, std::unique_ptr<int> p) { (void)x; (void)p; }\n"
    + 'void g2() { try { throw std::runtime_error("x"); } catch (const std::exception& e) { (void)e; throw; } }\n'
    + "void g3(std::condition_variable& cv, std::unique_lock<std::mutex>& lk, bool& ok) { cv.wait(lk, [&] { return ok; }); }\n"
    + 'extern "C" int g4_decl(int x);\nextern "C" int g4_def(int x) noexcept { return x + 1; }\n'
    + "void g5(std::unique_ptr<int>& p, std::shared_ptr<Wrap>& s) { std::unique_ptr<int> a(p.release()); std::shared_ptr<int> b(s, &s->field); (void)a; (void)b; }\n"
    + "int g6() noexcept { try { throw 1; } catch (...) { return -1; } }\n"
    + "void g7() { std::vector<Base> vb; vb.push_back(Base{}); std::vector<Base*> vp; Derived d; vp.push_back(&d); }\n"
    + 'void g8(std::map<std::string, int>& m) { m["a"] = 1; m["b"] += 2; ++m["c"]; auto& r = m["d"]; r = 3; (void)m.at("a"); }\n'
    + "void g9(std::vector<int>& v) { if (!v.empty()) { v.erase(v.begin()); } }\n"
)


def _run_ast(root: Path, filename: str, code: str) -> subprocess.CompletedProcess[str]:
    root.mkdir(parents=True, exist_ok=True)
    _ = (root / filename).write_text(code, encoding="utf-8")
    entry = {
        "directory": str(root),
        "file": str(root / filename),
        "arguments": ["clang++", "-std=c++23", "-c", filename],
    }
    _ = (root / "compile_commands.json").write_text(
        json.dumps([entry]), encoding="utf-8"
    )
    cmd = ["python3", str(_AST_RUNNER), "-p", str(root), "--root", str(root), filename]
    return subprocess.run(cmd, capture_output=True, text=True, check=False)


@requires_tools("clang-query")
def test_ast_rule_pack_catches_all_nine_and_has_zero_false_positives(
    tmp_path: Path,
) -> None:
    bad_run = _run_ast(tmp_path / "bad", "bad.cpp", _BAD_AST_CPP)
    good_run = _run_ast(tmp_path / "good", "good.cpp", _GOOD_AST_CPP)
    assert bad_run.returncode == 1, bad_run.stdout + bad_run.stderr
    assert (
        set(re.findall(r"\[writing-cpp-ast:([a-z0-9-]+)\]", bad_run.stdout))
        == _ALL_NINE_RULES
    )
    assert good_run.returncode == 0, good_run.stdout + good_run.stderr
    assert good_run.stdout == ""


@requires_tools("clang-tidy")
def test_strict_tidy_enforces_unsafe_functions_empty_catch_and_string_concat(
    tmp_path: Path,
) -> None:
    src = tmp_path / "bad.cpp"
    _ = src.write_text(
        "#include <cstdlib>\n#include <mutex>\n#include <string>\n#include <thread>\n"
        "void f(std::mutex& m, int n) {\n  m.lock(); m.unlock();\n"
        "  std::thread t([] {}); t.detach();\n"
        "  try { std::exit(1); } catch (...) { /* TODO */ }\n"
        '  std::string s; for (int i = 0; i < n; ++i) { s = s + "x"; }\n}\n',
        encoding="utf-8",
    )
    cmd = [
        "clang-tidy",
        f"--config-file={STRICT_TIDY}",
        "--quiet",
        str(src),
        "--",
        "-std=c++23",
    ]
    done = subprocess.run(cmd, capture_output=True, text=True, check=False)
    out = done.stdout + done.stderr
    assert done.returncode != 0
    for check in (
        "bugprone-unsafe-functions",
        "bugprone-empty-catch",
        "performance-inefficient-string-concatenation",
    ):
        assert check in out, out
    assert "openmp-exception-escape" in STRICT_TIDY.read_text(encoding="utf-8")
    for doc in SKILL_DIR.glob("cpp-*.md"):
        assert "hicpp-" not in doc.read_text(encoding="utf-8"), doc.name


@requires_tools("clang++")
def test_strict_warnings_enables_lifetime_safety_on_clang23() -> None:
    text = (SKILL_DIR / "strict-warnings.cmake").read_text(encoding="utf-8")
    assert "-Wlifetime-safety-all" in text
    assert "VERSION_GREATER_EQUAL" in text
    ver = subprocess.run(
        ["clang++", "--version"], capture_output=True, text=True, check=False
    )
    match = re.search(r"clang version (\d+)\.", ver.stdout)
    if match and int(match.group(1)) >= 23:
        cmd = [
            "clang++",
            "-x",
            "c++",
            "-std=c++23",
            "-Wlifetime-safety-all",
            "-fsyntax-only",
            "-",
        ]
        snippet = '#include <string>\n#include <string_view>\nstd::string_view f(){std::string s="a";return s;}\n'
        done = subprocess.run(
            cmd, input=snippet, capture_output=True, text=True, check=False
        )
        assert "lifetime-safety" in done.stderr


@requires_cpp_toolchain
@requires_tools("run-clang-tidy", "clang-query", "rg")
def test_resolve_gate_and_hooks_enforce_suppressions_and_ast(tmp_path: Path) -> None:
    repo = make_repo(tmp_path, "clean-cmake", configured=True)
    target = repo / "src" / "greeter.cpp"
    _ = target.write_text(
        "#include <memory>\n"
        + target.read_text(encoding="utf-8")
        + "\nvoid bad_ref(const std::shared_ptr<int>& p) { (void)p; } // NOLINT\n",
        encoding="utf-8",
    )

    run = run_gate("--run", str(repo), "src/greeter.cpp")
    assert run.returncode == 1, run.stdout + run.stderr
    assert "bare-nolint" in run.stdout
    assert "writing-cpp-ast:const-smart-ptr-ref" in run.stdout

    env = {**os.environ, "CLAUDE_PLUGIN_ROOT": str(PLUGIN_DIR)}
    post = subprocess.run(
        ["bash", str(_POST_EDIT)],
        input=json.dumps({"tool_input": {"file_path": str(target)}}),
        capture_output=True,
        text=True,
        env=env,
        cwd=repo,
        check=False,
        umask=SHARED_TREE_UMASK,
    )
    assert post.returncode == 0
    ctx = json.loads(post.stdout)["hookSpecificOutput"]["additionalContext"]
    assert "bare-nolint" in ctx
    assert "const-smart-ptr-ref" in ctx

    stop_repo = copy_fixture("clean-cmake", tmp_path / "stop")
    _ = (stop_repo / "Makefile").write_text(
        "lint:\n\t@true\ntest:\n\t@true\n", encoding="utf-8"
    )
    git_init(stop_repo)
    opt_in(stop_repo)
    _ = (stop_repo / "src" / "new_bad.cpp").write_text(
        "int f() { return 0; } // NOLINT\n", encoding="utf-8"
    )
    stop_env = {
        **env,
        "WRITING_CPP_HOOK_HOST": "claude",
        "WRITING_CPP_TOUCH_STATE_DIR": str(tmp_path / "touch"),
    }
    _ = subprocess.run(
        ["python3", str(_LEDGER), "record", str(stop_repo)],
        input='{"session_id":"s1"}',
        text=True,
        env=stop_env,
        check=True,
    )
    stop = subprocess.run(
        ["bash", str(_COARSE)],
        input='{"session_id":"s1"}',
        capture_output=True,
        text=True,
        env=stop_env,
        cwd=stop_repo,
        check=False,
    )
    assert stop.returncode == 0
    assert (
        "bare-nolint"
        in json.loads(stop.stdout)["hookSpecificOutput"]["additionalContext"]
    )
