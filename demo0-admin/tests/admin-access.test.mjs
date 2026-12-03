import test from 'node:test'
import assert from 'node:assert/strict'
import { ADMIN_PAGE_ACCESS, canAccessAdminPage, canUseAdminAuthority, hasManagementRole, canSendAdminRequest } from '../src/utils/admin-access.js'

const contentAuditor = {
  roles: ['CONTENT_AUDITOR'],
  authorities: ['CONTENT_READ_ADMIN', 'CONTENT_AUDIT'],
}

const operationsAdmin = {
  roles: ['OPERATIONS_ADMIN'],
  authorities: ['USER_READ_ADMIN', 'USER_BAN', 'IDENTITY_AUDIT', 'EVENT_READ'],
}

const superAdmin = {
  roles: ['SUPER_ADMIN'],
  authorities: [
    'CONTENT_READ_ADMIN',
    'CONTENT_AUDIT',
    'CONTENT_DELETE',
    'IDENTITY_AUDIT',
    'USER_READ_ADMIN',
    'USER_BAN',
    'EVENT_READ',
    'EVENT_REPLAY',
    'AUDIT_LOG_READ',
    'ROLE_MANAGE',
  ],
}

const ordinaryUser = { roles: ['USER'], authorities: [] }

test('content auditor can read reports and audit them, while ordinary users cannot enter reports', () => {
  assert.equal(canAccessAdminPage(contentAuditor, { authority: 'CONTENT_READ_ADMIN' }), true)
  assert.equal(canUseAdminAuthority(contentAuditor, 'CONTENT_AUDIT'), true)
  assert.equal(canAccessAdminPage(ordinaryUser, { authority: 'CONTENT_READ_ADMIN' }), false)
  assert.equal(canUseAdminAuthority(ordinaryUser, 'CONTENT_AUDIT'), false)
})

test('operations admin can read events but cannot replay dead events', () => {
  assert.equal(canAccessAdminPage(operationsAdmin, { authority: 'EVENT_READ' }), true)
  assert.equal(canUseAdminAuthority(operationsAdmin, 'EVENT_REPLAY'), false)
  assert.equal(canAccessAdminPage(operationsAdmin, { authority: 'EVENT_REPLAY' }), false)
})

test('super admin can read and replay events but does not gain operations-only knowledge access', () => {
  assert.equal(canAccessAdminPage(superAdmin, { authority: 'EVENT_READ' }), true)
  assert.equal(canUseAdminAuthority(superAdmin, 'EVENT_REPLAY'), true)
  assert.equal(canAccessAdminPage(superAdmin, { roles: ['OPERATIONS_ADMIN'] }), false)
})

test('route role metadata accepts any matching role and rejects malformed or missing contexts', () => {
  assert.equal(canAccessAdminPage(operationsAdmin, { roles: ['CONTENT_AUDITOR', 'OPERATIONS_ADMIN'] }), true)
  assert.equal(canAccessAdminPage({ roles: ['USER'], authorities: [] }, { roles: ['CONTENT_AUDITOR', 'OPERATIONS_ADMIN'] }), false)
  assert.equal(canAccessAdminPage({}, { roles: ['OPERATIONS_ADMIN'] }), false)
  assert.equal(canAccessAdminPage(operationsAdmin, {}), true)
})

test('ordinary user role is not enough to enter the management shell', () => {
  assert.equal(hasManagementRole(contentAuditor), true)
  assert.equal(hasManagementRole(operationsAdmin), true)
  assert.equal(hasManagementRole(superAdmin), true)
  assert.equal(hasManagementRole(ordinaryUser), false)
})

test('user page uses read permission independently of ban and role management', () => {
  const readOnlyUserAdmin = { authorities: ['USER_READ_ADMIN'] }
  assert.equal(canAccessAdminPage(readOnlyUserAdmin, ADMIN_PAGE_ACCESS.user), true)
  assert.equal(canUseAdminAuthority(readOnlyUserAdmin, 'USER_BAN'), false)
  assert.equal(canUseAdminAuthority(readOnlyUserAdmin, 'ROLE_MANAGE'), false)
  assert.equal(canAccessAdminPage(contentAuditor, ADMIN_PAGE_ACCESS.user), false)
  assert.equal(canAccessAdminPage(operationsAdmin, ADMIN_PAGE_ACCESS.knowledge), true)
  assert.equal(canAccessAdminPage(superAdmin, ADMIN_PAGE_ACCESS.knowledge), false)
})

test('queries and actions independently require loaded backend permissions before sending', () => {
  const ops = { ...operationsAdmin, securityLoaded: true }
  assert.equal(canSendAdminRequest(ops, { url: '/admin/events/inbox/page', method: 'get' }), true)
  assert.equal(canSendAdminRequest(ops, { url: '/admin/events/inbox/consumer/event/replay', method: 'post' }), false)
  assert.equal(canSendAdminRequest(ops, { url: '/admin/content/page', method: 'get' }), false)
  assert.equal(canSendAdminRequest(ops, { url: '/admin/roles/user/1', method: 'get' }), true)
  assert.equal(canSendAdminRequest(ops, { url: '/admin/roles/1/CONTENT_AUDITOR', method: 'post' }), false)
  assert.equal(canSendAdminRequest({ ...ops, securityLoaded: false }, { url: '/admin/user/page', method: 'get' }), false)
  assert.equal(canSendAdminRequest({}, { url: '/admin/auth/login', method: 'post' }), true)
  assert.equal(canSendAdminRequest({}, { url: '/user/security-context', method: 'get' }), true)
})

test('report deletion additionally requires delete permission and policy requests require operations role', () => {
  const auditor = { ...contentAuditor, securityLoaded: true }
  const admin = { ...superAdmin, securityLoaded: true }
  for (const target of ['content', 'comment']) {
    const config = { url: `/admin/${target}/report/handle`, method: 'post', data: { handleResult: 4 } }
    assert.equal(canSendAdminRequest(auditor, config), true)
    for (const handleResult of [1, 3, '1', '3']) {
      assert.equal(canSendAdminRequest(auditor, { ...config, data: { handleResult } }), false)
      assert.equal(canSendAdminRequest(admin, { ...config, data: { handleResult } }), true)
    }
  }
  assert.equal(canSendAdminRequest(admin, { url: '/admin/knowledge/policy-docs/page', method: 'get' }), false)
  assert.equal(canSendAdminRequest({ ...operationsAdmin, securityLoaded: true }, { url: '/admin/knowledge/policy-docs', method: 'post' }), true)
  assert.equal(canSendAdminRequest(auditor, { url: '/admin/moderation/latest/batch', method: 'post' }), true)
})
