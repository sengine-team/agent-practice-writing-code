cmake_minimum_required(VERSION 3.25)
project(suppressions LANGUAGES CXX)

add_library(demo bare_nolint.cpp)
target_compile_options(demo PRIVATE -Wno-unused-parameter)
