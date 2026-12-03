import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { loadAdminView, deferred } from './helpers/admin-view.mjs'

async function loadTargetApi(request) {
  const key = `report-target-${Math.random()}`
  globalThis[key] = request
  const stub = `export default globalThis[${JSON.stringify(key)}]`
  const source = readFileSync(new URL('../src/api/publicRead.js', import.meta.url), 'utf8')
    .replace("from './request'", `from 'data:text/javascript;base64,${Buffer.from(stub).toString('base64')}'`)
  try { return (await import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`)).publicReadApi }
  finally { delete globalThis[key] }
}

test('report targets use protected direct ID reads instead of public details or scanning pages', async () => {
  const calls = []
  const api = await loadTargetApi({ get: async (url, config) => { calls.push({ url, config }); return { content: 'original' } } })
  await api.getContentDetail(31)
  assert.equal(calls[0].url, '/admin/content/detail/31')
  assert.equal(typeof api.getCommentDetail, 'function')
  await api.getCommentDetail(9)
  assert.equal(calls[1].url, '/admin/comment/detail/9')
  assert.equal(calls.length, 2)
})

test('post panels distinguish a missing target from a failed request and permit retry', async () => {
  for (const action of ['openDetail', 'openHandle']) {
    let result = null
    const view = await loadAdminView('report/PostReportSection.vue', {
      publicReadApi: { getContentDetail: async () => { if (result instanceof Error) throw result; return result } },
    })
    await view[action]({ id: 10, contentId: 31 })
    const error = action === 'openDetail' ? view.detailError : view.handleTargetError
    assert.ok(error, 'target reads must expose a distinct missing/error state')
    assert.match(error.value.message, /不存在/)
    assert.equal(error.value.canRetry, false)
    result = Object.assign(new Error('gateway failure'), { response: { status: 502 } })
    await view[action]({ id: 10, contentId: 31 })
    assert.match(error.value.message, /加载失败/)
    assert.equal(error.value.canRetry, true)
    result = { contentId: 31, content: 'soft-deleted original', isDeleted: 1 }
    await view[action]({ id: 10, contentId: 31 })
    assert.equal(error.value, null)
    assert.equal((action === 'openDetail' ? view.contentDetail : view.handleTargetDetail).value.isDeleted, 1)
  }
})

test('comment original appears before the post and survives a post failure in both panels', async () => {
  for (const action of ['openDetail', 'openHandle']) {
    const post = deferred()
    const view = await loadAdminView('report/CommentReportSection.vue', {
      publicReadApi: { getCommentDetail: async () => ({ commentId: 9, contentId: 31, content: 'comment original', isDeleted: 1 }), getContentDetail: () => post.promise },
    })
    const pending = view[action]({ id: 1, commentId: 9 })
    await Promise.resolve(); await Promise.resolve()
    const target = action === 'openDetail' ? view.commentDetail : view.handleTargetDetail
    const loading = action === 'openDetail' ? view.detailLoading : view.handleTargetLoading
    assert.equal(target.value?.content, 'comment original')
    assert.equal(loading.value, false)
    post.reject(Object.assign(new Error('timeout'), { response: { status: 504 } }))
    await pending
    assert.equal(target.value.content, 'comment original')
    assert.equal(target.value.postError.canRetry, true)
  }
})
