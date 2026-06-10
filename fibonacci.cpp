#include <chrono>
#include <iostream>

long long fibonacci(long long n)
{
    // if (n < 0)
    // {
    //     throw "n 必须是非负整数";
    // }
    if (n == 0)
    {
        return 0;
    }
    if (n == 1)
    {
        return 1;
    }
    return fibonacci(n - 1) + fibonacci(n - 2);
}

int main()
{
    auto t1 = std::chrono::high_resolution_clock::now();
    long long res = fibonacci(37);
    auto t2 = std::chrono::high_resolution_clock::now();
    std::cout << res << std::endl;
    std::cout << "执行时间 " << std::chrono::duration_cast<std::chrono::milliseconds>(t2 - t1).count() / 1000.0 << " 秒"
              << std::endl;
    return 0;
}