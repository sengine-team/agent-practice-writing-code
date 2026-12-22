#include <thread>
static int counter = 0;
int run() {
    std::thread a([] { for (int i = 0; i < 100000; ++i) ++counter; });
    std::thread b([] { for (int i = 0; i < 100000; ++i) ++counter; });
    a.join();
    b.join();
    return counter > 0 ? 0 : 1;
}
