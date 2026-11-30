#include "greeter.hpp"

#include <string>
#include <string_view>

namespace demo {
std::string greet(std::string_view name) {
  std::string out = "Hello, ";
  out += name;
  return out;
}
} // namespace demo
