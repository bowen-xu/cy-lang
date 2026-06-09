---
title: 模块和入口
summary: 理解 __name__、显式 main() 和顶层执行语句之间的关系。
guideSection: 模块和入口
code: advanced/modules.cy
concepts:
  - 入口模块的 __name__ 是 "__main__"。
  - import 必须位于顶层声明区域。
  - 显式 main() 和顶层可执行语句不能混用。
---

## 文件就是模块

Cy 的模块系统按文件组织代码。`import math` 会查找 `math.cy` 或 `math/__init__.cy`，`from utils.string_utils import name` 会查找对应的子模块文件。

学习页右侧当前一次只运行一个 `.cy` 文件，所以这里先演示单文件入口规则；多文件 import 更适合在本地项目目录中练习。

## __name__

入口模块会注入：

```python
__name__ = "__main__"
```

被其它模块导入时，`__name__` 会是该模块自己的 dotted module name。右侧示例在 `main()` 中判断当前文件是否作为入口运行；如果条件成立，就返回 `42`。

## main 和顶层执行语句

Cy 支持显式 `def main() -> int64`，也支持在顶层声明之后直接写可执行语句。当前规则是二选一：显式 `main` 和顶层可执行语句不能混用。右侧示例选择显式 `main`，因为学习页每次运行单个文件，这种形态最稳定。

顶层 import、class、function、protocol、const 和 module global 声明必须出现在第一条顶层可执行语句之前。这个限制让模块初始化顺序更明确，也让编译器能更稳定地构建入口函数。
