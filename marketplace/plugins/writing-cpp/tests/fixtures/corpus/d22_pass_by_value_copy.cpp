#include <string>
#include <vector>
static std::size_t total(std::vector<std::string> v) {
    std::size_t n = 0;
    for (const auto& s : v) n += s.size();
    return n;
}
int run() {
    std::vector<std::string> v(3, std::string(40, 'a'));
    return static_cast<int>(total(v)) - 120;
}
