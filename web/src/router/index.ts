import { createRouter, createWebHistory } from 'vue-router';

import DocsView from '@/views/DocsView.vue';
import ExamplesView from '@/views/ExamplesView.vue';
import HomeView from '@/views/HomeView.vue';
import LearnView from '@/views/LearnView.vue';
import ProfilerView from '@/views/ProfilerView.vue';

export const router = createRouter({
  history: createWebHistory(),
  routes: [
    {
      path: '/',
      name: 'home',
      component: HomeView
    },
    {
      path: '/learn/:exampleId(.*)?',
      name: 'learn',
      component: LearnView
    },
    {
      path: '/examples',
      name: 'examples',
      component: ExamplesView
    },
    {
      path: '/docs',
      name: 'docs',
      component: DocsView
    },
    {
      path: '/profiler/:runId?',
      name: 'profiler',
      component: ProfilerView
    }
  ],
  scrollBehavior(to, from) {
    if (to.name === 'learn' && from.name === 'learn') {
      return false;
    }

    return { top: 0 };
  }
});
