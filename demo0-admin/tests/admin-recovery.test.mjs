import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { loadAdminView, deferred } from './helpers/admin-view.mjs'
import * as session from '../src/utils/admin-session.js'

const pages = [
  ['content/ContentList.vue', 'contentApi'], ['answer/AnswerList.vue', 'answerApi'],
  ['comment/CommentList.vue', 'commentApi'], ['identity/IdentityList.vue', 'identityExamApi'],
  ['audit/AuditLogList.vue', 'auditLogApi'], ['user/UserList.vue', 'userApi'],
  ['knowledge/PolicyDocList.vue', 'policyDocApi'],
  ['report/PostReportSection.vue', 'contentApi'], ['report/CommentReportSection.vue', 'commentApi'],
]

test('lists keep the latest rows and ignore an older success or failure', async () => {
  for (const [page, api] of pages) {
    for (const fails of [false, true]) {
      const older = deferred(), newer = deferred()
      let call = 0
      const pageApi = { page: () => (++call === 1 ? older.promise : newer.promise), reportPage: () => (++call === 1 ? older.promise : newer.promise) }
      const view = await loadAdminView(page, { [api]: pageApi, moderationApi: { batchLatest: async () => ({}) } })
      const first = view.fetchList(), second = view.fetchList()
      newer.resolve({ records: [{ id: 'newer' }], total: 1 }); await second
      if (fails) older.reject(new Error('old failure')); else older.resolve({ records: [{ id: 'older' }], total: 2 })
      await first
      assert.equal(view.list.value[0]?.id, 'newer', `${page} must ignore old ${fails ? 'failure' : 'success'}`)
      assert.equal(view.total.value, 1)
      assert.equal(view.loadError.value, null)
    }
  }
})

test('identity detail ignores a closed earlier drawer request', async () => {
  const older = deferred(), newer = deferred()
  const view = await loadAdminView('identity/IdentityList.vue', { identityExamApi: { getById: id => id === 1 ? older.promise : newer.promise } })
  const first = view.openDetail({ authId: 1, userId: 11 })
  view.drawerVisible.value = false
  const second = view.openDetail({ authId: 2, userId: 22 })
  newer.resolve({ authId: 2, userId: 22 }); await second
  older.resolve({ authId: 1, userId: 11 }); await first
  assert.equal(view.detail.value.authId, 2)
  assert.equal(view.detail.value.userId, 22)
})

test('moderation results cannot overwrite the latest content list', async () => {
  const older = deferred(), newer = deferred()
  const view = await loadAdminView('content/ContentList.vue', {
    contentApi: { page: async () => ({ records: [{ contentId: 1 }], total: 1 }) },
    moderationApi: { batchLatest: (() => { let n = 0; return () => ++n === 1 ? older.promise : newer.promise })() },
  })
  const first = view.fetchList(); await Promise.resolve()
  const second = view.fetchList(); await Promise.resolve()
  newer.resolve({ latest: 'newer' }); await second
  older.resolve({ latest: 'older' }); await first
  assert.equal(view.moderationMap.value.latest, 'newer')
})

test('event failure clears old rows and never claims the overview is healthy', async () => {
  const failure = new Error('gateway unavailable')
  const view = await loadAdminView('event/EventCenter.vue', { eventApi: { overview: async () => { throw failure }, outboxPage: async () => { throw failure } } })
  view.outboxRows.value = [{ eventId: 'old' }]; view.outboxTotal.value = 1
  await view.loadOverview(); await view.loadOutbox()
  assert.deepEqual(view.outboxRows.value, [])
  assert.equal(view.outboxTotal.value, 0)
  assert.match(view.headerBadge.value, /失败|不可用/)
})

test('temporary security-context failures preserve the token while 401 clears it', async () => {
  const routerSource = readFileSync(new URL('../src/router/index.js', import.meta.url), 'utf8')
  const loaderSource = routerSource.slice(routerSource.indexOf('async function loadSecurityContext('), routerSource.indexOf('router.beforeEach('))
  for (const status of [undefined, 502, 401]) {
    const store = { token: 'synthetic-existing-token', securityLoaded: false, clearSession() { this.token = '' } }
    const api = { getSecurityContext: async () => { throw Object.assign(new Error('unavailable'), { response: status ? { status } : undefined }) } }
    const load = new Function('authApi', 'loadAdminSecurityContext', loaderSource + ';return loadSecurityContext')(api, session.loadAdminSecurityContext)
    if (status === 401) { await load(store); assert.equal(store.token, '') }
    else { await assert.rejects(load(store), /unavailable/); assert.equal(store.token, 'synthetic-existing-token') }
  }
})

test('invalid answer and comment post IDs show a warning without sending a query', async () => {
  for (const [page, api] of [['answer/AnswerList.vue', 'answerApi'], ['comment/CommentList.vue', 'commentApi']]) {
    let calls = 0; const warnings = []
    const view = await loadAdminView(page, { [api]: { page: async () => { calls++; return { records: [], total: 0 } } }, moderationApi: { batchLatest: async () => ({}) }, ElMessage: { warning: text => warnings.push(text) } })
    for (const input of ['abc', '0', '-1', '1.5', '1e2', '9007199254740992']) { view.query.contentId = input; await view.fetchList() }
    assert.equal(calls, 0, page)
    assert.equal(warnings.length, 6, page)
    view.query.contentId = '99'; await view.fetchList(); assert.equal(calls, 1)
  }
})
