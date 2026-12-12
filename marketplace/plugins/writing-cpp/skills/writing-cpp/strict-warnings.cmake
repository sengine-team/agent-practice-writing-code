# Shipped default from the writing-cpp plugin: strict compiler warnings on an INTERFACE target.
# Copy it into the project (for example cmake/Warnings.cmake), include() it, and link the target
# PRIVATE to your own targets so consumers never inherit the flags:
#
#   include(cmake/Warnings.cmake)
#   target_link_libraries(my_target PRIVATE proj_warnings)
#
# This file only warns. It never turns warnings into errors: the gate preset does that with
# CMAKE_COMPILE_WARNING_AS_ERROR, so a newer compiler cannot break a downstream build. Run the
# warning build with optimization on at least once; several warnings need the optimizer.

include_guard(GLOBAL)

if(NOT TARGET proj_warnings)
  set(_proj_common
      -Wall -Wextra -Wpedantic -Wconversion -Wsign-conversion -Wshadow -Wold-style-cast
      -Wnon-virtual-dtor -Woverloaded-virtual -Wnull-dereference -Wdouble-promotion
      -Wformat=2 -Wcast-align)
  # GCC only: clang has no equivalent of these.
  set(_proj_gnu_only
      -Wuseless-cast -Wduplicated-cond -Wduplicated-branches -Wlogical-op -Wsuggest-override)
  set(_proj_msvc /W4 /permissive- /w14640 /w14242 /w14254 /w14263 /w14265 /w14287)

  add_library(proj_warnings INTERFACE)
  target_compile_options(
    proj_warnings
    INTERFACE "$<$<CXX_COMPILER_ID:GNU>:${_proj_common};${_proj_gnu_only}>"
              "$<$<CXX_COMPILER_ID:Clang,AppleClang>:${_proj_common};-Wimplicit-fallthrough>"
              "$<$<AND:$<CXX_COMPILER_ID:Clang>,$<VERSION_GREATER_EQUAL:$<CXX_COMPILER_VERSION>,23>>:-Wlifetime-safety-all>"
              "$<$<CXX_COMPILER_ID:MSVC>:${_proj_msvc}>")

  unset(_proj_common)
  unset(_proj_gnu_only)
  unset(_proj_msvc)
endif()
