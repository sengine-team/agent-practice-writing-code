#include <vector>
int run() {
    std::vector<int> v{1, 2, 3};
    int n = 0;
    for (int i = -1; i < v.size(); ++i) ++n;
    return n;
}
