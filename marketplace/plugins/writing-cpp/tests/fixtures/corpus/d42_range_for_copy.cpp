#include <string>
#include <vector>
int run() {
    std::vector<std::string> v(3, std::string(40, 'a'));
    int n = 0;
    for (auto s : v) n += static_cast<int>(s.size());
    return n - 120;
}
