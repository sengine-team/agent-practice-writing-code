#include <string>
#include <utility>
static std::string f() {
    std::string s(40, 'a');
    return std::move(s);
}
int run() { return static_cast<int>(f().size()) - 40; }
