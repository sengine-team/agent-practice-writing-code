enum class Color { Red, Green, Blue };
static int f(Color c) {
    switch (c) {
    case Color::Red: return 1;
    case Color::Green: return 2;
    }
    return 0;
}
int run() { return f(Color::Blue); }
