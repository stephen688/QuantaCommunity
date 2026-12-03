import { createRouter, createWebHistory } from 'vue-router'

import HomeView from '@/views/HomeView.vue'
import QaView from '@/views/QaView.vue'
import LifeView from '@/views/LifeView.vue'
import TopicsView from '@/views/TopicsView.vue'
import HotView from '@/views/HotView.vue'
import LoginView from '@/views/LoginView.vue'

const DetailView = () => import('@/views/DetailView.vue')
const PublishView = () => import('@/views/PublishView.vue')
const SearchView = () => import('@/views/SearchView.vue')
const ProfileView = () => import('@/views/ProfileView.vue')
const NotificationsView = () => import('@/views/NotificationsView.vue')
const VerifyView = () => import('@/views/VerifyView.vue')

const router = createRouter({
  history: createWebHistory(),
  scrollBehavior(_to, _from, savedPosition) {
    if (savedPosition) return savedPosition
    return { top: 0 }
  },
  routes: [
    { path: '/', name: 'home', component: HomeView, meta: { title: '首页 · Quanta 校友社区' } },
    { path: '/qa', name: 'qa', component: QaView, meta: { title: '专业问答 · Quanta 校友社区' } },
    { path: '/life', name: 'life', component: LifeView, meta: { title: '校园生活 · Quanta 校友社区' } },
    { path: '/topics', name: 'topics', component: TopicsView, meta: { title: '话题广场 · Quanta 校友社区' } },
    { path: '/hot', name: 'hot', component: HotView, meta: { title: '校友热榜 · Quanta 校友社区' } },
    { path: '/login', name: 'login', component: LoginView, meta: { title: '扫码登录 · Quanta 校友社区' } },
    { path: '/post/:id', name: 'detail', component: DetailView, meta: { title: '内容详情 · Quanta 校友社区' } },
    { path: '/publish', name: 'publish', component: PublishView, meta: { title: '发布内容 · Quanta 校友社区' } },
    { path: '/search', name: 'search', component: SearchView, meta: { title: '搜索 · Quanta 校友社区' } },
    { path: '/profile', name: 'profile', component: ProfileView, meta: { title: '个人主页 · Quanta 校友社区' } },
    { path: '/user/:id', name: 'user', component: ProfileView, meta: { title: '校友主页 · Quanta 校友社区' } },
    { path: '/notifications', name: 'notifications', component: NotificationsView, meta: { title: '消息通知 · Quanta 校友社区' } },
    { path: '/verify', name: 'verify', component: VerifyView, meta: { title: '身份认证 · Quanta 校友社区' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.afterEach((to) => {
  if (to.meta?.title) {
    document.title = String(to.meta.title)
  }
})

export default router
