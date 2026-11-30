#include <string>
#include <string_view>
static std::string make() { return std::string(64, 'x'); }
static std::string_view view() { return make(); }
int run() {
    std::string_view v = view();
    return static_cast<int>(v[0]) - 'x';
}
