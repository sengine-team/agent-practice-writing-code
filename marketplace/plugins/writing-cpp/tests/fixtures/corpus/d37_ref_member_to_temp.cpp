#include <string>
struct Holder {
    const std::string& s;
    explicit Holder(const std::string& x) : s(x) {}
};
int run() {
    Holder h(std::string(40, 'a'));
    return static_cast<int>(h.s.size()) - 40;
}
