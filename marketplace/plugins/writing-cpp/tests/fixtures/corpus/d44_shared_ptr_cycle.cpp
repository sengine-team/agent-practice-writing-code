#include <memory>
struct Node { std::shared_ptr<Node> next; };
int run() {
    auto a = std::make_shared<Node>();
    auto b = std::make_shared<Node>();
    a->next = b;
    b->next = a;
    return 0;
}
