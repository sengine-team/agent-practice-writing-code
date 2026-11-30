static int f(const void* p) { return *(int*)p; }
int run() {
    int x = 1;
    return f(&x) - 1;
}
