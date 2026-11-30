#include <string>
#include <utility>
int run() {
    const std::string s(40, 'a');
    std::string t = std::move(s);
    return static_cast<int>(t.size()) - 40;
}
