#include "greeter.hpp"

#include <optional>
#include <string>
#include <string_view>

namespace demo {
std::string greet(std::string_view name) {
  std::optional<std::string_view> chosen;
  if (!name.empty()) {
    chosen = name;
  }
  std::string out = "Hello, ";
  out += chosen.value_or("nobody");
  return out;
}
} // namespace demo
