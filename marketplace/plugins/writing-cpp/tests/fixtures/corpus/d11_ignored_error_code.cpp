#include <cstdio>
static int save(const char* path) {
    std::FILE* f = std::fopen(path, "w");
    if (!f) return -1;
    std::fclose(f);
    return 0;
}
int run() {
    save("/nonexistent-dir/x");
    return 0;
}
