static int risky(int k) {
    if (k > 0) throw 1;
    return 0;
}
int run() {
    try {
        return risky(1);
    } catch (...) {
    }
    return 0;
}
