#include <memory>
static void release(int* p) { delete p; }
int run() {
    int* p = new int(1);
    release(p);
    return *p - 1;
}
