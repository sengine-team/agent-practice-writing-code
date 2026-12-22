struct S {
    int a;
    int b;
    S() : b(1), a(b) {}
};
int run() { S s; return s.a - 1; }
