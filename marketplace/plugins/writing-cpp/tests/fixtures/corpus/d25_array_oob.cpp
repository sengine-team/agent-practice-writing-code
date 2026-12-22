int run() {
    int a[4] = {1, 2, 3, 4};
    int s = 0;
    for (int i = 0; i <= 4; ++i) s += a[i];
    return s > 0 ? 0 : 1;
}
