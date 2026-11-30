#include <cstdlib>

// The alias below is a real check name, so the script cannot tell that clang-tidy reports this
// warning as cert-err34-c and that the suppression therefore does nothing. Known limit.
int parse(const char* text) {
    return std::atoi(text);  // NOLINT(bugprone-unchecked-string-to-number-conversion): alias name
}
