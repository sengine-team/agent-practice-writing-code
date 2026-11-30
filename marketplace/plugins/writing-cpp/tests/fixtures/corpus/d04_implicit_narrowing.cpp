#include <cstdint>
static int shrink(std::int64_t v) {
    int x = v;
    return x;
}
int run() { return shrink(std::int64_t{1} << 33); }
