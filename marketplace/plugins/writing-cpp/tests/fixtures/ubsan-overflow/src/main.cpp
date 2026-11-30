// One signed-integer overflow. Under UBSan with -fno-sanitize-recover=undefined the run prints
// a runtime error and exits with a nonzero code.
#include <climits>
#include <cstdio>

int add_one(int value) {
    return value + 1;
}

int main(int argc, char**) {
    const int start = INT_MAX - 1 + argc;
    std::printf("%d\n", add_one(start));
    return 0;
}
