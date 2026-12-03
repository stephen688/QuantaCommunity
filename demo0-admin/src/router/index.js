import { createRouter, createWebHistory } from 'vue-router'
import { ElMessage } from 'element-plus'
import { useUserStore } from '../stores/user'
import { authApi } from '../api/auth'
import { ADMIN_PAGE_ACCESS, canAccessAdminPage, hasManagementRole } from '../utils/admin-access'
import { loadAdminSecurityContext, resolveAdminRedirect } from '../utils/admin-session'

const router = createRouter({
  history: createWebHistory(import.meta.env.BASE_URL),
  routes: [
    {
      path: '/login',
      name: 'Login',
      component: () => import('../views/login/Login.vue'),
      meta: { public: true },
    },
    {
      path: '/session-unavailable',
      name: 'SessionUnavailable',
      component: () => import('../views/error/SessionUnavailable.vue'),
      meta: { public: true, title: '权限读取失败' },
    },
    {
      path: '/403',
      name: 'Forbidden',
      component: () => import('../views/error/Forbidden.vue'),
      meta: { public: true, title: '无权限访问' },
    },
    {
      path: '/',
      component: () => import('../layouts/DefaultLayout.vue'),
      children: [
        { path: '', redirect: '/dashboard' },
        {
          path: 'dashboard',
          name: 'Dashboard',
          meta: { title: '控制台' },
          component: () => import('../views/dashboard/Dashboard.vue'),
        },
        {
          path: 'user',
          name: 'UserList',
          meta: { title: '用户管理', ...ADMIN_PAGE_ACCESS['user'] },
          component: () => import('../views/user/UserList.vue'),
        },
        {
          path: 'content',
          name: 'ContentList',
          meta: { title: '帖子管理', ...ADMIN_PAGE_ACCESS['content'] },
          component: () => import('../views/content/ContentList.vue'),
        },
        {
          path: 'content/report',
          redirect: '/report',
        },
        {
          path: 'report',
          name: 'ReportManage',
          meta: { title: '举报管理', ...ADMIN_PAGE_ACCESS['report'] },
          component: () => import('../views/report/ReportManage.vue'),
        },
        {
          path: 'knowledge',
          name: 'PolicyDocList',
          meta: { title: '政策知识库', ...ADMIN_PAGE_ACCESS['knowledge'] },
          component: () => import('../views/knowledge/PolicyDocList.vue'),
        },
        {
          path: 'answer',
          name: 'AnswerList',
          meta: { title: '回答管理', ...ADMIN_PAGE_ACCESS['answer'] },
          component: () => import('../views/answer/AnswerList.vue'),
        },
        {
          path: 'comment',
          name: 'CommentList',
          meta: { title: '评论管理', ...ADMIN_PAGE_ACCESS['comment'] },
          component: () => import('../views/comment/CommentList.vue'),
        },
        {
          path: 'identity',
          name: 'IdentityList',
          meta: { title: '身份认证', ...ADMIN_PAGE_ACCESS['identity'] },
          component: () => import('../views/identity/IdentityList.vue'),
        },
        {
          path: 'events',
          name: 'EventCenter',
          meta: { title: '事件中心', ...ADMIN_PAGE_ACCESS['events'] },
          component: () => import('../views/event/EventCenter.vue'),
        },
        {
          path: 'audit-logs',
          name: 'AuditLogList',
          meta: { title: '审计日志', ...ADMIN_PAGE_ACCESS['audit-logs'] },
          component: () => import('../views/audit/AuditLogList.vue'),
        },
      ],
    },
  ],
})

async function loadSecurityContext(userStore) {
  return loadAdminSecurityContext({ api: authApi, store: userStore })
}

router.beforeEach(async (to) => {
  const userStore = useUserStore()

  if (to.meta.public) {
    if (to.name === 'Login' && userStore.token) {
      return { path: resolveAdminRedirect(to.query.redirect) }
    }
    return true
  }

  if (!userStore.token) {
    return { name: 'Login', query: { redirect: to.fullPath } }
  }

  const token = userStore.token
  try {
    await loadSecurityContext(userStore)
  } catch {
    if (userStore.token !== token) return false
    return { name: 'SessionUnavailable', query: { redirect: to.fullPath } }
  }
  // 旧导航等待权限期间已重新登录时，取消旧导航，不能清理新会话。
  if (userStore.token && userStore.token !== token) return false

  if (!userStore.token) {
    return { name: 'Login', query: { redirect: to.fullPath } }
  }

  if (!hasManagementRole(userStore)) {
    ElMessage.warning('当前账号无管理权限')
    userStore.clearSession()
    return { name: 'Login' }
  }

  if (!canAccessAdminPage(userStore, to.meta)) {
    return { name: 'Forbidden' }
  }

  return true
})

export default router
