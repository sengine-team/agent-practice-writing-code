#include <optional>
static std::optional<int> find(int k) {
    if (k > 0) return k;
    return std::nullopt;
}
int run() {
    auto r = find(-1);
    return *r;
}
