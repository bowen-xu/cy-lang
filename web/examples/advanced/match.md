---
title: 模式匹配
summary: 用 match/case 按字面量、类型和结构拆分值。
guideSection: 模式匹配
code: advanced/match.cy
concepts:
  - match subject 只求值一次。
  - case Type as name 可以匹配并绑定当前值。
  - tuple 和 class pattern 可以做结构化拆解。
---

## match 只求值一次

`match subject:` 会先求值一次 subject，然后按源码顺序尝试每个 `case`。第一个匹配的分支执行；如果没有匹配项，也没有 `case _`，整个 match 就不执行任何分支。

## 类型和绑定

`case int64 as number:` 表示“如果当前值是 `int64`，就把它绑定到名字 `number`”。绑定名只在当前 case body 中有效，不会泄漏到其它分支。

右侧的 `classify` 用这种方式拆开 `variant[int64, str]`。

## 结构化 pattern

Cy 的 pattern 不只匹配字面量和类型，也能拆 tuple 和 class：

```python
case (int64 as head, (int64 as left, int64 as right)):
```

这个分支要求 subject 是一个二元 tuple，第二个元素还是一个二元 tuple。`Point(x: 20, y as y)` 则按字段名匹配 class 对象。模式匹配适合把“判断形状”和“取出数据”写在同一个地方。
