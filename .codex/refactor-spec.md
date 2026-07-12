# Refactor Spec

Last updated: 2026-07-12

## Scope

- Repository-wide readability and maintainability improvements for handwritten
  compiler, TypeFlow, tooling, runtime, tests, and web source.
- `lljit` native C ABI implementation and Cy native IR producer integration.
- Cy codegen/provider boundary changes needed to complete the LLJIT migration.
- Generated files, build outputs, caches, and the `lljit` submodule contents are
  excluded unless a task explicitly includes them.

## Requirements

- Preserve externally observable behavior, public APIs, ABI, file formats, and
  CLI contracts unless a change is explicitly requested.
- Model state, lifecycle, identity, and polymorphism with cohesive objects;
  prefer composition over adding more inheritance.
- Extract stateless transformations, predicates, and calculations into private
  pure functions with explicit inputs and outputs.
- Use Strategy, Factory, Adapter, or Facade only when the pattern removes real
  duplication, stabilizes a boundary, or isolates change.
- Explain non-obvious reasons, invariants, ownership, and ABI constraints with
  concise Chinese comments. Use Chinese step-level comments only for genuinely
  ordered multi-stage workflows.
- Keep unrelated structural and formatting changes in separate reviewable
  commits. Several high-confidence, behavior-preserving edits may be completed
  before one consolidated audit and verification pass.
- Keep handwritten production modules at roughly 500 lines or fewer. A cohesive
  module may exceed that target slightly when splitting would obscure one stable
  responsibility, but multi-thousand-line modules must be decomposed by reason
  to change rather than merely renamed or moved.
- Keep the native C ABI narrow and split implementation by feature area.
- Prefer metadata propagation at the `lljit` native/provider boundary over repeated feature-emitter workarounds.
- Add focused tests for native producer compatibility and keep integration failures classified.

## Non-Goals

- Do not introduce patterns, empty interfaces, service locators, global mutable
  state, or broad dependency injection merely to make the code look abstract.
- Do not rewrite working subsystems into a new architecture without incremental
  behavior evidence.
- Do not build a general-purpose Python clone of LLVM IRBuilder.
- Do not reintroduce `llvmlite.binding`, MCJIT, external compiler/linker fallbacks, or broad `llvmlite.ir` production usage.

## Notes

- Repository collaboration rules live in `AGENTS.md`; Python-specific rules
  live in `.codex/python-coding-standard.md`.
- Active design: `lljit/.codex/cy-lang-lljit-design.md`.
- Active producer plan: `lljit/.codex/plans/cy-native-ir-producer-plan.md`.
