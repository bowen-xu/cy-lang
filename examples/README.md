> **Language**: **English** · [简体中文](README.zh-CN.md)

# Cy Example Suite

This directory contains runnable `.cy` programs organized by **algorithms**, **data structures**, and **design patterns**. Each program defines `main() -> int64` and can be executed directly with the Cy CLI:

```bash
./cy run examples/algorithms/knapsack.cy
```

The process exit code carries the program result; you can also add `print(...)` calls to inspect intermediate values.

## Catalog

### Algorithms

| File | Description | Status |
| --- | --- | --- |
| `algorithms/gcd.cy` | Euclidean GCD algorithm | Pass, returns 6 |
| `algorithms/binary_search.cy` | Binary search on sorted list | Pass, returns 3 |
| `algorithms/insertion_sort.cy` | In-place insertion sort | Known issue: value parameter does not mutate caller list |
| `algorithms/sieve.cy` | Sieve of Eratosthenes | Pass, returns 10 |
| `algorithms/knapsack.cy` | 1D 0/1 knapsack dynamic programming | Pass, returns 7 |
| `algorithms/factorial_recursive.cy` | Recursive factorial | Pass, returns 720 |
| `algorithms/fibonacci_iterative.cy` | Iterative Fibonacci | Pass, returns 55 |
| `algorithms/prefix_sum.cy` | List prefix sums | Pass, returns 2740 |
| `algorithms/coin_change.cy` | Minimum coins dynamic programming | Pass, returns 2 |
| `algorithms/floyd_warshall.cy` | Floyd-Warshall all-pairs shortest paths | Pass, returns 4 |
| `algorithms/graph_bfs.cy` | Adjacency-matrix BFS | Pass, returns 2 |
| `algorithms/linear_search.cy` | Linear search | Pass, returns 2 |
| `algorithms/count_frequency.cy` | Frequency counting with `dict` | Pass, returns 321 |
| `algorithms/quick_sort.cy` | In-place quicksort | Known issue: value parameter does not mutate caller list |
| `algorithms/dfs.cy` | Recursive DFS with `ref[list[bool]]` visited state | Pass, returns 4 |
| `algorithms/dijkstra.cy` | Adjacency-matrix Dijkstra shortest path | Pass, returns 4 |
| `algorithms/topological_sort.cy` | Kahn topological sort | Pass, returns 4 |
| `algorithms/union_find.cy` | Disjoint-set union | Known issue: class list field hits zero-cost EH boundary |
| `algorithms/lcs.cy` | Longest common subsequence | Pass, returns 3 |
| `algorithms/lis.cy` | Longest increasing subsequence | Pass, returns 4 |
| `algorithms/rod_cutting.cy` | Rod cutting dynamic programming | Pass, returns 22 |
| `algorithms/edit_distance.cy` | Edit distance dynamic programming | Pass, returns 2 |
| `algorithms/activity_selection.cy` | Greedy activity selection | Pass, returns 4 |
| `algorithms/subset_sum.cy` | Subset sum backtracking | Pass, returns 1 |
| `algorithms/n_queens.cy` | N-Queens backtracking | Pass, returns 1 |
| `algorithms/bellman_ford.cy` | Bellman-Ford shortest paths with negative edges | Pass, returns 5 |
| `algorithms/prim.cy` | Prim minimum spanning tree | Pass, returns 4 |
| `algorithms/bipartite.cy` | Bipartite graph coloring | Pass, returns 1 |
| `algorithms/merge_sort.cy` | Merge sort | Pass, returns 12345 |
| `algorithms/counting_sort.cy` | Counting sort | Pass, returns 11234 |
| `algorithms/modular_power.cy` | Modular exponentiation | Pass, returns 24 |
| `algorithms/prime_factors.cy` | Prime factorization | Pass, returns 2237 |
| `algorithms/kmp.cy` | KMP byte-string search | Pass, returns 10 |
| `algorithms/rabin_karp.cy` | Rabin-Karp byte-string search | Pass, returns 6 |
| `algorithms/byte_palindrome.cy` | Byte palindrome check | Pass, returns 1 |
| `algorithms/run_length_encoding.cy` | Byte run-length encoding | Pass, returns 632 |
| `algorithms/segment_intersection.cy` | Line segment intersection | Pass, returns 1 |
| `algorithms/heap_sort.cy` | Heap sort | Pass, returns 12345 |
| `algorithms/radix_sort.cy` | Radix sort | Pass, returns 1 |
| `algorithms/kruskal.cy` | Kruskal minimum spanning tree | Pass, returns 4 |
| `algorithms/strong_components.cy` | Kosaraju strongly connected components | Pass, returns 2 |
| `algorithms/matrix_chain.cy` | Matrix chain multiplication DP | Pass, returns 18000 |
| `algorithms/permutations.cy` | Permutation generation | Pass, returns 61332 |
| `algorithms/huffman_cost.cy` | Huffman merge cost | Pass, returns 224 |
| `algorithms/sudoku.cy` | 4x4 Sudoku solver and verifier | Pass, returns 1 |
| `algorithms/convex_hull.cy` | Monotone chain convex hull | Pass, returns 4 |
| `algorithms/merge_sort_edges.cy` | Merge sort empty and duplicate edge cases | Pass, returns 1 |
| `algorithms/merge_stability.cy` | Merge sort stability check | Pass, returns 1 |
| `algorithms/counting_sort_edges.cy` | Counting sort empty and range boundary cases | Pass, returns 1 |
| `algorithms/dfs_iterative.cy` | Explicit-stack iterative DFS | Pass, returns 4 |
| `algorithms/codepoint_palindrome.cy` | Unicode code point palindrome | Pass, returns 1 |
| `algorithms/segment_intersection_edges.cy` | Collinear and endpoint intersection edges | Pass, returns 1 |
| `algorithms/quick_sort_ref.cy` | Reference-based quicksort with edge cases | Pass, returns 1 |
| `algorithms/dijkstra_priority_queue.cy` | Priority-queue Dijkstra | Known issue: queue class hits zero-cost EH boundary |
| `algorithms/topological_cycle.cy` | Topological sort cycle detection | Pass, returns 1 |
| `algorithms/edit_distance_string.cy` | Byte-string edit distance | Pass, returns 3 |
| `algorithms/huffman_tree.cy` | Huffman coding tree and codewords | Pass, returns 224 |
| `algorithms/sudoku9.cy` | 9x9 Sudoku solver and verifier | Pass, returns 1 |

### Data Structures

| File | Description | Status |
| --- | --- | --- |
| `data_structures/stack.cy` | Fixed-capacity stack | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/queue.cy` | Fixed-capacity queue | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/circular_queue.cy` | Circular queue | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/min_heap.cy` | Binary min-heap | Known issue: hits zero-cost EH boundary |
| `data_structures/binary_tree_traversal.cy` | Binary tree in-order traversal | Known issue: hits zero-cost EH boundary |
| `data_structures/singly_linked_list.cy` | Singly linked list with manual deallocation | Pass, returns 6 |
| `data_structures/doubly_linked_list.cy` | Doubly linked list | Pass, returns 444 |
| `data_structures/bst.cy` | Binary search tree lookup | Pass, returns 1 |
| `data_structures/adjacency_list.cy` | Graph adjacency list | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/sparse_matrix.cy` | Sparse matrix-vector multiply | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/trie.cy` | Trie prefix tree | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/deque.cy` | Double-ended queue | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/avl_tree.cy` | AVL tree insertion and rotations | Pass, returns 213 |
| `data_structures/priority_queue.cy` | Priority queue | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/lru_cache.cy` | LRU cache | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/immutable_snapshot.cy` | Value-semantics snapshot | Known issue: class list field hits zero-cost EH boundary |
| `data_structures/copy_on_write.cy` | Copy-on-write container | Pass, returns 19 |
| `data_structures/bst_mutation.cy` | BST insertion, deletion, and cleanup | Pass, returns 1 |
| `data_structures/list_value_lifecycle.cy` | List return, copy, and assignment isolation | Pass, returns 1 |
| `data_structures/linked_list_lifecycle.cy` | Linked list references, returns, and destructor counts | Pass, returns 1 |
| `data_structures/exception_cleanup.cy` | Destructor cleanup during exception unwind | Pass, returns 1 |
| `data_structures/container_lifecycle.cy` | Copy and destruction of class containing list | Known issue: hits zero-cost EH boundary |
| `data_structures/iterator_mutation_probe.cy` | Observation of appending during iteration | Observation: currently returns 203; semantics unspecified |

### Design Patterns

| File | Description | Status |
| --- | --- | --- |
| `patterns/strategy.cy` | Strategy via function values | Pass, returns 29 |
| `patterns/factory.cy` | Factory returning distinct classes | Pass, returns 50 |
| `patterns/adapter.cy` | `FahrenheitAdapter` wrapping `CelsiusSensor` | Pass, returns 68 |
| `patterns/state_machine.cy` | `TrafficLight` state transitions | Pass, returns 1 |
| `patterns/closure_factory.cy` | Closure factory | Pass, returns 22 |
| `patterns/template_method.cy` | Template Method with `vref` hooks | Pass, returns 28 |
| `patterns/dynamic_dispatch.cy` | Dynamic dispatch through `vref` interface | Pass, returns 33 |
| `patterns/builder.cy` | Chained Builder construction | Pass, returns 220 |
| `patterns/null_object.cy` | Null Object with `vref` | Pass, returns 195 |
| `patterns/repository.cy` | Repository wrapping `dict` | Known issue: class dict field hits zero-cost EH boundary |
| `patterns/visitor.cy` | Visitor + `vref` double dispatch | Pass, returns 25 |
| `patterns/decorator.cy` | Closure Decorator | Pass, returns 23 |
| `patterns/memento.cy` | State save and restore | Pass, returns 4 |
| `patterns/facade.cy` | Checkout coordinating inventory and payment | Pass, returns 13 |
| `patterns/bridge.cy` | Separating `Shape` and `Renderer` | Pass, returns 23 |
| `patterns/proxy.cy` | Access-control Proxy | Pass, returns 24 |
| `patterns/chain_of_responsibility.cy` | Validation chain of responsibility | Pass, returns 7 |
| `patterns/observer.cy` | Subscriber list and notifications | Pass, returns 77 |
| `patterns/command.cy` | Undoable Command | Pass, returns 10 |
| `patterns/prototype.cy` | Prototype cloning with list field | Known issue: return type hits zero-cost EH boundary |
| `patterns/factory_method.cy` | Factory Method | Pass, returns 42 |
| `patterns/composite.cy` | Composite object tree | Pass, returns 12 |
| `patterns/interpreter.cy` | Expression Interpreter | Pass, returns 6 |
| `patterns/mediator.cy` | Dialog Mediator | Pass, returns 30 |
| `patterns/flyweight.cy` | Shared Style Flyweight | Pass, returns 9 |
| `patterns/iterator.cy` | Custom Iterator protocol | Pass, returns 10 |
| `patterns/dependency_injection.cy` | Constructor-injected tax strategy | Pass, returns 45 |
| `patterns/pipeline.cy` | Two-stage data processing pipeline | Pass, returns 14 |
| `patterns/mvc.cy` | Counter MVC | Pass, returns 20 |
| `patterns/event_bus.cy` | Event bus | Pass, returns 7 |
| `patterns/transaction.cy` | Transaction rollback | Pass, returns 100 |
| `patterns/object_pool.cy` | Fixed-capacity object pool | Known issue: class list field hits zero-cost EH boundary |
| `patterns/abstract_factory.cy` | Abstract Factory | Pass, returns 12 |
| `patterns/layered_decorator.cy` | Layered Decorator with exception propagation | Pass, returns 23 |
| `patterns/ttl_cache.cy` | TTL cache with injected logical clock | Pass, returns 1 |
| `patterns/caching_proxy.cy` | Caching Proxy | Pass, returns 1 |
| `patterns/object_pool_lifecycle.cy` | Object pool borrow/return and resource destruction | Pass, returns 1 |
| `patterns/command_replay.cy` | Command undo and replay | Pass, returns 15 |
| `patterns/singleton.cy` | Singleton with explicit lifecycle | Pass, returns 42 |

Known-issue examples are intentionally kept in the suite as natural user-written regression targets rather than rewritten around compiler limitations.

## Verification

Run the example result verifier (checks index completeness and expected LLJIT exit codes):

```bash
python tools/verify_example_results.py
```

Pass `--build` to also build and run native executables:

```bash
python tools/verify_example_results.py --build
```
