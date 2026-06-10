---
title: 函数重载和重写
summary: 理解普通 def 的替换语义、@overload 的追加语义，以及静态解析的候选选择顺序。
guideSection: 函数重载和重写
code: language/overload-resolution.cy
concepts:
  - 普通 def 会重启当前作用域中的同名 overload set。
  - @overload 会向当前 overload set 追加一个候选。
  - 调用点按静态实参类型解析，并优先选择后出现的匹配候选。
---

## 静态重载模型

Cy 的函数重载是 module 和 class 层级的静态机制。编译器会在语义分析阶段收集同名函数候选，并在调用点根据静态实参类型选择目标；如果没有匹配候选，会在编译时报错。

这个模型不做运行时动态重载分派。函数体里的控制流不会改变某个名字的 overload set，局部函数也不会参与外层同名函数的重载合并。

## def 和 @overload

普通 `def name(...)` 表示重写：它会丢弃当前作用域中 `name` 之前可见的候选集合，并用当前函数开启一个新的候选集合。

`@overload def name(...)` 表示重载：它会把当前函数追加到已有候选集合中。

右侧示例中，前两个 `pick` 候选先支持 `int64` 和 `bool`。随后普通 `def pick(value: float64)` 会重启 `pick` 的候选集合，因此之前的 `bool` 候选不再属于最终 overload set。最后一个 `@overload pick(value: int64)` 会追加到新的集合中，所以最终可调用的是 `float64` 和后面的 `int64` 版本。

## 最新匹配胜出

当多个候选都能匹配同一个调用时，Cy 会按源码顺序的反向扫描选择目标，也就是后出现的匹配候选优先。

示例里的两个 `choose(value: int64)` 都能匹配 `choose(0)`，实际会选择第二个版本，所以 `latest_match` 的值是 `2`。

## Class method 也使用同一规则

class method 的重载和重写规则与 module 函数一致。普通 method `def score(self, value: bool)` 会重启 `Box.score` 的候选集合；后面的 `@overload score(self, value: int64)` 再追加到这个新集合中。

因此，`box.score(True)` 会选择 `bool` 版本，`box.score(4)` 会选择后追加的 `int64` 版本。前面定义过的 `str` 版本已经被普通 `def score(... bool ...)` 覆盖，不再参与最终解析。

## import 的同名绑定

`from module import name` 使用普通绑定，语义上等价于 replace。`@overload from module import name` 使用重载式 import，语义上等价于 append。

```cy
@overload
from overload_import_a import imported_score

@overload
from overload_import_b import imported_score

@overload
def imported_score(value: bool) -> int64:
    return 70
```

右侧示例的辅助模块 `overload_import_a.cy` 和 `overload_import_b.cy` 分别提供 `str` 与 `float64` 版本的 `imported_score`。主文件用两个 `@overload from ... import ...` 把它们合并到同一个本地 overload set 中，然后再用本地 `@overload def imported_score(value: bool)` 追加一个 `bool` 候选。

`@overload from module import *` 也属于重载式 import，但只会选择被导入模块中的 public 函数候选；非函数声明不会进入合并集合。

需要注意的是，`@overload import module` 和 `@overload import module as alias` 当前是非法的。namespace import 不会创建裸名函数绑定，因此没有可追加的本地 overload set。

import 和本地函数定义的源码顺序会影响最终候选集合。入口函数 `main()` 仍然应放在模块最后，避免在入口之后继续追加声明。
