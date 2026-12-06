#include "hash_table.hpp"

#include <array>
#include <cstdio>
#include <cstring>
#include <stdexcept>
#include <string_view>

struct CallbackFailure
{
};

// 每次运行只验证一种容器和故障；全局计数仅供 C ABI 故障注入回调共享。
static int hash_countdown = 0;
static int equality_countdown = 0;
static int64_t throwing_key = -1;
static std::array<int, 16> destroyed{};
static void *observed_container = nullptr;
static bool observed_dict = false;
static int64_t length_during_destruction = -1;
static int64_t contains_during_destruction = -1;
static bool observed_incomplete_rehash = false;

static void observe_rehash_length()
{
    const int64_t length = observed_dict ? cy_dict_len(observed_container) : cy_set_len(observed_container);
    observed_incomplete_rehash = observed_incomplete_rehash || length != 5;
}

static void require(bool condition, const char *message)
{
    if (!condition)
    {
        throw std::runtime_error(message);
    }
}

static uint64_t collision_hash(const void *)
{
    if (hash_countdown > 0)
    {
        observe_rehash_length();
        if (--hash_countdown == 0)
        {
            throw CallbackFailure{};
        }
    }
    return 1;
}

static int64_t equal_key(const void *left, const void *right)
{
    if (equality_countdown > 0)
    {
        observe_rehash_length();
        if (--equality_countdown == 0)
        {
            throw CallbackFailure{};
        }
    }
    return *static_cast<const int64_t *>(left) == *static_cast<const int64_t *>(right);
}

static void destroy_key(void *item)
{
    const int64_t key = *static_cast<const int64_t *>(item);
    require(key > 0 && key < static_cast<int64_t>(destroyed.size()), "invalid destructor input");
    destroyed[static_cast<size_t>(key)] += 1;
    if (key == throwing_key)
    {
        length_during_destruction = observed_dict ? cy_dict_len(observed_container) : cy_set_len(observed_container);
        contains_during_destruction =
            observed_dict ? cy_dict_contains(observed_container, item) : cy_set_contains(observed_container, item);
        throw CallbackFailure{};
    }
}

class Container
{
public:
    explicit Container(bool is_dict) : is_dict_(is_dict)
    {
        pointer_ = is_dict ? cy_dict_create(8, 8, 0, collision_hash, equal_key, destroy_key)
                           : cy_set_create(8, 0, collision_hash, equal_key, destroy_key);
        observed_container = pointer_;
        observed_dict = is_dict;
    }

    ~Container()
    {
        if (is_dict_)
        {
            cy_dict_free(pointer_);
        }
        else
        {
            cy_set_free(pointer_);
        }
    }

    Container(const Container &) = delete;
    Container &operator=(const Container &) = delete;

    void insert(int64_t key)
    {
        const int64_t value = key * 10;
        if (is_dict_)
        {
            cy_dict_set(pointer_, &key, &value);
        }
        else
        {
            cy_set_add(pointer_, &key);
        }
    }

    bool contains(int64_t key) const
    {
        return is_dict_ ? cy_dict_contains(pointer_, &key) != 0 : cy_set_contains(pointer_, &key) != 0;
    }

    int64_t size() const { return is_dict_ ? cy_dict_len(pointer_) : cy_set_len(pointer_); }

    int64_t remove(int64_t key) { return is_dict_ ? cy_dict_remove(pointer_, &key) : cy_set_remove(pointer_, &key); }

    void check_values() const
    {
        if (!is_dict_)
        {
            return;
        }
        for (int64_t index = 0; index < size(); ++index)
        {
            const int64_t key = *static_cast<const int64_t *>(cy_dict_key_ref(pointer_, index));
            const int64_t value = *static_cast<const int64_t *>(cy_dict_value_ref(pointer_, index));
            require(value == key * 10, "rehash lost key/value correspondence");
        }
    }

private:
    bool is_dict_;
    void *pointer_;
};

static void check_destruction_counts(int64_t last_key)
{
    for (int64_t key = 1; key <= last_key; ++key)
    {
        require(destroyed[static_cast<size_t>(key)] == 1, "key destroyed zero or multiple times");
    }
}

static void verify_rehash_failure(bool is_dict, bool hash_failure)
{
    {
        Container container(is_dict);
        for (int64_t key = 1; key <= 5; ++key)
        {
            container.insert(key);
        }
        // 第六项触发扩容；只在迁移已有项的中途抛异常。
        (hash_failure ? hash_countdown : equality_countdown) = 2;
        bool caught = false;
        try
        {
            container.insert(6);
        }
        catch (const CallbackFailure &)
        {
            caught = true;
        }
        hash_countdown = 0;
        equality_countdown = 0;
        require(caught, "callback failure was not propagated");
        require(!observed_incomplete_rehash, "callback observed partially published rehash");
        require(container.size() == 5, "failed rehash changed original length");
        for (int64_t key = 1; key <= 5; ++key)
        {
            require(container.contains(key), "failed rehash lost an original key");
            require(destroyed[static_cast<size_t>(key)] == 0, "rehash destroyed an original key");
        }
        require(!container.contains(6), "failed rehash published the new key");
        container.check_values();
        container.insert(6);
        require(container.size() == 6, "retry after rehash failure failed");
        container.check_values();
    }
    check_destruction_counts(6);
}

static void verify_remove_failure(bool is_dict)
{
    {
        Container container(is_dict);
        for (int64_t key = 1; key <= 5; ++key)
        {
            container.insert(key);
        }
        throwing_key = 3;
        bool caught = false;
        try
        {
            container.remove(3);
        }
        catch (const CallbackFailure &)
        {
            caught = true;
        }
        throwing_key = -1;
        require(caught, "destructor failure was not propagated");
        require(length_during_destruction == 4, "destructor observed the old length");
        require(contains_during_destruction == 0, "destructor observed its slot as live");
        require(container.size() == 4 && !container.contains(3), "failed destructor left a live slot");
        require(container.remove(3) == 0, "failed destructor allowed another removal");
        container.check_values();
    }
    check_destruction_counts(5);
}

static void verify_successful_rehash(bool is_dict)
{
    {
        Container container(is_dict);
        for (int64_t key = 1; key <= 12; ++key)
        {
            container.insert(key);
        }
        require(container.size() == 12, "successful rehash lost length");
        for (int64_t key = 1; key <= 12; ++key)
        {
            require(container.contains(key), "successful rehash lost a key");
        }
        container.check_values();
    }
    check_destruction_counts(12);
}

int main(int argc, char **argv)
{
    if (argc != 3)
    {
        return 2;
    }
    const bool is_dict = std::strcmp(argv[1], "dict") == 0;
    const std::string_view scenario(argv[2]);
    try
    {
        if (scenario == "hash" || scenario == "equality")
        {
            verify_rehash_failure(is_dict, scenario == "hash");
        }
        else if (scenario == "remove")
        {
            verify_remove_failure(is_dict);
        }
        else if (scenario == "success")
        {
            verify_successful_rehash(is_dict);
        }
        else
        {
            return 2;
        }
    }
    catch (const std::exception &error)
    {
        std::fprintf(stderr, "%s\n", error.what());
        return 1;
    }
    return 0;
}
