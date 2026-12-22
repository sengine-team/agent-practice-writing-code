CXX ?= g++
CXXFLAGS ?= -std=c++20 -Wall -Wextra -Wpedantic -Isrc
SRCS := src/greeter.cpp
FILES := $(wildcard src/*.cpp src/*.hpp tests/*.cpp)

.PHONY: all test lint fmt build clean
all: build/demo

build/%.o: %.cpp
	@mkdir -p $(dir $@)
	$(CXX) $(CXXFLAGS) -c $< -o $@

build/demo: build/src/greeter.o build/src/main.o
	$(CXX) $^ -o $@

build/test_greeter: build/src/greeter.o build/tests/test_greeter.o
	$(CXX) $^ -o $@

test: build/test_greeter
	./build/test_greeter

lint:
	clang-format --dry-run -Werror $(FILES)
	clang-tidy -p build --quiet src/greeter.cpp -- $(CXXFLAGS)

fmt:
	clang-format -i $(FILES)

clean:
	rm -rf build
