import { createRouter, createWebHistory } from 'vue-router'
import ImportView from './views/ImportView.vue'
import OverviewView from './views/OverviewView.vue'
import PlanView from './views/PlanView.vue'
import ChatView from './views/ChatView.vue'
import ChangesView from './views/ChangesView.vue'

export default createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/', redirect: '/import' },
    { path: '/import', component: ImportView, meta: { title: '导入' } },
    { path: '/overview', component: OverviewView, meta: { title: '学业总览' } },
    { path: '/plan', component: PlanView, meta: { title: '四年规划' } },
    { path: '/chat', component: ChatView, meta: { title: '对话助手' } },
    { path: '/changes', component: ChangesView, meta: { title: '变更记录' } },
  ],
})
