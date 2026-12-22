#include <functional>
static std::function<int()> make() {
    int base = 41;
    return [&] { return base + 1; };
}
int run() {
    auto f = make();
    return f() - 42;
}
