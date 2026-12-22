struct B {
    B() { init(); }
    virtual ~B() = default;
    virtual void init() { v = 1; }
    int v = 0;
};
struct D : B {
    void init() override { v = 2; }
};
int run() { D d; return d.v - 2; }
