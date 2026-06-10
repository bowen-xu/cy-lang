---
title: 函数重载和重写
summary: 理解普通 def 的替换语义、@overload 的追加语义，以及调用点如何选择候选。
guideSection: 函数重载和重写
code: language/overload-resolution.cy
concepts:
  - 普通 def 会替换当前作用域中的同名候选集合。
  - @overload 会把函数或导入项追加到候选集合。
  - 调用点按静态实参类型解析，后出现的匹配候选优先。
---

## 静态重载模型

这一节接在 [Decorator](/learn/language/decorators) 之后阅读会更自然：先知道 `@overload` 的写法，再理解它如何影响同名函数的候选集合。

Cy 的函数重载是 module 和 class 层级的静态机制。编译器会先收集同名函数候选，再在调用点根据静态实参类型选择目标；如果没有匹配候选，会在编译时报错。

这个模型不做运行时动态重载分派。函数体里的 `if`、`match` 等控制流不会改变某个名字的候选集合，局部函数也不会参与外层同名函数的重载合并。

## def 和 @overload

普通 `def name(...)` 表示重写，也就是替换当前作用域中 `name` 之前可见的候选集合，并用当前函数开启一个新的候选集合。

`@overload def name(...)` 表示重载，也就是把当前函数追加到已有候选集合中。

右侧示例中，前两个 `pick` 候选先支持 `int64` 和 `bool`。随后普通 `def pick(value: float64)` 会替换 `pick` 的候选集合，因此之前的 `bool` 候选不再参与最终解析。最后一个 `@overload pick(value: int64)` 会追加到新的集合中，所以最终可调用的是 `float64` 和后面的 `int64` 版本。

这和 [函数和多返回值](/learn/language/functions) 里的普通函数定义不同：那里只有一个同名函数，所以不需要考虑候选集合。

## 最新匹配胜出

当多个候选都能匹配同一个调用时，Cy 会按源码顺序的反向扫描选择目标，也就是后出现的匹配候选优先。

示例里的两个 `choose(value: int64)` 都能匹配 `choose(0)`，实际会选择第二个版本，所以 `latest_match` 的值是 `2`。

## Class method 也使用同一规则

class method 的重载和重写规则与 module 函数一致。普通 method `def score(self, value: bool)` 会替换 `Box.score` 的候选集合；后面的 `@overload score(self, value: int64)` 再追加到这个新集合中。

因此，`box.score(True)` 会选择 `bool` 版本，`box.score(4)` 会选择后追加的 `int64` 版本。前面定义过的 `str` 版本已经被普通 `def score(... bool ...)` 覆盖，不再参与最终解析。

如果你还不熟悉 `class` 和 `self`，可以先回到 [类和值语义](/learn/language/classes)；如果关注子类覆盖父类方法，可以继续看 [继承](/learn/language/inheritance)。

## import 的同名绑定

`from module import name` 使用普通绑定，语义上等价于 replace。`@overload from module import name` 使用重载式 import，语义上等价于 append。

如果你还没有看过多文件示例，可以先阅读 [模块和入口](/learn/advanced/modules)。那里介绍了 `.cy` 文件如何作为模块被导入。

```cy
@overload
from overload_import_a import imported_score

@overload
from overload_import_b import imported_score

@overload
def imported_score(value: bool) -> int64:
    return 70
```

右侧示例的辅助模块 `overload_import_a.cy` 和 `overload_import_b.cy` 分别提供 `str` 与 `float64` 版本的 `imported_score`。主文件用两个 `@overload from ... import ...` 把它们合并到同一个本地候选集合中，然后再用本地 `@overload def imported_score(value: bool)` 追加一个 `bool` 候选。

`@overload from module import *` 也属于重载式 import，但只会选择被导入模块中的 public 函数候选；非函数声明不会进入合并集合。

需要注意的是，`@overload import module` 和 `@overload import module as alias` 当前是非法的。namespace import 不会创建裸名函数绑定，因此没有可追加的本地 overload set。

import 和本地函数定义的源码顺序会影响最终候选集合。入口函数 `main()` 仍然应放在模块最后，避免在入口之后继续追加声明。
