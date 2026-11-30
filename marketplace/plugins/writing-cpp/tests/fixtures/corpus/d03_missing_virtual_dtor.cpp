struct Base {
    virtual void f() {}
};
struct Derived : Base {
    int* data = new int[10];
    ~Derived() { delete[] data; }
};
int run() {
    Base* b = new Derived;
    b->f();
    delete b;
    return 0;
}
