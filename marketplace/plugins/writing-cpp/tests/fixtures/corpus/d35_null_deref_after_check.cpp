#include <cstdlib>
static int f(int* p) {
    if (p == nullptr) { /* log and carry on */ }
    return *p;
}
int run() {
    int x = 1;
    int* p = std::getenv("NULLP") ? nullptr : &x;
    return f(p) - 1;
}
