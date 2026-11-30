#include <cstddef>
#include <cstdint>
#include <cstring>
#include <new>

std::uintptr_t address(const char* bytes) {
    return reinterpret_cast<std::uintptr_t>(bytes);
}

char* mutable_view(const char* bytes) {
    return const_cast<char*>(bytes);
}

void copy_bytes(void* to, const void* from, std::size_t count) {
    std::memcpy(to, from, count);
}

int* place(void* storage) {
    return new (storage) int{0};
}
