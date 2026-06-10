---
title: 模块和入口
summary: 理解 __name__、显式 main() 和顶层执行语句之间的关系。
guideSection: 模块和入口
code: advanced/modules.cy
files:
  - advanced/math_utils.cy
concepts:
  - 入口模块的 __name__ 是 "__main__"。
  - import 必须位于顶层声明区域。
  - 显式 main() 和顶层可执行语句不能混用。
---

## 文件就是模块

Cy 的模块系统按文件组织代码。`import math` 会查找 `math.cy` 或 `math/__init__.cy`，`from utils.string_utils import name` 会查找对应的子模块文件。

这一节的示例包含两个文件：入口文件 `modules.cy` 和辅助模块 `math_utils.cy`。运行入口文件时，学习页会把当前示例的所有文件一起提交给后端，因此你可以直接修改模块文件并观察 import 后的运行结果。

本节只介绍普通 import。`@overload from module import name` 这种把导入函数追加到同名候选集合的写法，放在 [函数重载和重写](/learn/language/overload-resolution) 中说明。

## __name__

入口模块会注入：

```cy
__name__ = "__main__"
```

被其它模块导入时，`__name__` 会是该模块自己的 dotted module name。右侧示例从 `math_utils` 导入 `twice`，入口文件仍然通过 `main()` 明确返回退出码。

## main 和顶层执行语句

Cy 支持显式 `def main() -> int64`，也支持在顶层声明之后直接写可执行语句。当前规则是二选一：显式 `main` 和顶层可执行语句不能混用。右侧示例选择显式 `main`，因为这种形态最适合作为可运行入口。

顶层 import、class、function、protocol、const 和 module global 声明必须出现在第一条顶层可执行语句之前。这个限制让模块初始化顺序更明确，也让编译器能更稳定地构建入口函数。
