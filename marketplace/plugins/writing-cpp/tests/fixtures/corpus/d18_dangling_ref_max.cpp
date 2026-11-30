#include <algorithm>
int run() {
    int a = 1, b = 2;
    const int& m = std::max(a + 1, b + 1);
    return m - 3;
}
