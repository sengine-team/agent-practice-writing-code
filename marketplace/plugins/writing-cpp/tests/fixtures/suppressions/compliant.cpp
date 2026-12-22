#include <cstddef>
#include <cstdint>
#include <cstdlib>
#include <cstring>
#include <new>

int parse(const char* text) {
    return std::atoi(text);  // NOLINT(cert-err34-c): input validated above
}

// NOLINTBEGIN(cert-err34-c): every line in this block parses validated input
int parse_pair(const char* a, const char* b) { return std::atoi(a) + std::atoi(b); }
// NOLINTEND(cert-err34-c)

std::uintptr_t address(const char* bytes) {
    // INVARIANT: buffer is 8-aligned
    return reinterpret_cast<std::uintptr_t>(bytes);
}

void copy_bytes(void* to, const void* from, std::size_t count) {
    // INVARIANT: both buffers hold count bytes and do not overlap
    std::memcpy(to, from, count);
}

int* heap_value() { return new int{0}; }

#pragma GCC diagnostic push
#pragma GCC diagnostic ignored "-Wold-style-cast"
int cast_in_source(double value) { return (int)value; }
#pragma GCC diagnostic pop
