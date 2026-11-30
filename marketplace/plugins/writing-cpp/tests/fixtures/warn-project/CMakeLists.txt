cmake_minimum_required(VERSION 3.25)
project(warn_project LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

# STRICT_WARNINGS_CMAKE is passed at configure time and names the shipped strict-warnings.cmake.
include("${STRICT_WARNINGS_CMAKE}")

add_executable(app src/main.cpp)
target_link_libraries(app PRIVATE proj_warnings)

enable_testing()
add_test(NAME app COMMAND app)
