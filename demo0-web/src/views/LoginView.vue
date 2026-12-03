<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { authApi } from '@/api'
import { isBackendError } from '@/api/http'
import { useThemeStore } from '@/stores/theme'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'

const router = useRouter()
const route = useRoute()
const theme = useThemeStore()
const auth = useAuthStore()
const toast = useToastStore()
const canUseDevLogin = import.meta.env.DEV
const showDevPanel = ref(false)
const manualToken = ref('')
const devLoading = ref(false)

const challenge = ref<Awaited<ReturnType<typeof authApi.createWebLogin>>>()
const status = ref('')
const refreshing = ref(false)
const exchanging = ref(false)
const qrUnavailable = ref(false)
let generation = 0
let timer: ReturnType<typeof setTimeout> | undefined

function stopPolling() {
  generation += 1
  if (timer !== undefined) clearTimeout(timer)
  refreshing.value = false
}

function returnAfterLogin() {
  const target = route.query.redirect
  if (typeof target === 'string' && target.startsWith('/') && !target.startsWith('//')
      && !target.includes(String.fromCharCode(92))) {
    const destination = router.resolve(target)
    if (destination.name && destination.path !== '/login' && !destination.matched.some(record => record.redirect)) {
      return router.replace(destination.fullPath)
    }
  }
  return router.replace('/')
}

function expires() {
  challenge.value = undefined
  status.value = '登录码已过期，请刷新'
}

async function poll(sequence: number) {
  const current = challenge.value
  if (!current || sequence !== generation) return
  if (Date.now() >= Date.parse(current.expiresAt)) {
    expires()
    return
  }

  try {
    const result = await authApi.exchangeWebLogin(current.id, current.browserProof)
    if (sequence !== generation) return
    if (result.status === 'EXPIRED') {
      expires()
      return
    }
    if (result.status === 'SUCCEEDED' && result.user?.token) {
      exchanging.value = true
      status.value = '正在登录…'
      challenge.value = undefined
      try {
        await auth.loginWithManualToken(result.user.token, () => sequence === generation)
      } finally {
        exchanging.value = false
      }
      if (sequence === generation) await returnAfterLogin()
      return
    }
    status.value = '等待在微信小程序确认'
  } catch {
    if (sequence !== generation) return
    if (!challenge.value) {
      status.value = '登录未完成，请刷新二维码'
      return
    }
    status.value = '连接中断，正在重试…'
  }
  if (sequence === generation) timer = setTimeout(() => { void poll(sequence) }, 2000)
}

async function refreshQr() {
  stopPolling()
  const sequence = generation
  challenge.value = undefined
  refreshing.value = true
  status.value = '正在生成登录码…'
  try {
    const created = await authApi.createWebLogin()
    if (sequence !== generation) return
    challenge.value = created
    status.value = '用微信扫一扫，在小程序中确认'
    timer = setTimeout(() => { void poll(sequence) }, 2000)
  } catch (error) {
    if (sequence !== generation) return
    if (isBackendError(error) && error.code === 501) {
      qrUnavailable.value = true
      status.value = canUseDevLogin ? '本地扫码登录未启用，可使用开发快捷登录。' : '当前环境暂未开放扫码登录。'
    } else if (isBackendError(error) && (error.code === 401 || error.code === 429)) {
      status.value = error.message
    } else {
      status.value = '暂时无法生成登录码，请重试'
    }
  } finally {
    if (sequence === generation) refreshing.value = false
  }
}

async function handleDevLogin(code: 'test' | 'test2') {
  stopPolling()
  devLoading.value = true
  try {
    await auth.loginWithDevCode(code)
    await returnAfterLogin()
  } catch {
    toast.push('开发登录失败，请检查后端开关', 'error')
  } finally {
    devLoading.value = false
  }
}

async function handleManualToken() {
  if (!manualToken.value.trim()) return
  stopPolling()
  devLoading.value = true
  try {
    await auth.loginWithManualToken(manualToken.value)
    await returnAfterLogin()
  } catch {
    toast.push('Token 校验失败，请检查后重试', 'error')
  } finally {
    devLoading.value = false
  }
}

onMounted(refreshQr)
onBeforeUnmount(stopPolling)
</script>

<template>
  <div class="portal" :class="{ 'portal--dark': theme.mode === 'dark' }">
    <div class="portal__in">
      <header class="p-head">
        <RouterLink class="p-brand" to="/">
          <span class="p-brand__mark"><img src="/assets/quanta-mark-ref.png" alt="Quanta" /></span>
          <div class="p-brand__txt">
            <span class="p-brand__name">Quanta</span>
            <span class="p-brand__en">ALUMNI COMMUNITY</span>
          </div>
        </RouterLink>

        <div class="p-head__right">
          <RouterLink class="p-pill" to="/">游客逛社区 ›</RouterLink>
          <button
            class="icon-btn"
            type="button"
            :title="theme.mode === 'dark' ? '切换浅色' : '切换深色'"
            @click="theme.toggle"
          >
            <svg v-if="theme.mode === 'light'" class="i" viewBox="0 0 24 24">
              <path d="M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z" />
            </svg>
            <svg v-else class="i" viewBox="0 0 24 24">
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l1.41 1.41" />
            </svg>
          </button>
        </div>
      </header>

      <main class="p-stage">
        <section>
          <div class="hero-eyebrow">QUANTA 校友社区</div>
          <h1 class="hero-title">
            跨越二十届，<br />与同路人<span class="hero-title__em">同行。</span>
          </h1>
          <p class="hero-sub">Quanta 在校成员与历届校友的问答、复盘与日常交流空间。</p>

          <div class="pillar-strip">
            <div class="pillar">
              <div class="pillar__idx">01</div>
              <div class="pillar__t">专业问答</div>
              <div class="pillar__d">秋招复盘、工程排查与升学经验沉淀</div>
            </div>
            <div class="pillar">
              <div class="pillar__idx">02</div>
              <div class="pillar__t">校园生活</div>
              <div class="pillar__d">母校近况、返校见闻与城市校友约局</div>
            </div>
            <div class="pillar">
              <div class="pillar__idx">03</div>
              <div class="pillar__t">QuantaBot</div>
              <div class="pillar__d">站内讨论检索与评论区 @ 辅助补充</div>
            </div>
          </div>
        </section>

        <section class="dock" aria-label="微信扫码登录">
          <div class="dock__top">
            <h2 class="dock__title">扫码登录</h2>
            <span class="dock__tag">微信 / 小程序</span>
          </div>
          <p class="dock__sub">扫一扫直接进入 Quanta 校友社区</p>

          <div class="qr-plate" v-if="challenge">
            <img :src="challenge.qrImage" class="qr-image" alt="Quanta 社区微信登录小程序码" />
          </div>
          <p class="qr-line" role="status">{{ status }}</p>
          <button v-if="!qrUnavailable" type="button" class="btn-ghost"
            :disabled="refreshing || exchanging || devLoading" @click="refreshQr">刷新登录码</button>

          <p class="dock__note">
            手机确认后，网页将替换当前手机会话。
            <RouterLink to="/verify">认证说明</RouterLink>
            <button v-if="canUseDevLogin" class="dev-link" type="button" @click="showDevPanel = !showDevPanel">
              {{ showDevPanel ? '收起开发登录' : '开发快捷登录' }}
            </button>
          </p>

          <div v-if="canUseDevLogin && showDevPanel" class="dev-box">
            <div class="dev-box__btns">
              <button class="btn-cta" type="button" :disabled="devLoading || exchanging" @click="handleDevLogin('test')">
                已认证成员 (test)
              </button>
              <button class="btn-ghost" type="button" :disabled="devLoading || exchanging" @click="handleDevLogin('test2')">
                未认证成员 (test2)
              </button>
            </div>
            <div class="dev-box__token">
              <input
                v-model="manualToken"
                type="password"
                aria-label="开发登录 JWT"
                placeholder="或粘贴已有 JWT Token 回车登录"
                @keyup.enter="handleManualToken"
              />
              <button class="btn-ghost" type="button" @click="handleManualToken">载入</button>
            </div>
          </div>
        </section>
      </main>

      <footer class="p-foot">
        <div>© 2026 Quanta 校友社区</div>
        <div class="p-foot__links">
          <RouterLink to="/verify">校友认证</RouterLink>
          <a href="#" @click.prevent="toast.push('社区规范文档将于正式上线前补充')">社区规范</a>
          <span>因热爱相聚 · 跨届同行</span>
        </div>
      </footer>
    </div>
  </div>
</template>

<style scoped>
.portal {
  --portal-bg: #f6f5f2;
  --grid-line: rgba(20, 22, 26, 0.036);
  --glow-a: rgba(226, 87, 11, 0.11);
  --glow-b: rgba(226, 87, 11, 0.03);
  --hero-em: #e2570b;
  --dock-bg: rgba(255, 255, 255, 0.92);
  --dock-line: rgba(20, 22, 26, 0.09);
  --dock-shadow: 0 20px 48px -16px rgba(20, 22, 26, 0.08), 0 2px 6px rgba(20, 22, 26, 0.04);
  --pill-bg: rgba(255, 255, 255, 0.72);
  --pill-line: rgba(20, 22, 26, 0.11);
  --qr-border: #e5e7eb;
  --qr-ring: none;

  position: relative;
  min-height: 100vh;
  display: flex;
  flex-direction: column;
  background-color: var(--portal-bg);
  background-image:
    linear-gradient(var(--grid-line) 1px, transparent 1px),
    linear-gradient(90deg, var(--grid-line) 1px, transparent 1px);
  background-size: 48px 48px;
  background-position: center top;
}

.portal.portal--dark {
  --portal-bg: #131417;
  --grid-line: rgba(255, 255, 255, 0.028);
  --glow-a: rgba(255, 103, 0, 0.22);
  --glow-b: rgba(255, 103, 0, 0.05);
  --hero-em: #ff6b0a;
  --dock-bg: rgba(27, 29, 35, 0.84);
  --dock-line: rgba(255, 255, 255, 0.095);
  --dock-shadow: 0 28px 64px -18px rgba(0, 0, 0, 0.62), inset 0 1px 0 rgba(255, 255, 255, 0.08);
  --pill-bg: rgba(255, 255, 255, 0.03);
  --pill-line: rgba(255, 255, 255, 0.12);
  --qr-border: rgba(255, 255, 255, 0.12);
  --qr-ring: inset 0 0 0 1px rgba(255, 255, 255, 0.08);
}

.portal::before {
  content: "";
  position: fixed;
  top: -180px;
  right: -80px;
  width: 820px;
  height: 760px;
  border-radius: 50%;
  pointer-events: none;
  z-index: 0;
  background: radial-gradient(circle, var(--glow-a) 0%, var(--glow-b) 44%, transparent 72%);
}

.portal__in {
  position: relative;
  z-index: 1;
  width: 1200px;
  margin: 0 auto;
  padding: 0 24px;
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}

.p-head {
  height: 88px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-shrink: 0;
}
.p-brand {
  display: inline-flex;
  align-items: center;
  gap: 12px;
}
.p-brand__mark {
  width: 34px;
  height: 34px;
  border-radius: 8px;
  padding: var(--logo-pad);
  background: var(--logo-bg);
  border: 1px solid var(--logo-line);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.p-brand__mark img {
  width: 100%;
  height: 100%;
  border-radius: 6px;
  display: block;
}
.p-brand__txt {
  display: flex;
  flex-direction: column;
}
.p-brand__name {
  font-size: 16px;
  font-weight: 700;
  color: var(--ink);
  line-height: 1.2;
  letter-spacing: -0.02em;
}
.p-brand__en {
  font-size: 11px;
  color: var(--ink-3);
  letter-spacing: 0.12em;
  line-height: 1.25;
  margin-top: 2px;
  font-weight: 500;
}

.p-head__right {
  display: flex;
  align-items: center;
  gap: 12px;
}
.p-pill {
  height: 34px;
  padding: 0 16px;
  border-radius: 17px;
  background: var(--pill-bg);
  border: 1px solid var(--pill-line);
  color: var(--ink-2);
  font-size: 12px;
  letter-spacing: 0.04em;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  transition: border-color 0.15s ease, color 0.15s ease;
}
.p-pill:hover {
  border-color: var(--brand);
  color: var(--brand-text);
}

.p-stage {
  flex: 1;
  display: grid;
  grid-template-columns: 1.28fr 0.72fr;
  gap: 72px;
  align-items: center;
  padding: 20px 0 32px;
}

.hero-eyebrow {
  display: inline-flex;
  align-items: center;
  gap: 10px;
  font-size: 12px;
  font-weight: 600;
  color: var(--hero-em);
  letter-spacing: 0.12em;
}
.hero-eyebrow::before {
  content: "";
  width: 18px;
  height: 2px;
  background: var(--hero-em);
  border-radius: 1px;
}
.hero-title {
  margin-top: 20px;
  font-size: 52px;
  font-weight: 700;
  color: var(--ink);
  line-height: 1.18;
  letter-spacing: -0.025em;
}
.hero-title__em {
  color: var(--hero-em);
}
.hero-sub {
  margin-top: 24px;
  font-size: 16px;
  color: var(--ink-2);
  line-height: 1.75;
  max-width: 30em;
  text-wrap: pretty;
}

.pillar-strip {
  margin-top: 52px;
  padding-top: 24px;
  border-top: 1px solid var(--line);
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 28px;
}
.pillar + .pillar {
  padding-left: 24px;
  border-left: 1px solid var(--line);
}
.pillar__idx {
  font-size: 12px;
  font-weight: 600;
  color: var(--hero-em);
  letter-spacing: 0.08em;
  font-variant-numeric: tabular-nums;
}
.pillar__t {
  margin-top: 8px;
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.35;
}
.pillar__d {
  margin-top: 6px;
  font-size: 13px;
  color: var(--ink-3);
  line-height: 1.6;
}
.hero-meta {
  margin-top: 40px;
  font-size: 12px;
  color: var(--muted);
  letter-spacing: 0.03em;
  font-variant-numeric: tabular-nums;
}

.dock {
  width: 400px;
  justify-self: end;
  padding: 36px 36px 30px;
  border-radius: 16px;
  background: var(--dock-bg);
  border: 1px solid var(--dock-line);
  box-shadow: var(--dock-shadow);
  backdrop-filter: blur(18px);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
}
.dock__top {
  width: 100%;
  display: flex;
  align-items: baseline;
  justify-content: space-between;
}
.dock__title {
  font-size: 22px;
  font-weight: 600;
  color: var(--ink);
  letter-spacing: -0.02em;
}
.dock__tag {
  font-size: 12px;
  color: var(--ink-3);
  letter-spacing: 0.04em;
}
.dock__sub {
  width: 100%;
  text-align: left;
  margin-top: 6px;
  font-size: 13px;
  color: var(--ink-3);
}

.qr-plate {
  margin-top: 28px;
  width: 208px;
  height: 208px;
  padding: 12px;
  border-radius: 12px;
  background: #ffffff;
  border: 1px solid var(--qr-border);
  box-shadow: var(--qr-ring);
  display: flex;
  align-items: center;
  justify-content: center;
  position: relative;
  transition: transform 0.15s ease;
}
.qr-plate:hover {
  transform: translateY(-1px);
}
.qr-svg {
  width: 184px;
  height: 184px;
  display: block;
}
.qr-logo {
  position: absolute;
  width: 36px;
  height: 36px;
  border-radius: 8px;
  background: #ffffff;
  padding: 3px;
  box-shadow: 0 1px 4px rgba(0, 0, 0, 0.14);
}
.qr-logo img {
  width: 100%;
  height: 100%;
  border-radius: 5px;
  display: block;
}

.qr-line {
  margin-top: 20px;
  font-size: 13px;
  color: var(--ink-2);
  line-height: 1.5;
}
.qr-line button {
  color: var(--brand-text);
  font-weight: 500;
  font-size: 13px;
}

.agree-row {
  margin-top: 18px;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  font-size: 12px;
  color: var(--ink-3);
  cursor: pointer;
  user-select: none;
}
.chk {
  width: 14px;
  height: 14px;
  border-radius: 4px;
  flex-shrink: 0;
  background: var(--brand);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.chk--off {
  background: transparent;
  border: 1.5px solid var(--line-input);
}
.chk svg {
  width: 10px;
  height: 10px;
  stroke: currentColor;
  fill: none;
  stroke-width: 2.5;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.agree-row a {
  color: var(--ink-2);
}
.agree-row a:hover {
  color: var(--brand-text);
}

.dock__note {
  margin-top: 20px;
  padding-top: 16px;
  border-top: 1px solid var(--line);
  width: 100%;
  font-size: 12px;
  color: var(--ink-3);
  line-height: 1.6;
}
.dock__note a,
.dev-link {
  color: var(--ink-2);
  font-size: 12px;
  font-weight: 500;
  text-decoration: underline;
  text-underline-offset: 3px;
}
.dock__note a:hover,
.dev-link:hover {
  color: var(--brand-text);
}

.dev-box {
  margin-top: 14px;
  padding-top: 14px;
  border-top: 1px dashed var(--line);
  width: 100%;
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.dev-box__btns {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 8px;
}
.dev-box__btns .btn-cta,
.dev-box__btns .btn-ghost {
  height: 32px;
  border-radius: 6px;
  font-size: 12px;
}
.dev-box__token {
  display: flex;
  gap: 6px;
}
.dev-box__token input {
  flex: 1;
  min-width: 0;
  height: 30px;
  padding: 0 10px;
  border-radius: 6px;
  background: var(--surface-soft);
  border: 1px solid var(--line-input);
  font-size: 12px;
  color: var(--ink);
  outline: none;
}

.p-foot {
  height: 64px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 12px;
  color: var(--muted);
  flex-shrink: 0;
}
.p-foot__links {
  display: flex;
  align-items: center;
  gap: 20px;
}
.p-foot__links a:hover {
  color: var(--ink-2);
}
.qr-image { width: 100%; height: 100%; object-fit: contain; }
</style>
