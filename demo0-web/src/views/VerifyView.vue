<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import VerifiedTick from '@/components/common/VerifiedTick.vue'
import { authApi } from '@/api'
import type { UserAuthStatusVO, UserAuthVO } from '@/types/models'
import { useAuthStore } from '@/stores/auth'
import { useToastStore } from '@/stores/toast'

const DEPARTMENTS = ['后端开发部', '前端开发部', '产品部', '设计部', '算法与 AI 组', '运维与安全部']

const router = useRouter()
const auth = useAuthStore()
const toast = useToastStore()

/** 后端 /user/auth/status: -1-未认证 0-待审核 1-审核通过 2-审核驳回 */
const status = ref<UserAuthStatusVO>({ auditStatus: -1, auditRemark: '' })
const approvedDetail = ref<UserAuthVO | null>(null)
const submitting = ref(false)

const identityType = ref<1 | 2>(1)
const realName = ref('')
const schoolId = ref('')
const quantaBatch = ref('第 19 届')
const quantaDepartment = ref('后端开发部')

const currentStep = computed(() => {
  if (status.value.auditStatus === 1) return 3
  if (status.value.auditStatus === 0) return 2
  return 1
})

const statusBadge = computed(() => {
  if (status.value.auditStatus === 1) return { cls: 'badge-ok', text: '校友认证已通过' }
  if (status.value.auditStatus === 0) return { cls: 'badge-wait', text: '人工审核中' }
  if (status.value.auditStatus === 2) return { cls: 'badge-wait', text: '审核未通过 · 请修改重提' }
  return { cls: 'badge-wait', text: '未认证 · 待提交' }
})

function maskSchoolId(id: string) {
  if (!id || id.length < 6) return id || '—'
  return `${id.slice(0, 4)}****${id.slice(-3)}`
}

async function loadStatus() {
  if (!auth.isLoggedIn || auth.user?.isDemoSession) {
    status.value = { auditStatus: -1 }
    return
  }
  try {
    const res = await authApi.getAuthStatus()
    status.value = res
    if (res.auditStatus === 1) {
      try {
        approvedDetail.value = await authApi.getAuthDetail()
      } catch {
        /* ignore */
      }
    }
  } catch {
    status.value = { auditStatus: -1 }
  }
}

async function handleSubmit() {
  if (!realName.value.trim() || !schoolId.value.trim() || !quantaBatch.value.trim() || !quantaDepartment.value) {
    toast.push('请完整填写姓名、学号、届数与所属部门', 'error')
    return
  }
  if (!auth.isLoggedIn) {
    toast.push('请先登录后再提交校友身份认证', 'error')
    router.push('/login')
    return
  }

  submitting.value = true
  try {
    await authApi.submitAuth({
      identityType: identityType.value,
      realName: realName.value.trim(),
      schoolId: schoolId.value.trim(),
      quantaBatch: quantaBatch.value.trim(),
      quantaDepartment: quantaDepartment.value,
    })
    status.value = { auditStatus: 0, auditRemark: '' }
    toast.push('认证申请已提交，管理员通常会在 24 小时内完成审核', 'success')
  } catch (err) {
    if (auth.user?.isDemoSession) {
      status.value = { auditStatus: 0, auditRemark: '' }
      toast.push('认证申请已提交（演示态进入审核中）', 'success')
    } else {
      toast.push(err instanceof Error ? err.message : '提交失败，请稍后重试', 'error')
    }
  } finally {
    submitting.value = false
  }
}

onMounted(loadStatus)
</script>

<template>
  <AppShell>
    <template #default>
      <!-- 1. 三步认证流程条 -->
      <section class="card steps-card">
        <div class="step-item" :class="{ 'step-item--on': currentStep >= 1 }">
          <span class="step-num">1</span>
          <div>
            <div class="step-title">填写成员信息</div>
            <div class="step-sub">选择身份并核对届别与部门</div>
          </div>
        </div>
        <div class="step-item" :class="{ 'step-item--on': currentStep >= 2 }">
          <span class="step-num">2</span>
          <div>
            <div class="step-title">管理员人工核验</div>
            <div class="step-sub">通常 24 小时内完成审核</div>
          </div>
        </div>
        <div class="step-item" :class="{ 'step-item--on': currentStep >= 3 }">
          <span class="step-num">3</span>
          <div>
            <div class="step-title">解锁全部社区权限</div>
            <div class="step-sub">开放发帖、问答与认证标识</div>
          </div>
        </div>
      </section>

      <!-- 2A. 审核已通过态 -->
      <section v-if="status.auditStatus === 1" class="card">
        <div class="auth-hd">
          <h1>校友与成员身份认证</h1>
          <span :class="statusBadge.cls">{{ statusBadge.text }}</span>
        </div>
        <div class="state-box">
          <div class="state-box__title">
            <VerifiedTick />
            <span>你的 Quanta 成员身份已通过核验</span>
          </div>
          <p class="state-box__desc">
            当前账号已拥有完整发帖、专业问答、评论与 @QuantaBot 权限，个人主页及帖子作者区已展示绿色认证标识。
          </p>
          <div v-if="approvedDetail" class="cred-grid">
            <div><span>身份类型</span><b>{{ approvedDetail.identityType === 2 ? '历届校友' : '在校成员' }}</b></div>
            <div><span>真实姓名</span><b>{{ approvedDetail.realName }}</b></div>
            <div><span>学号 / 编号</span><b>{{ maskSchoolId(approvedDetail.schoolId) }}</b></div>
            <div><span>部门与届数</span><b>{{ approvedDetail.quantaDepartment }} · {{ approvedDetail.quantaBatch }}</b></div>
          </div>
          <div class="state-box__actions">
            <RouterLink class="btn-cta" to="/publish">去发一篇问答 / 动态</RouterLink>
            <RouterLink class="btn-ghost" to="/profile">返回个人主页</RouterLink>
          </div>
        </div>
      </section>

      <!-- 2B. 审核中态 -->
      <section v-else-if="status.auditStatus === 0" class="card">
        <div class="auth-hd">
          <h1>校友与成员身份认证</h1>
          <span :class="statusBadge.cls">{{ statusBadge.text }}</span>
        </div>
        <div class="state-box">
          <div class="state-box__title">认证资料已提交，正在等待管理员核验</div>
          <p class="state-box__desc">
            我们通常会在 24 小时内比对 Quanta 成员名册完成审核，结果将第一时间推送至你的「消息通知」。
          </p>
          <div class="state-box__actions">
            <RouterLink class="btn-cta" to="/">先逛逛社区</RouterLink>
            <RouterLink class="btn-ghost" to="/notifications">查看消息通知</RouterLink>
          </div>
        </div>
      </section>

      <!-- 2C. 未认证 / 被驳回重提表单（精确对应 UserAuthDTO 5 个字段） -->
      <section v-else class="card">
        <div class="auth-hd">
          <h1>校友与成员身份认证</h1>
          <span :class="statusBadge.cls">{{ statusBadge.text }}</span>
        </div>

        <div class="auth-form">
          <div v-if="status.auditStatus === 2" class="reject-bar">
            <b>上次审核未通过原因：</b>{{ status.auditRemark || '提交的信息与成员名册不一致，请核对后重新提交。' }}
          </div>

          <div>
            <div class="sec-lbl">身份类型<span>请选择与当前状态一致的选项</span></div>
            <div class="role-grid">
              <button
                class="role-opt"
                :class="{ 'role-opt--on': identityType === 1 }"
                type="button"
                @click="identityType = 1"
              >
                <span class="role-radio"></span>
                <div>
                  <div class="role-opt__t">在校成员</div>
                  <div class="role-opt__s">目前在校就读的 Quanta 中心成员</div>
                </div>
              </button>
              <button
                class="role-opt"
                :class="{ 'role-opt--on': identityType === 2 }"
                type="button"
                @click="identityType = 2"
              >
                <span class="role-radio"></span>
                <div>
                  <div class="role-opt__t">历届校友</div>
                  <div class="role-opt__s">已毕业或在深造/工作的往届 Quanta 校友</div>
                </div>
              </button>
            </div>
          </div>

          <div class="field-grid">
            <div>
              <label class="sec-lbl" for="v-name">真实姓名</label>
              <input
                id="v-name"
                v-model="realName"
                class="field-box"
                type="text"
                placeholder="例如：陈可欣"
              />
              <div class="field-hint">用于与成员名册核验，不强制公开为社区昵称</div>
            </div>
            <div>
              <label class="sec-lbl" for="v-sid">学号</label>
              <input
                id="v-sid"
                v-model="schoolId"
                class="field-box"
                type="text"
                placeholder="例如：20231009184"
              />
              <div class="field-hint">仅后台核验使用，对外个人主页绝不展示</div>
            </div>
            <div style="grid-column: 1 / -1">
              <label class="sec-lbl" for="v-batch">Quanta 届数</label>
              <input
                id="v-batch"
                v-model="quantaBatch"
                class="field-box"
                type="text"
                placeholder="例如：第 19 届"
              />
            </div>
          </div>

          <div>
            <div class="sec-lbl">所属部门<span>选择你在 Quanta 所在或曾加入的部门</span></div>
            <div class="dept-chips">
              <button
                v-for="dept in DEPARTMENTS"
                :key="dept"
                class="dept-chip"
                :class="{ 'dept-chip--on': quantaDepartment === dept }"
                type="button"
                @click="quantaDepartment = dept"
              >
                {{ dept }}
              </button>
            </div>
          </div>
        </div>

        <div class="auth-foot">
          <div class="auth-privacy">
            <svg class="i" viewBox="0 0 24 24">
              <rect x="3" y="11" width="18" height="11" rx="2" />
              <path d="M7 11V7a5 5 0 0 1 10 0v4" />
            </svg>
            <span>认证资料加密存储，仅管理员审核可见；如审核未通过可随时修改重提</span>
          </div>
          <button class="btn-cta" type="button" :disabled="submitting" @click="handleSubmit">
            {{ submitting ? '提交中…' : '提交认证申请' }}
          </button>
        </div>
      </section>
    </template>

    <template #aside>
      <div class="card side">
        <div class="side__hd"><h4>认证后解锁权益</h4></div>
        <ul class="perk-list">
          <li>
            <VerifiedTick />
            <span>获得站内绿色「已认证校友」标识，提升问答与交流可信度</span>
          </li>
          <li>
            <VerifiedTick />
            <span>解锁发布专业问答、校园生活随拍、城市约局与撰写回答权限</span>
          </li>
          <li>
            <VerifiedTick />
            <span>支持在评论区 @QuantaBot 触发站内资料检索与补充答疑</span>
          </li>
        </ul>
      </div>

      <div class="card side">
        <div class="side__hd"><h4>常见问题</h4></div>
        <div class="faq-list">
          <div>
            <div class="faq-q">审核一般需要多久？</div>
            <div class="faq-a">
              由管理员人工核对成员名册，通常 24 小时内完成，审核结果会第一时间通过消息通知推送给你。
            </div>
          </div>
          <div>
            <div class="faq-q">未认证前可以使用哪些功能？</div>
            <div class="faq-a">
              未认证用户可正常浏览首页、热榜、话题与搜索公开内容，通过认证后即可参与发帖与评论互动。
            </div>
          </div>
          <div>
            <div class="faq-q">信息填错或被驳回怎么办？</div>
            <div class="faq-a">系统会展示驳回原因，回到本页修改后重新提交即可，无需重新注册账号。</div>
          </div>
        </div>
      </div>
    </template>
  </AppShell>
</template>

<style scoped>
.steps-card {
  padding: 16px 24px;
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
}
.step-item {
  display: flex;
  align-items: center;
  gap: 10px;
}
.step-num {
  width: 24px;
  height: 24px;
  border-radius: 50%;
  flex-shrink: 0;
  background: var(--surface-soft);
  color: var(--ink-3);
  border: 1px solid var(--line);
  font-size: 12px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.step-item--on .step-num {
  background: var(--brand-soft);
  color: var(--brand-text);
  border-color: transparent;
}
.step-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.35;
}
.step-sub {
  font-size: 12px;
  color: var(--ink-3);
}

.auth-hd {
  padding: 16px 24px;
  border-bottom: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.auth-hd h1 {
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
}
.auth-form {
  padding: 20px 24px 22px;
  display: flex;
  flex-direction: column;
  gap: 20px;
}
.reject-bar {
  padding: 10px 14px;
  border-radius: 8px;
  background: var(--brand-soft);
  color: var(--ink-2);
  font-size: 13px;
  line-height: 1.6;
}
.reject-bar b {
  color: var(--brand-text);
}

.sec-lbl {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  margin-bottom: 10px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.sec-lbl span {
  font-size: 12px;
  font-weight: 400;
  color: var(--ink-3);
}

.role-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}
.role-opt {
  padding: 14px 16px;
  border-radius: 8px;
  border: 1px solid var(--line-input);
  background: var(--surface);
  display: flex;
  align-items: flex-start;
  gap: 10px;
  text-align: left;
  transition: border-color 0.15s ease, background-color 0.15s ease;
}
.role-opt--on {
  border-color: var(--brand);
  background: var(--brand-soft);
}
.role-radio {
  width: 16px;
  height: 16px;
  border-radius: 50%;
  flex-shrink: 0;
  margin-top: 2px;
  border: 1.5px solid var(--line-input);
  background: var(--surface);
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.role-opt--on .role-radio {
  border-color: var(--brand);
}
.role-opt--on .role-radio::after {
  content: "";
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: var(--brand);
}
.role-opt__t {
  font-size: 14px;
  font-weight: 600;
  color: var(--ink);
}
.role-opt__s {
  font-size: 12px;
  color: var(--ink-3);
  margin-top: 2px;
  line-height: 1.5;
}

.field-grid {
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 16px;
}
.field-box {
  width: 100%;
  height: 40px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid var(--line-input);
  background: var(--surface);
  font-size: 14px;
  color: var(--ink);
  outline: none;
  transition: border-color 0.15s ease;
}
.field-box:focus {
  border-color: var(--brand);
}
.field-box::placeholder {
  color: var(--ink-3);
}
.field-hint {
  font-size: 12px;
  color: var(--ink-3);
  margin-top: 6px;
}

.dept-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
.dept-chip {
  padding: 6px 14px;
  border-radius: 6px;
  font-size: 13px;
  background: var(--tag-bg);
  color: var(--ink-2);
  border: 1px solid transparent;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.dept-chip:hover {
  color: var(--ink);
}
.dept-chip--on {
  background: var(--brand-soft);
  color: var(--brand-text);
  font-weight: 600;
}

.auth-foot {
  padding: 16px 24px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.auth-privacy {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--ink-3);
}

.state-box {
  padding: 28px 24px;
}
.state-box__title {
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  display: flex;
  align-items: center;
  gap: 8px;
}
.state-box__desc {
  margin-top: 10px;
  font-size: 14px;
  color: var(--ink-2);
  line-height: 1.7;
}
.cred-grid {
  margin-top: 18px;
  padding: 14px 16px;
  border-radius: 8px;
  background: var(--surface-soft);
  border: 1px solid var(--line);
  display: grid;
  grid-template-columns: repeat(2, 1fr);
  gap: 12px;
}
.cred-grid div {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.cred-grid span {
  font-size: 12px;
  color: var(--ink-3);
}
.cred-grid b {
  font-size: 14px;
  color: var(--ink);
}
.state-box__actions {
  margin-top: 22px;
  display: flex;
  gap: 10px;
}

.perk-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 11px;
  padding: 2px;
}
.perk-list li {
  display: flex;
  align-items: flex-start;
  gap: 8px;
  font-size: 13px;
  color: var(--ink-2);
  line-height: 1.55;
}
.faq-list {
  display: flex;
  flex-direction: column;
  gap: 12px;
  padding: 2px;
}
.faq-q {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
}
.faq-a {
  font-size: 12px;
  color: var(--ink-3);
  line-height: 1.65;
  margin-top: 3px;
}
</style>
