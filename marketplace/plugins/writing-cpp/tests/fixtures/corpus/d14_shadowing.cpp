int run() {
    int total = 0;
    for (int i = 0; i < 3; ++i) {
        int total = i * 2;
        if (total > 100) return 1;
    }
    return total;
}
