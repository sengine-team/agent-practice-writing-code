// The one strict-warning violation: `unused` is never read (-Wunused-parameter).
int twice(int value, int unused) {
    return value * 2;
}

int main() {
    return twice(0, 1);
}
