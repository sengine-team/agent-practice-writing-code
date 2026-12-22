#pragma once
#include <string>
#include <string_view>

namespace demo {
[[nodiscard]] std::string greet(std::string_view name);
} // namespace demo
