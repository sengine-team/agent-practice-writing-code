cmake_minimum_required(VERSION 3.25)
project(demo LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)
set(CMAKE_EXPORT_COMPILE_COMMANDS ON)

add_library(greeter src/greeter.cpp)
target_include_directories(greeter PUBLIC src)
target_compile_options(greeter PRIVATE -Wall -Wextra -Wpedantic)

add_executable(demo src/main.cpp)
target_link_libraries(demo PRIVATE greeter)

enable_testing()
add_executable(test_greeter tests/test_greeter.cpp)
target_link_libraries(test_greeter PRIVATE greeter)
add_test(NAME greeter COMMAND test_greeter)
