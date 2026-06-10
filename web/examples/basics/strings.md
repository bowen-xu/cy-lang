---
title: 字符串
summary: 理解 str 的 UTF-8 存储语义，以及字节、码点和 grapheme API 的区别。
guideSection: 字符串
code: basics/strings.cy
concepts:
  - str 是不可变 UTF-8 字符串值。
  - len(s) 返回字节长度，不是 Unicode 字符数量。
  - codepoint_len() 和 grapheme_len() 用于更明确的 Unicode 语义。
---

## str 是 UTF-8 值

Cy 的 `str` 是不可变 UTF-8 字节序列。`len(text)` 返回底层保存的字节长度，因此包含中文、emoji 或组合字符时，它不等同于“用户看到的字符数”。

右侧示例中的 `"Cy语言"` 同时包含 ASCII 和中文字符，适合观察不同长度 API 的区别。

## 选择正确的字符串 API

- `len(s)`：返回字节长度。
- `s.codepoint_len()`：返回 Unicode code point 数量。
- `s.grapheme_len()`：返回 grapheme cluster 数量。
- `s.byte_slice(start, stop)`：按字节范围取得字符串视图。

当前字符串不支持 `s[i]` 直接取字符。需要按字节、码点还是 grapheme 处理，应显式选择对应 API。
