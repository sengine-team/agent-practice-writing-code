#include <cstring>
#include <string>
int run() {
    std::string a(40, 'x');
    std::string b;
    std::memcpy(&b, &a, sizeof a);
    return 0;
}
