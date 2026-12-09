<template>
  <div class="app-shell">
    <header class="app-shell__header">
      <RouterLink class="app-shell__brand" to="/">
        <img class="app-shell__logo" src="/logo/cy-lang-logo.ico" alt="" aria-hidden="true" />
        <span>
          <strong>Cy Programming Language</strong>
          <small>Python-styled syntax · C++-styled semantics</small>
        </span>
      </RouterLink>

      <nav class="app-shell__nav" aria-label="主导航">
        <RouterLink to="/">概览</RouterLink>
        <RouterLink to="/learn">学习</RouterLink>
        <RouterLink to="/examples">示例</RouterLink>
        <RouterLink to="/docs">文档</RouterLink>
        <RouterLink to="/compiler-guide">实现导览</RouterLink>
        <RouterLink to="/profiler">Profiler</RouterLink>
        <a href="https://github.com/bowen-xu/cy-lang" target="_blank" rel="noreferrer">GitHub</a>
      </nav>
    </header>

    <main class="app-shell__main">
      <RouterView />
    </main>
  </div>
</template>

<script setup lang="ts">
import { RouterLink, RouterView } from 'vue-router';
</script>

<style scoped>
.app-shell {
  min-height: 100vh;
}

.app-shell__header {
  position: sticky;
  z-index: 20;
  top: 0;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  min-height: 72px;
  padding: 0 max(20px, calc((100vw - 1180px) / 2));
  border-bottom: 1px solid var(--cy-line-soft);
  background: rgba(8, 13, 18, 0.86);
  backdrop-filter: blur(18px);
}

.app-shell__brand {
  display: flex;
  align-items: center;
  gap: 12px;
  min-width: 260px;
}

.app-shell__logo {
  width: 42px;
  height: 42px;
  border-radius: 8px;
  object-fit: contain;
}

.app-shell__brand strong,
.app-shell__brand small {
  display: block;
}

.app-shell__brand small {
  margin-top: 2px;
  color: var(--cy-subtle);
  font-size: 12px;
}

.app-shell__nav {
  display: flex;
  align-items: center;
  gap: 4px;
}

.app-shell__nav a {
  padding: 9px 12px;
  color: var(--cy-muted);
  border-radius: 6px;
  font-size: 14px;
  font-weight: 700;
}

.app-shell__nav a:hover,
.app-shell__nav a.router-link-active {
  color: var(--cy-text);
  background: rgba(255, 255, 255, 0.06);
}

.app-shell__main {
  padding-bottom: 80px;
}

@media (max-width: 760px) {
  .app-shell__header {
    position: static;
    align-items: flex-start;
    flex-direction: column;
    padding-top: 14px;
    padding-bottom: 14px;
  }

  .app-shell__brand {
    min-width: 0;
  }

  .app-shell__nav {
    width: 100%;
    overflow-x: auto;
  }
}
</style>
