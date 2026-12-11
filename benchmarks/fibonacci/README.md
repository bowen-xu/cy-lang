# Fibonacci Benchmark

This directory contains matching recursive Fibonacci implementations in Cy, C++, and Python used to track backend optimization parity and performance regressions.

## Running

Run via Cy LLJIT:

```bash
./cy run -O3 benchmarks/fibonacci/fibonacci.cy
```

Build a native executable:

```bash
./cy build -O3 benchmarks/fibonacci/fibonacci.cy -o fibonacci_cy
./fibonacci_cy
```

Compare against C++:

```bash
c++ -O3 benchmarks/fibonacci/fibonacci.cpp -o fibonacci_cpp
python tools/compare_fibonacci_perf.py --cpp-exe ./fibonacci_cpp
```
