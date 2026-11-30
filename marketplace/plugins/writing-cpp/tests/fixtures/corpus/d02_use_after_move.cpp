#include <string>
#include <utility>
#include <vector>
int run() {
    std::string s(40, 'a');
    std::vector<std::string> v;
    v.push_back(std::move(s));
    return static_cast<int>(s.size()) + static_cast<int>(v.size()) - 1;
}
