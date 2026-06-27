# Refactor Spec

Last updated: 2026-06-27

## Scope

- `lljit` native C ABI implementation and Cy native IR producer integration.
- Cy codegen/provider boundary changes needed to complete the LLJIT migration.

## Requirements

- Keep the native C ABI narrow and split implementation by feature area.
- Prefer metadata propagation at the `lljit` native/provider boundary over repeated feature-emitter workarounds.
- Preserve externally observable Cy behavior unless a change is explicitly required by the LLJIT design.
- Add focused tests for native producer compatibility and keep integration failures classified.

## Non-Goals

- Do not build a general-purpose Python clone of LLVM IRBuilder.
- Do not reintroduce `llvmlite.binding`, MCJIT, external compiler/linker fallbacks, or broad `llvmlite.ir` production usage.

## Notes

- Active design: `lljit/.codex/cy-lang-lljit-design.md`.
- Active producer plan: `lljit/.codex/plans/cy-native-ir-producer-plan.md`.
