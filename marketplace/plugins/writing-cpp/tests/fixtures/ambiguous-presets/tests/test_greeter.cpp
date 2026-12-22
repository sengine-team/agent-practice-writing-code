#include <cstdlib>
#include <iostream>

#include "greeter.hpp"

int main() {
  if (demo::greet("x") != "Hello, x") {
    std::cerr << "greet mismatch\n";
    return EXIT_FAILURE;
  }
  return EXIT_SUCCESS;
}
