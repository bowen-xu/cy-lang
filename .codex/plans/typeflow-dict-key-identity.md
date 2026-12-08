# TypeFlow 静态字典键身份与运行时一致性

## 2026-12-08 共享转换与未闭合消费者

- 共享 primitive 转换试验与基线的 196 个赋值方向及 2548 个双成员 variant 首匹配结果
  一致；`int64` 写入 `variant[int8,int64]` 实际选择声明顺序的第一个可赋值成员，不能
  按源类型精确匹配猜 tag。溢出、浮点位、nominal/ref 及实际目标 storage 仍需证明。
- typed hash 隔离候选的完整 TypeFlow/fixture 仍为 36 项失败；旧冻结完整 unit 为
  63 项失败，二者版本不同，不可混算。公开 tuple 投影、view、增量重放、lvalue 及
  摘要/所有权仍未闭合；有限域穷举与已通过的窄回归不能证明流水线完整。
- 多目标引用需从同一输入分别计算并合流，不能把一次写作用到所有候选；内部容器事实
  回写失败时现有路径会静默保留旧常量。隔离的定向传播与保守回退尚未证明别名、异常
  和真实用户类型错误的完整语义，不合入。详见
  `/private/tmp/cy-typed-hash-shared-review-report.md`。

## 2026-12-08 有界写入事实与接口对照

- 未知 key 的同类型并不证明同值；单 marker 汇总若把早期写移到后续删除之后，将把已
  删除的值重新引入。真实“动态 str 写、删除确定键、动态 bool 写”对照中，旧实现
  可精确得到 bool，隔离合并原型却变宽；不能合入。完整证据见
  `/private/tmp/cy-dynamic-write-audit-report.md`。
- 有界模型应同时保留槽的 must/may 存在、已知写覆盖位置及未知写可能匹配的值，join 与
  循环加宽不得丢弃动态效果，也不能把删除前事件移到删除后。异常前缀与摘要回放须
  消费同一因果模型。
- 公共 `const_value` 的 tuple 兼容需要显式、不会丢失内部 typed identity 的接口边界；
  tuple 子类试验出现非一致相等与底层访问泄漏，不能依赖它作透明兼容。
- dict/set 的 hash-key 比较与 `items()` membership 的语言值比较并不总相同。已知
  +0 键、用运行时计算出的 -0 查询时，key membership 为假但对应 item membership
  为真；真实程序在 JIT/native O0/O2、四 gate 返回 10。

状态：待设计和实现。不得将按已知碰撞枚举的隔离原型合入。

## 已复现问题

- `dict[variant[int64,bool],int64] = {1:1, True:42}` 中，运行时按 variant tag 区分
  两个键，`len(d)*10+d[1]` 在 JIT O0/O2 得到 21；同一语义 HIR 的 TypeFlow 却断言
  常量 52。`variant[int64,float64]` 的 0 和 0.0 也存在不同 tag 的两个运行时键。
- 对 `dict[float64,int64]`，由 `-1.0 * 0.0` 计算出的负零和正零以不同字节存入两个
  键：JIT O0/O2 同样返回 21，而 TypeFlow 断言 52。源码字面 `-0.0` 的现有 lowering
  会得到正零，不能据此推断所有正负零键相等。负零及类型事实必须按实际生成值验证。
- `{"x":1,"x":42}` 运行时为一个 x=42，但公开的 TypeFlow 摘要原始常量事实保留
  两项；普通 len 和索引消费者各自重新合并，单个 `**` 消费者却误报重复关键字。
- `normalize_static_dict_entries` 使用 Python dict 的键相等性，混淆不同 tag 的数值及
  正负零。对所有浮点或异类型键一律放弃精度的原型使六个现有测试失败；按已知碰撞形式
  特判虽通过部分测试，不能证明其他键安全，均未合入。证据与范围见
  `/private/tmp/cy-typeflow-dict-key-identity-review.md`。

## 补充的共享身份与顺序边界

- `set[variant[int64,bool]]={1,True}` 的 JIT O0/O2 实际长度为 2，TypeFlow 却断言为 1；
  dict 与 set、keys/values/items 视图应共享 runtime hash key 身份。哈希表迭代按槽顺序，
  不是插入顺序；不能由静态 facts 的展示顺序推断迭代结果。
- `ref(d[1])` 与 `ref(d[True])` 当前在 `lvalue_targets` 的 frozenset 中会被 Python
  相等性合并；参数 index 写入/删除摘要及 field/index 嵌套路径也以裸 key 存储。身份须
  覆盖引用/借用、删除、摘要生产与回放及公开声明，不能仅包装字典 entries。
- 两个相同类型的未知键不代表同一具体键。真实 Cy 中连续 `d[x]='x'; d[y]=True` 后读
  `d[1]` 应保留 str 的可能性，当前 TypeFlow 丢失它并在 enforce 误拒；apply 有独立的
  下标适配拒绝。事件次序与 may-alias 须在 join、循环和递归中有界且保守地传播。
- 额外迁移矩阵及各实证范围见 `/private/tmp/cy-dict-key-responsibility-matrix.md`；
  float32 舍入、实际 resolved variant tag 及自定义 callback 的证据见
  `/private/tmp/cy-dict-key-abi-typeflow-report.md`。不可把语言值相等与哈希键等价混为一谈。

## 实施边界

1. 定义可哈希、不可变的已知键身份：规范化 storage TypeKey、variant 实际 tag 和运行时
   hash/equality 对应的精确值或位/字节；显示用的原始键与身份分离。tag 使用与 lowering
   同一成员顺序及转换后类型；未知的类型、值或运行时表示不能当成普通 Python 常量。
2. 固定宽度整数和 bool 使用转换后的位；字符串使用实际字节和长度；float32/64 仅在能
   证明与生成值一致时保存精确位，覆盖正负零、NaN 与舍入。自定义 hash/equality 及其
   副作用不得通过 Python 编译期比较模拟；无法证明时保守表达未知。
3. 统一字面量、构造、读取、更新、删除、成员关系、动态键 marker 和 kwargs 展开的键
   事实；内部投影可保留首次出现位置和最后一次写入值，但不得将其当作运行时遍历顺序。
   每个 key/value 表达式仍按源码顺序
   恰好求值，包括被覆盖条目，异常与所有权路径不能因静态去重而被移除。
4. 同步迁移摘要常量映射、函数特化及增量缓存签名、复制和 fixture/JSON 投影，保持
   已有公开模型接口；一处改成 typed key 而其余消费者仍按 Python 相等比较不算完成。
   真实动态 hash/eq、类型擦除和目标 ABI 布局均须使用已解析 metadata，不在后端猜测。

## 验收

- 单一字典重复键及多个独立展开来源分别测试；覆盖键和值副作用、抛异常和覆盖时释放。
- 数值类型及宽度、bool/int 和 int/float variant 同值异 tag、正负零、float32 舍入、
  NaN、字符串及自定义 hash/equality，比较运行时结果与 TypeFlow 推断；无法证明的情况
  不得产生错误常量。测试动态更新/删除、分支、引用、摘要及增量复用。
- JIT/native、O0/O2、四 gate，完整 TypeFlow/unit、相关集成与示例和既有 gate 对照。
  当前没有可合入的生产补丁，也不把上述 TypeFlow 错误称为已复现的运行时代码生成错误。
