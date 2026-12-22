#include "greeter.hpp"

#include <string>
#include <string_view>

namespace demo {
std::string greet(std::string_view name) {
  const char *prefix = 0;
  if (name.empty())
    prefix = "Hello, ";
  std::string out = prefix == nullptr ? "Hello, " : prefix;
  out += name;
  return out;
}
} // namespace demo
