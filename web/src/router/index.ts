import { createRouter, createWebHistory } from 'vue-router';

// 页面按路由懒加载；首屏只加载 Home，其他重型编辑器/Profiler 代码按需进入。
const HomeView = () => import('@/views/HomeView.vue');
const LearnView = () => import('@/views/LearnView.vue');
const ExamplesView = () => import('@/views/ExamplesView.vue');
const DocsView = () => import('@/views/DocsView.vue');
const ProfilerView = () => import('@/views/ProfilerView.vue');
const CompilerGuideView = () => import('@/views/CompilerGuideView.vue');
const CompilerStageView = () => import('@/views/CompilerStageView.vue');

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', name: 'home', component: HomeView },
    { path: '/learn/:exampleId(.*)?', name: 'learn', component: LearnView },
    { path: '/examples', name: 'examples', component: ExamplesView },
    { path: '/docs', name: 'docs', component: DocsView },
    { path: '/compiler-guide', name: 'compiler-guide', component: CompilerGuideView },
    {
      path: '/compiler-guide/:stageId',
      name: 'compiler-stage',
      component: CompilerStageView
    },
    { path: '/profiler/:runId?', name: 'profiler', component: ProfilerView }
  ],
  scrollBehavior(to, from) {
    if (to.name === 'learn' && from.name === 'learn') {
      return false;
    }
    return { top: 0 };
  }
});
