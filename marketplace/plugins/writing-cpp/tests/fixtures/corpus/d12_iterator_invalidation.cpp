#include <vector>
int run() {
    std::vector<int> v{1, 2, 3};
    int s = 0;
    for (int x : v) {
        s += x;
        if (x == 1) v.push_back(4);
    }
    return s - 6;
}
