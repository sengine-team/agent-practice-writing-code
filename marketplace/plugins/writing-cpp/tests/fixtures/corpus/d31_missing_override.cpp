struct B {
    virtual ~B() = default;
    virtual int f() const { return 1; }
};
struct D : B {
    int f() const { return 2; }
};
int run() { D d; const B& b = d; return b.f() - 2; }
