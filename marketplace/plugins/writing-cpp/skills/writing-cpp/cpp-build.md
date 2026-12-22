# C++ build: target-based CMake, presets and the gate build

Plain `ctest` exits 0 when it finds no tests. The research measured it with CMake 4.4.3: `ctest` prints `No tests were found!!!` and exits 0, and `ctest -R nomatch` on a project with 7 tests does the same. `ctest --no-tests=error` exits 8 in both cases. `ctest --preset X` run before the configure step is also a green zero. So a build or test run is not proof until it ran at least one test. Always configure, build, then run `ctest --no-tests=error`, and look at the count.

This document covers how to write the CMake, how the shipped presets and warning files work, and how to handle dependencies, install and export. Dates are 2026-10-19. The tools measured were cmake 4.4.3, Ninja 1.13.2, g++ 16.2.1 and clang++, clang-tidy and clang-format 22.1.8. Meson, Bazel, xmake, Conan and vcpkg were not installed, so claims about them are **UNVERIFIED** here.

## Run order and exit codes

Configure, build, then test. Each step needs the one before it.

```bash
cmake --preset dev
cmake --build --preset dev
ctest --preset dev
```

The `dev` test preset in the shipped file already sets `noTestsAction` to `error`. Without presets, pass the flag yourself:

```bash
cmake -S . -B build/gate -G Ninja -DCMAKE_EXPORT_COMPILE_COMMANDS=ON
cmake --build build/gate
ctest --test-dir build/gate --output-on-failure --no-tests=error
```

The research measured these exit codes.

- A failing test gives 8.
- A test that is registered but not built (`Not Run`) gives 8.
- Zero tests gives 0, or 8 with `--no-tests=error`.
- `ctest --test-dir <missing>` gives 1.
- `cmake --build` on an unconfigured directory gives 1.

`ctest -N | tail -1` prints `Total Tests: N`, and N must be above zero. A single command that bootstraps itself is `cmake --workflow --preset <name>`, which needs presets schema 6 and CMake 3.25.

With a multi-config generator (Ninja Multi-Config, Visual Studio), also pass `--config Debug` to the build and `-C Debug` to `ctest`, or `ctest` finds nothing.

## Register every test

A test executable that is built but not registered never runs under `ctest`. Call `gtest_discover_tests` for every test executable, and compare `ctest -N` against the binary's `--gtest_list_tests` when in doubt.

The research built a GoogleTest binary containing a failing test and never called `gtest_discover_tests` on it. The build passed, `ctest -N | grep -c Forgot` printed `0`, and running the binary by hand printed `[  FAILED  ] Forgot.AlwaysFails`. This is the measured form, with GoogleTest v1.18.0 from `FetchContent`:

```cmake
include(CTest)                 # defines BUILD_TESTING and calls enable_testing()
if(BUILD_TESTING)
  include(FetchContent)
  FetchContent_Declare(googletest
    URL https://github.com/google/googletest/archive/refs/tags/v1.18.0.tar.gz
    DOWNLOAD_EXTRACT_TIMESTAMP TRUE)
  set(INSTALL_GTEST OFF CACHE BOOL "" FORCE)
  FetchContent_MakeAvailable(googletest)

  include(GoogleTest)
  add_executable(acc_gtest tests/gtest_acc.cpp)
  target_link_libraries(acc_gtest PRIVATE acc GTest::gtest_main GTest::gmock)
  gtest_discover_tests(acc_gtest PROPERTIES LABELS unit)
endif()
```

`enable_testing()` or `include(CTest)` must be in the top-level `CMakeLists.txt`. Discovery registers each case as its own test, such as `Sum.EmptyIsZero`, and runs each in its own process. That exposes order dependence between tests, which running the binary directly hides. Useful `ctest` forms, all run in the research: `-L unit -N` lists a label, `-R 'Sum\.Empty' -N` selects by name, `--stop-on-failure`, `--rerun-failed --output-on-failure`, and `--repeat until-fail:2 -R Float` to hunt flaky tests. Test frameworks, sanitizers and test design are in the testing document.

## Target-based CMake

Start every project the same way. Pick the lowest CMake version the project supports, and give the project a name, a version and a language.

```cmake
cmake_minimum_required(VERSION 3.25)
project(greeter VERSION 1.2.0 DESCRIPTION "Example library" LANGUAGES CXX)
```

Models trained on old code write `cmake_minimum_required(VERSION 2.8)`. CMake 4.4.3 rejects it: "Compatibility with CMake < 3.5 has been removed". The escape `-DCMAKE_POLICY_VERSION_MINIMUM=3.5` exists, but fix the file instead. `VERSION 3.10` configured with no warning. Without `project()`, CMake only warns "No project() command is present" and configures anyway. The range form `3.25...4.4` sets policies to the newest known, so new policies can change behavior.

Follow these rules.

- Use target commands only: `target_include_directories`, `target_compile_definitions`, `target_compile_options`, `target_link_libraries` and `target_compile_features`. Never use `include_directories`, `link_directories`, `add_definitions`, `link_libraries` or `set(CMAKE_CXX_FLAGS ...)` in project code. Neither CMake nor clang-tidy flags the global forms. Add this grep to the gate: `rg -n '\b(include_directories|add_definitions|link_libraries|link_directories)\s*\('`.
- Choose the keyword by who needs it: `PUBLIC` if a header uses it, `PRIVATE` if only the `.cpp` does, `INTERFACE` for a header-only library. Mixing keyword and plain forms on one target is a hard error ("All uses of target_link_libraries with a target must be either all-keyword or all-plain"). A wrong choice is not caught and leaks a dependency to consumers.
- Create an alias, `add_library(ns::name ALIAS name)`, and link through the namespaced name. A typo in `ns::name` is a configure error. A typo in a plain name becomes `-lname` at link time; the research measured `target_link_libraries(x PUBLIC nonexistent_lib)` configuring with exit 0.
- List sources explicitly. `file(GLOB)` works silently but does not notice new files until the next configure. `CONFIGURE_DEPENDS` fixes that at the cost of a glob check on every build, and CMake's documentation advises against it.
- Do not force a library type. Leave `STATIC` or `SHARED` to the consumer's `BUILD_SHARED_LIBS`, and set that in presets, not in `CMakeLists.txt`. The default is static.
- State the standard as a requirement consumers inherit: `target_compile_features(t PUBLIC cxx_std_20)` with `CXX_EXTENSIONS OFF`, which gives `-std=c++20` rather than `-std=gnu++20`. Setting `CMAKE_CXX_STANDARD` globally is fine in a top-level application and wrong in a library others add with `add_subdirectory`. See the versions document.
- Set `POSITION_INDEPENDENT_CODE ON` per target, and only when a static library goes into a shared one. Shared libraries get `-fPIC` automatically.
- Prefix options with the project name (`GREETER_BUILD_TESTS`), and default tests to `${PROJECT_IS_TOP_LEVEL}` so consumers that use `add_subdirectory` or `FetchContent` do not build your tests.
- Guard against in-source builds with `CMAKE_SOURCE_DIR STREQUAL CMAKE_BINARY_DIR`, and ignore `build/`. Write generated files to `CMAKE_CURRENT_BINARY_DIR`, never the source tree. A CMake-generated `Makefile` in the source tree begins with `# CMAKE generated file: DO NOT EDIT!`; do not mistake it for the project's own.
- Never write `-Werror` into a shipped `CMakeLists.txt`, and never set `CMAKE_CXX_CLANG_TIDY` globally. Both are explained below.

This is the research fixture's `CMakeLists.txt` for the library, which configured, built, tested, installed and was found from a separate consumer project. One line departs from the rule above. The fixture's `GREETER_WARNINGS_AS_ERRORS` option adds `-Werror` to the warnings target; the plugin's rule is to leave errors to the `gate` preset instead, so drop that option when you copy it.

```cmake
add_library(greeter src/greeter.cpp)
add_library(greeter::greeter ALIAS greeter)
target_sources(greeter PUBLIC FILE_SET HEADERS BASE_DIRS include FILES
  include/greeter/greeter.hpp)
target_compile_features(greeter PUBLIC cxx_std_20)
target_link_libraries(greeter PRIVATE "$<BUILD_INTERFACE:greeter_warnings>")
set_target_properties(greeter PROPERTIES
  CXX_EXTENSIONS OFF
  CXX_VISIBILITY_PRESET hidden
  VISIBILITY_INLINES_HIDDEN ON
  VERSION ${PROJECT_VERSION}
  SOVERSION ${PROJECT_VERSION_MAJOR}
  EXPORT_NAME greeter)
```

`FILE_SET HEADERS` (CMake 3.23 and later) installs the headers and sets the build and install include directories for you. The older form is `target_include_directories(t PUBLIC $<BUILD_INTERFACE:...> $<INSTALL_INTERFACE:${CMAKE_INSTALL_INCLUDEDIR}>)`. A model that writes an absolute source path as a PUBLIC include directory breaks the export step ("contains path ... in its INTERFACE_INCLUDE_DIRECTORIES").

## Strict warnings on an interface target

The shipped `skills/writing-cpp/strict-warnings.cmake` defines an `INTERFACE` library named `proj_warnings`. Copy it into the project, for example as `cmake/Warnings.cmake`, rename the target, include it, and link it `PRIVATE` to your own targets so consumers never inherit the flags.

```cmake
include(cmake/Warnings.cmake)
target_link_libraries(my_target PRIVATE proj_warnings)
```

It sets, on both GCC and Clang, `-Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion -Wshadow -Wold-style-cast -Wnon-virtual-dtor -Woverloaded-virtual -Wnull-dereference -Wdouble-promotion -Wformat=2 -Wcast-align`. GCC adds `-Wuseless-cast -Wduplicated-cond -Wduplicated-branches -Wlogical-op -Wsuggest-override`. Clang adds `-Wimplicit-fallthrough`. MSVC gets `/W4 /permissive-` and six `/w14...` warnings. The file only warns; it never turns warnings into errors. It is guarded by `include_guard(GLOBAL)` and `if(NOT TARGET proj_warnings)`, so including it twice is safe.

Build with optimization on at least once, because several warnings, `-Wnull-dereference` among them, need the optimizer. The `gate` preset uses `RelWithDebInfo` for this reason.

Link the target PRIVATE with a build-interface guard when the library is installed. The research hit this while building the fixture. With a plain `target_link_libraries(greeter PRIVATE greeter_warnings)`, configure failed at generate time on a static library: `install(EXPORT "greeterTargets" ...) includes target "greeter" which requires target "greeter_warnings" that is not in any export set`. A private link of a static library still appears in the export as `$<LINK_ONLY:...>`. Shared builds do not hit it, so the bug hides until someone sets `BUILD_SHARED_LIBS=OFF`. The fix is the `$<BUILD_INTERFACE:...>` form in the fixture listing above. Installing and exporting the warnings target also works, but it leaks the flags to consumers, so do not.

Each block below fails one of these warnings under the shipped flags. The last block is the corrected form.

```cpp
// bad-gate gate=compiler slug=lossy_conversion
namespace {

auto to_percent(double ratio) -> int {
    const int percent = ratio * 100.0;
    return percent;
}

} // namespace

auto main() -> int {
    return to_percent(0.5) == 50 ? 0 : 1;
}
```

```cpp
// bad-gate gate=compiler slug=shadowed_name
namespace {

auto total(int count) -> int {
    int result = 0;
    for (int count = 0; count < 3; ++count) {
        result += count;
    }
    return result;
}

} // namespace

auto main() -> int {
    return total(3) == 3 ? 0 : 1;
}
```

```cpp
// bad-gate gate=compiler slug=old_style_cast
namespace {

auto narrow(double value) -> int {
    return (int)value;
}

} // namespace

auto main() -> int {
    return narrow(1.5) == 1 ? 0 : 1;
}
```

```cpp
// good slug=warning_clean
namespace {

auto to_percent(double ratio) -> int {
    return static_cast<int>(ratio * 100.0);
}

auto total(int limit) -> int {
    int result = 0;
    for (int index = 0; index < limit; ++index) {
        result += index;
    }
    return result;
}

} // namespace

auto main() -> int {
    return (to_percent(0.5) == 50 && total(3) == 3) ? 0 : 1;
}
```

## The shipped presets

The shipped `skills/writing-cpp/strict-presets.json` is schema version 6, which needs CMake 3.25 and matches the minimum above. Copy it to `CMakePresets.json` or include it. Pick the lowest schema version that has the features used, and keep `cmakeMinimumRequired` consistent. The local CMake 4.4.3 accepts versions 1 to 12 and rejects 13. The version table: 6 is CMake 3.25, 7 is 3.27, 8 is 3.28, 9 is 3.30, 10 is 3.31, 11 is 4.3, 12 is 4.4. A preset file with a version the local CMake does not know is refused, so compare `version` with `cmake --version` before trusting it.

Five configure presets, each with a matching build and test preset:

| Preset | What it sets |
| --- | --- |
| `dev` | Ninja, binary directory `build/dev`, `Debug`, `CMAKE_EXPORT_COMPILE_COMMANDS=ON` |
| `gate` | inherits `dev`; `RelWithDebInfo`, `CMAKE_COMPILE_WARNING_AS_ERROR=ON`, `clang++` |
| `asan-ubsan` | inherits `dev`; `clang++`, `-O1 -fsanitize=address,undefined -fno-sanitize-recover=undefined -fno-omit-frame-pointer -g -D_GLIBCXX_ASSERTIONS` |
| `asan-ubsan-o0` | the same at `-O0` |
| `tsan` | inherits `dev`; `clang++`, `-O1 -fsanitize=thread -fno-omit-frame-pointer -g` |

Only `gate` turns warnings into errors. `CMAKE_COMPILE_WARNING_AS_ERROR` came in CMake 3.24. It sets the `COMPILE_WARNING_AS_ERROR` target property and has a command-line escape, so a downstream consumer can switch it off. The research built and tested with `cmake --preset gate && cmake --build --preset gate && ctest --preset gate` on cmake 4.4.3 and clang++ 22.1.8 at `-std=c++23`, and it succeeded on a warning-clean project.

Why not `-Werror` in the shipped `CMakeLists.txt`: a new compiler release adds warnings, and a shipped `-Werror` turns each one into a build break for every downstream user and package maintainer. The research found no single authoritative citation for this and it rests on common practice, so it is **UNVERIFIED** as a citation. The measured part is that g++ and clang++ flagged different defects in the same source, so the gate runs one pinned compiler and CI adds the second. clang-tidy's `WarningsAsErrors` lives in `.clang-tidy` because consumers never run tidy.

The test presets use `output.outputOnFailure`, `execution.noTestsAction` set to `error`, `scheduleRandom` and 8 jobs. The sanitizer test presets set `ASAN_OPTIONS` (`detect_leaks=1:strict_string_checks=1:detect_stack_use_after_return=1`), `UBSAN_OPTIONS` (`print_stacktrace=1:halt_on_error=1`) and `TSAN_OPTIONS` (`halt_on_error=1:second_deadlock_stack=1`).

The `-O0` preset exists because a sanitizer sees only what the optimizer left behind. At `-O1` the research missed a double free and a returned pointer to a local, and ASan caught both at `-O0`. It also missed an uninitialized branch at `-O1` and caught it at `-O0`, but only with MemorySanitizer, which the presets do not include. Rebuild with `asan-ubsan-o0` when a bug is suspected and the `-O1` run is clean.

Preset names are arbitrary, and `hidden: true` presets cannot be used ("Cannot use hidden configure preset"). Do not guess names such as `default`. Read `CMakePresets.json` and any file it includes. `CMakeUserPresets.json` is for local use and must not be committed. A preset that references `$env{VCPKG_ROOT}` fails to configure when the variable is unset.

## clang-tidy in the build

Export the compile database with `CMAKE_EXPORT_COMPILE_COMMANDS=ON`, which the `dev` preset sets, and always pass `-p`. The database comes only from the Makefile and Ninja generators. Without `-p` and without a database, clang-tidy prints "Running without flags." and still exits 0 for a self-contained file, so it can pass silently without include paths.

```bash
run-clang-tidy -p build/gate -quiet -j8 -warnings-as-errors='*' 'src/.*\.cpp$|tests/.*\.cpp$'
```

Do not set `CMAKE_CXX_CLANG_TIDY` globally. The research measured it working, and the build failed with tidy diagnostics, but it runs tidy inside every compile. Every edit-and-build cycle pays the full tidy cost, and GoogleTest and `FetchContent` targets get tidied unless the property is scoped with `set_target_properties(t PROPERTIES CXX_CLANG_TIDY ...)`. The gate calls `run-clang-tidy` directly. Measured cost on an 8-file project: the full baseline took 14.8 s serial and 3.1 s wall with `run-clang-tidy -j8`, against a 1.3 s clean build.

Use a compile database from clang++ for tidy. A database written by g++ can contain g++-only flags. The research saw two outcomes. In one run `-fconcepts-diagnostics-depth=2` made clang-tidy fail with `error: unknown argument ... [clang-diagnostic-error]`, and `--extra-arg=-Wno-unknown-argument` did not help. In another, a database with `-Wuseless-cast` and `-Wlogical-op` worked. The `gate` preset sets `clang++`, which avoids the question.

The shipped `skills/writing-cpp/strict-tidy.yaml` is the tidy configuration for a project that has none. It enables ten wildcard check groups and four named google checks, and subtracts 38 checks, each with a reason in its header comment. It sets `WarningsAsErrors: '*'`, `HeaderFilterRegex: '.*'` with an exclusion for build and vendor directories (`build*`, `_deps`, `third_party`, `vendor`, `external`), and `SystemHeaders: false`. A project's own `.clang-tidy` wins. Without `WarningsAsErrors`, findings print and the exit code stays 0, so do not remove it. Do not subtract a check to pass the gate; fix the code, or suppress one line with `NOLINT(check): reason`.

Never run `make format` or `ninja format` to check formatting, because that target usually rewrites files. Use `clang-format --dry-run -Werror <files>`, which exits 1 on a violation. The shipped `example.clang-format` is a sample style to copy; the gate never applies it to a project that has no `.clang-format` of its own.

## Dependencies

Prefer a dependency that is already installed. In order: `find_package(Dep CONFIG REQUIRED)` from the system, a package manager or the user's toolchain; then `FetchContent` or CPM only if the project already uses it or the owner asks.

`FetchContent` needs the network at configure time, which is a hidden requirement. The research measured two offline outcomes. With `FETCHCONTENT_FULLY_DISCONNECTED=ON` and nothing populated, CMake warns that the source directory "should already be populated, but it doesn't exist", then fails on use. Without the flag, configure fails at the git clone. So pin everything:

- Pin `GIT_TAG` to a full commit hash, because a tag or a branch can move. Use `URL` with `URL_HASH SHA256=<hash>` for archives. The research built with release tags (`GIT_TAG v2.7.2 GIT_SHALLOW TRUE`), which is acceptable when the project already pins tags, but a floating branch makes the gate non-reproducible.
- Add `SYSTEM` so third-party headers do not trip a warnings-as-errors build. This was verified with g++ 16.2.1 at `-std=c++23 -Wall -Wextra -Wpedantic -Werror`.
- Add `FIND_PACKAGE_ARGS` (CMake 3.24) so an installed copy wins. `FETCHCONTENT_TRY_FIND_PACKAGE_MODE` controls the same behavior. The research did not run this form, so it is **UNVERIFIED**.

```cmake
include(FetchContent)
FetchContent_Declare(CLI11
  GIT_REPOSITORY https://github.com/CLIUtils/CLI11.git
  GIT_TAG v2.7.2
  GIT_SHALLOW TRUE
  SYSTEM)
FetchContent_MakeAvailable(CLI11)
target_link_libraries(demo PRIVATE CLI11::CLI11)
```

CPM.cmake (v0.43.2) is a `FetchContent` wrapper with a source cache and version checks, and the same network rule. It is itself a downloaded script, so pin it by hash as its README says.

vcpkg (2026.07.29) uses manifest mode: a `vcpkg.json` with `"builtin-baseline": "<commit sha>"`, passed with `-DCMAKE_TOOLCHAIN_FILE=$VCPKG_ROOT/scripts/buildsystems/vcpkg.cmake`. Conan 2.33.0 uses `conanfile.txt` or `conanfile.py`, `conan install . --build=missing` and a lockfile from `conan lock create .`, and writes `conan_toolchain.cmake`. Neither was installed, so both descriptions are **UNVERIFIED** locally. Commit `vcpkg.json` with its baseline or `conan.lock`. With `FetchContent`, commit nothing extra but pin the hashes in the CMake file.

When a dependency is missing and there is no network, stop and report. Say which package, which `find_package` call failed, and the install command for the project's package manager. Do not vendor the source silently, do not add a `FetchContent` call that will fail offline, and do not write a stub. On the research machine, `find_package(fmt REQUIRED)` with no package is a configure error. The exact message text was not captured, so quote CMake's real output when you report it.

## Install, export and find_package

Install with `GNUInstallDirs` variables, never literal `lib` or `include`, give the targets an export set, and write the package config files. The fixture did all of this, and a separate consumer project built against the install and printed its greeting.

```cmake
install(TARGETS greeter EXPORT greeterTargets FILE_SET HEADERS)
install(EXPORT greeterTargets NAMESPACE greeter::
  DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/greeter)
configure_package_config_file(cmake/greeterConfig.cmake.in greeterConfig.cmake
  INSTALL_DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/greeter)
write_basic_package_version_file(greeterConfigVersion.cmake COMPATIBILITY SameMajorVersion)
install(FILES ${CMAKE_CURRENT_BINARY_DIR}/greeterConfig.cmake
  ${CMAKE_CURRENT_BINARY_DIR}/greeterConfigVersion.cmake
  DESTINATION ${CMAKE_INSTALL_LIBDIR}/cmake/greeter)
```

The config template is three lines:

```cmake
@PACKAGE_INIT@
include("${CMAKE_CURRENT_LIST_DIR}/greeterTargets.cmake")
check_required_components(greeter)
```

Add `find_dependency(Dep)` to that template for every `PUBLIC` or `INTERFACE` dependency. The fixture had none, so it is untested there, and a missing one shows up only downstream. `SameMajorVersion` accepts 0.3 against 0.9, so for a `0.y.z` project use `SameMinorVersion`. CMake 4.4 adds `SemanticVersion`, `SamePatchVersion` and `SameFullVersion`. The consumer is three lines:

```cmake
find_package(greeter 1.0 REQUIRED CONFIG)
add_executable(consumer main.cpp)
target_link_libraries(consumer PRIVATE greeter::greeter)
```

In the measured run, the consumer got the C++20 requirement and include directories through `greeter::greeter`. `find_package(greeter 2.0)` against the 1.2.0 install failed with "Could not find a configuration file for package "greeter" that is compatible with requested version "2.0"". The install commands were:

```bash
cmake --install build/dev --prefix ../inst-static
cmake -S ../consumer -B ../consumer/build -G Ninja -DCMAKE_PREFIX_PATH=$PWD/../inst-static
```

A generated export header needs installing too (`install(FILES ... export.h DESTINATION ${CMAKE_INSTALL_INCLUDEDIR}/greeter)`), and a static build defines `GREETER_STATIC_DEFINE` PUBLIC. Symbol visibility and SOVERSION are in the API document.

The fixture also checks that the public header compiles alone, an OBJECT library with one generated source that only includes the header:

```cmake
file(WRITE ${CMAKE_CURRENT_BINARY_DIR}/header_alone.cpp "#include <greeter/greeter.hpp>\n")
add_library(greeter_header_alone OBJECT ${CMAKE_CURRENT_BINARY_DIR}/header_alone.cpp)
target_link_libraries(greeter_header_alone PRIVATE greeter::greeter greeter_warnings)
```

## Checks CMake offers

- `cmake -Wuninitialized` caught `${TYPO_VAR}` with `CMake Warning (uninitialized) ... uninitialized variable 'TYPO_VAR'`. The old `--warn-uninitialized` still works and prints a deprecation notice.
- `--warn-unused-vars` printed nothing for an unused `set(UNUSED 1)` in 4.4.3, so do not rely on it.
- `-Wdev`, `-Wdeprecated` and `-Werror=dev` exist, and 4.4 adds `cmake_diagnostic()`. The research did not run `-Werror=dev`, so its output is **UNVERIFIED**. Test it before adding it to a gate.
- There is no `cmake --lint`. `gersemi` (0.29.2) is an active formatter that was not installed here. `cmake-format` from `cmakelang` 0.6.13 dates from 2020 and is unmaintained. A CMake gate is a clean configure with `-Wdev -Wuninitialized`, the grep rule above, and optionally `gersemi --check`.

## When the project's rules differ

A project's own `CMakePresets.json`, `Makefile`, `justfile`, Meson or Bazel files, `.clang-tidy`, `.clang-format`, dependency manager and declared standard replace the shipped ones. Use the project's gate and presets by name, read from its files, and never invent a preset or a build directory. Existing global CMake commands, globbed sources, hard-coded library types or unpinned dependencies are reported, not rewritten, unless the task is that change. Never edit a project configuration to make a check pass. If the project has no gate, the shipped presets and the strict configuration apply, and the owner is told that defaults were used. Always pass `--no-tests=error`, whichever gate runs.
