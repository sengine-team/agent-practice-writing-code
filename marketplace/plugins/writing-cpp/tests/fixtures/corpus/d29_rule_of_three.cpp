class Buf {
    int* p_;
public:
    explicit Buf(int n) : p_(new int[static_cast<unsigned>(n)]) {}
    ~Buf() { delete[] p_; }
    int* data() { return p_; }
};
int run() {
    Buf a(4);
    Buf b = a;
    return b.data() == a.data() ? 0 : 1;
}
