#include <stdexcept>
static void may_throw(int k) { if (k > 0) throw std::runtime_error("x"); }
static void worker(int k) noexcept { may_throw(k); }
int run() { worker(0); return 0; }
