static const int& f() {
    int x = 5;
    return x;
}
int run() { return f() - 5; }
