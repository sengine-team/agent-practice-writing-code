#include <cstring>
int run() {
    char buf[8];
    const char* src = "this string is longer than eight bytes";
    std::strcpy(buf, src);
    return buf[0] == 't' ? 0 : 1;
}
