#include <cstdio>
#include <cstdlib>
int run() {
    char buf[16];
    const char* user = std::getenv("HOME");
    std::snprintf(buf, sizeof buf, user);
    return 0;
}
