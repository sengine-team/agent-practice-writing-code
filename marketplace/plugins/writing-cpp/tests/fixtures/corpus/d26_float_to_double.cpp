static double scale(float f) { return f * 2.0; }
int run() { return scale(1.5f) == 3.0 ? 0 : 1; }
