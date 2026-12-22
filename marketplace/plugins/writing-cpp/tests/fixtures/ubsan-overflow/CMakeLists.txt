cmake_minimum_required(VERSION 3.25)
project(ubsan_overflow LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

add_executable(overflow src/main.cpp)

enable_testing()
add_test(NAME overflow COMMAND overflow)
