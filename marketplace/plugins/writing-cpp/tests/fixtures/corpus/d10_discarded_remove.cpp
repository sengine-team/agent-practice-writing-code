#include <algorithm>
#include <vector>
int run() {
    std::vector<int> v{1, 2, 3, 2};
    std::remove(v.begin(), v.end(), 2);
    return static_cast<int>(v.size()) - 4;
}
