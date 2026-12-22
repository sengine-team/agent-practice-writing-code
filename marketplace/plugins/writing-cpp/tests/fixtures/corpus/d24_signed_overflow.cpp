#include <climits>
static int next(int x) { return x + 1; }
int run() { return next(INT_MAX) == INT_MIN ? 0 : 1; }
