struct Config {
    int retries;
    bool verbose;
    Config() {}
};
int run() {
    Config c;
    return c.retries;
}
