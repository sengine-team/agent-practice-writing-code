#include <mutex>
static std::mutex mu;
static int g = 0;
static int f(int k) {
    mu.lock();
    if (k < 0) return -1;
    ++g;
    mu.unlock();
    return g;
}
int run() { return f(-1) + 1; }
