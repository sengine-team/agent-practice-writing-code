#include <string>
struct Animal {
    virtual ~Animal() = default;
    virtual std::string name() const { return "animal"; }
};
struct Dog : Animal {
    std::string name() const override { return "dog"; }
    int tricks = 3;
};
static std::string describe(Animal a) { return a.name(); }
int run() {
    Dog d;
    return static_cast<int>(describe(d).size()) - 6;
}
