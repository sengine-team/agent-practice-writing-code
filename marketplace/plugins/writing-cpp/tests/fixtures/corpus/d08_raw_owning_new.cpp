struct Widget { int v = 1; };
static Widget* make() { return new Widget; }
int run() {
    Widget* w = make();
    return w->v - 1;
}
