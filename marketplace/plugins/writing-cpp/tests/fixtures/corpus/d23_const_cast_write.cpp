static void bump(const int& x) { const_cast<int&>(x)++; }
int run() {
    const int v = 1;
    bump(v);
    return 0;
}
