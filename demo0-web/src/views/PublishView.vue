<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import VerifiedTick from '@/components/common/VerifiedTick.vue'
import { contentApi, getSubmissionStatus, uploadApi } from '@/api'
import type { ContentVO } from '@/types/models'
import { IMAGE_UPLOAD_ACCEPT } from '@/utils/media'
import { readPending, recoverSubmission, submitTracked } from '@/utils/submission'
import { OFFICIAL_TOPICS } from '@/constants/topics'
import { useAuthStore } from '@/stores/auth'
import { useLightboxStore } from '@/stores/lightbox'
import { useToastStore } from '@/stores/toast'

interface DraftImageItem {
  url: string
  failed?: boolean
  isBlob?: boolean
  file?: File
}

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const lightbox = useLightboxStore()
const toast = useToastStore()

function resolveTypeFromQuery(q: unknown): 1 | 2 | null {
  if (q === 'life' || q === '1') return 1
  if (q === 'qa' || q === '2') return 2
  return null
}

/** 2-专业问答 1-校园生活（严格对齐后端 ContentVO / AnswerController） */
const contentType = ref<1 | 2>(resolveTypeFromQuery(route.query.type) ?? 2)
const title = ref('')
const content = ref('')
const images = ref<DraftImageItem[]>([])
const selectedTopics = ref<string[]>(['软件技术', '求职实习'])
const draftSavedAt = ref('')
const uploading = ref(false)
const submitting = ref(false)
const pendingNotice = ref('')
const fieldError = ref<{ id: string; message: string } | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)

const draftStorageKey = computed(() => `quanta_web_publish_draft_v2_${auth.storageScope}`)
const submissionContext = 'content-publish:publish'
type PublishPayload = Parameters<typeof contentApi.publish>[0]
const readPublishStatus = (key: string) => getSubmissionStatus<ContentVO>('content-publish', key)

const suggestedTopics = computed(() =>
  OFFICIAL_TOPICS.map((t) => t.label).filter((label) => !selectedTopics.value.includes(label)).slice(0, 6)
)

const hasFailedImages = computed(() => images.value.some((i) => i.failed || i.isBlob))

function nowHm() {
  const d = new Date()
  return `${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`
}

function revokeAllBlobs() {
  for (const img of images.value) {
    if (img.isBlob && img.url.startsWith('blob:')) {
      URL.revokeObjectURL(img.url)
    }
  }
}

function saveDraft(silent = true) {
  try {
    const persistedUrls = images.value
      .filter((i) => !i.failed && !i.isBlob && /^https?:\/\//i.test(i.url))
      .map((i) => i.url)
    localStorage.setItem(
      draftStorageKey.value,
      JSON.stringify({
        contentType: contentType.value,
        title: title.value,
        content: content.value,
        images: persistedUrls,
        selectedTopics: selectedTopics.value,
        savedAt: nowHm(),
      })
    )
    draftSavedAt.value = nowHm()
    if (!silent) toast.push('草稿已保存到当前账号', 'success')
  } catch {
    /* ignore */
  }
}

function restoreDraft() {
  revokeAllBlobs()
  title.value = ''
  content.value = ''
  images.value = []
  selectedTopics.value = ['软件技术', '求职实习']
  draftSavedAt.value = ''
  pendingNotice.value = ''
  try {
    const raw = localStorage.getItem(draftStorageKey.value)
    if (!raw) return
    const data = JSON.parse(raw)
    if (!route.query.type && (data.contentType === 1 || data.contentType === 2)) {
      contentType.value = data.contentType
    }
    if (typeof data.title === 'string') title.value = data.title
    if (typeof data.content === 'string') content.value = data.content
    if (Array.isArray(data.images)) {
      images.value = data.images
        .filter((u: unknown): u is string => typeof u === 'string' && /^https?:\/\//i.test(u))
        .slice(0, 5)
        .map((url: string) => ({ url }))
    }
    if (Array.isArray(data.selectedTopics)) selectedTopics.value = data.selectedTopics.slice(0, 3)
    if (data.savedAt) draftSavedAt.value = data.savedAt
  } catch {
    /* ignore */
  }
}

watch(
  () => route.query.type,
  (q) => {
    const next = resolveTypeFromQuery(q)
    if (next) contentType.value = next
  }
)
watch(draftStorageKey, restoreAndCheck)
watch([contentType, title, content, images, selectedTopics], () => {
  saveDraft(true)
}, { deep: true })

function insertSnippet(snippet: string) {
  content.value = `${content.value}${content.value && !content.value.endsWith('\n') ? '\n' : ''}${snippet}`.slice(
    0,
    500
  )
}

function toggleTopic(label: string) {
  const idx = selectedTopics.value.indexOf(label)
  if (idx >= 0) {
    selectedTopics.value.splice(idx, 1)
  } else if (selectedTopics.value.length >= 3) {
    toast.push('最多选择 3 个所属话题')
  } else {
    selectedTopics.value.push(label)
  }
}

function triggerFilePick() {
  if (images.value.length >= 5) {
    toast.push('最多上传 5 张图片')
    return
  }
  fileInputRef.value?.click()
}

async function onFilesSelected(e: Event) {
  const input = e.target as HTMLInputElement
  const files = Array.from(input.files || [])
  input.value = ''
  if (!files.length) return

  const remain = 5 - images.value.length
  const picked = files.slice(0, remain)
  uploading.value = true
  try {
    for (const file of picked) {
      if (file.size > 10 * 1024 * 1024) {
        toast.push(`${file.name} 超过 10MB 限制`, 'error')
        continue
      }
      try {
        const url = await uploadApi.uploadImage(file)
        images.value.push({ url, failed: false, isBlob: false })
      } catch {
        const previewUrl = URL.createObjectURL(file)
        images.value.push({ url: previewUrl, failed: true, isBlob: true, file })
        toast.push(`${file.name} 上传失败，可点击重试或移除`, 'error')
      }
    }
  } finally {
    uploading.value = false
  }
}

async function retryImage(idx: number) {
  const item = images.value[idx]
  if (!item?.file) return
  uploading.value = true
  try {
    const url = await uploadApi.uploadImage(item.file)
    if (item.isBlob && item.url.startsWith('blob:')) URL.revokeObjectURL(item.url)
    images.value[idx] = { url, failed: false, isBlob: false }
    toast.push('图片重传成功', 'success')
  } catch {
    toast.push('图片重传仍失败，请检查网络或移除该图', 'error')
  } finally {
    uploading.value = false
  }
}

function removeImage(idx: number) {
  const item = images.value[idx]
  if (item?.isBlob && item.url.startsWith('blob:')) {
    URL.revokeObjectURL(item.url)
  }
  images.value.splice(idx, 1)
}

function currentPayload(): PublishPayload {
  return { contentType: contentType.value, title: title.value.trim(), content: content.value.trim(),
    images: images.value.map((image) => image.url) }
}

function restorePendingPayload() {
  const pending = readPending<PublishPayload>(localStorage, auth.storageScope, submissionContext)
  if (!pending) return
  const payload = pending.payload
  revokeAllBlobs()
  contentType.value = payload.contentType === 1 ? 1 : 2
  title.value = payload.title
  content.value = payload.content
  images.value = (payload.images || []).map((url) => ({ url }))
}

function finishPublish(created: ContentVO, storageKey: string) {
  localStorage.removeItem(storageKey)
  if (created.auditStatus === 0) {
    toast.push('内容已提交，可在「审核中」查看进度', 'success')
    void router.push({ path: '/profile', query: { tab: 'posts', audit: 'PENDING' } })
  } else if (created.auditStatus === 1) {
    toast.push('内容已上线', 'success')
    void router.push(`/post/${created.contentId}`)
  } else {
    toast.push('已找回提交，可在「我的帖子」查看状态', 'success')
    void router.push({ path: '/profile', query: { tab: 'posts' } })
  }
}

async function restoreAndCheck() {
  restoreDraft()
  if (!auth.isLoggedIn) return
  const scope = auth.storageScope
  const storageKey = draftStorageKey.value
  const pending = readPending<PublishPayload>(localStorage, scope, submissionContext)
  if (!pending) return
  submitting.value = true
  try {
    const result = await recoverSubmission(localStorage, scope, submissionContext, readPublishStatus)
    if (scope !== auth.storageScope) return
    if (result) {
      if ((!title.value && !content.value) || JSON.stringify(currentPayload()) === JSON.stringify(pending.payload)) {
        finishPublish(result, storageKey)
      } else {
        toast.push('已找回上一次提交，当前草稿已保留', 'success')
      }
    } else {
      if (!title.value && !content.value) restorePendingPayload()
      pendingNotice.value = '上一次提交尚待确认，可恢复原内容后重试'
    }
  } catch (error) {
    if (scope === auth.storageScope) pendingNotice.value = error instanceof Error ? error.message : '暂时无法查询提交状态'
  } finally {
    submitting.value = false
  }
}

function showFieldError(id: string, message: string) {
  fieldError.value = { id, message }
  document.getElementById(id)?.focus()
}

async function handleSubmit() {
  if (submitting.value) return
  fieldError.value = null
  if (uploading.value) {
    toast.push('图片仍在上传中，请稍候完成后再发布', 'error')
    return
  }
  if (hasFailedImages.value) {
    toast.push('存在上传失败的配图，请先重试上传或移除后再发布', 'error')
    return
  }
  const t = title.value.trim()
  const c = content.value.trim()
  if (!t) {
    showFieldError('pub-title', '请先填写标题')
    return
  }
  if (t.length > 50) {
    showFieldError('pub-title', '标题不能超过 50 字')
    return
  }
  if (!c) {
    showFieldError('pub-content', '请填写详细正文说明')
    return
  }
  if (c.length > 500) {
    showFieldError('pub-content', '正文不能超过 500 字')
    return
  }
  if (!auth.isLoggedIn) {
    toast.push('请先登录后再发布内容', 'error')
    router.push({ path: '/login', query: { redirect: route.fullPath } })
    return
  }
  if (!auth.displayUser.verified) {
    toast.push('完成校友身份认证后才能发帖，正在前往认证页', 'error')
    router.push('/verify')
    return
  }

  const scope = auth.storageScope
  const storageKey = draftStorageKey.value
  const payload = currentPayload()
  submitting.value = true
  try {
    const created = await submitTracked(localStorage, scope, submissionContext, payload, (data, key) => {
      if (auth.storageScope !== scope) throw new Error('发布账号已切换')
      return contentApi.publish(data, key)
    }, readPublishStatus)
    if (auth.storageScope !== scope) return
    pendingNotice.value = ''
    if (JSON.stringify(currentPayload()) === JSON.stringify(payload)) finishPublish(created, storageKey)
    else toast.push('内容已提交，当前草稿已保留', 'success')
  } catch (err) {
    if (auth.storageScope !== scope) return
    const message = err instanceof Error ? err.message : '发布失败，请检查网络后重试'
    if (readPending(localStorage, scope, submissionContext)) {
      pendingNotice.value = '提交结果待确认，可恢复原内容后重试'
      try {
        const recovered = await recoverSubmission(localStorage, scope, submissionContext, readPublishStatus)
        if (recovered && auth.storageScope === scope) {
          pendingNotice.value = ''
          if (JSON.stringify(currentPayload()) === JSON.stringify(payload)) finishPublish(recovered, storageKey)
          else toast.push('已找回这次提交，当前草稿已保留', 'success')
          return
        }
      } catch { /* 保留待确认提示。 */ }
    }
    if (auth.storageScope === scope) toast.push(message, 'error')
  } finally {
    submitting.value = false
  }
}

onMounted(restoreAndCheck)
onBeforeUnmount(revokeAllBlobs)
</script>

<template>
  <AppShell>
    <template #default>
      <section class="card">
        <div class="pub-hd">
          <span class="pub-hd__title">发布内容</span>
          <div class="type-switch" role="tablist">
            <button
              type="button"
              :class="{ on: contentType === 2 }"
              @click="contentType = 2"
            >
              专业问答
            </button>
            <button
              type="button"
              :class="{ on: contentType === 1 }"
              @click="contentType = 1"
            >
              校园生活
            </button>
          </div>
          <span v-if="draftSavedAt" class="pub-draft">已自动保存草稿 · {{ draftSavedAt }}</span>
        </div>

        <div class="pub-form">
          <div v-if="pendingNotice">
            <p role="status">{{ pendingNotice }}</p>
            <button v-if="pendingNotice.includes('恢复原内容')" class="btn-ghost" type="button"
              :disabled="submitting || uploading" @click="restorePendingPayload">恢复原内容</button>
          </div>
          <div v-if="auth.isLoggedIn && !auth.displayUser.verified" class="unverified-bar">
            <span>当前账号尚未通过 Quanta 成员认证，发布前需先提交身份信息。</span>
            <RouterLink to="/verify">前往身份认证 ›</RouterLink>
          </div>

          <div>
            <div class="field__hd">
              <label class="field__label" for="pub-title">
                {{ contentType === 2 ? '问题标题' : '动态标题' }}
              </label>
              <span class="field__count" :class="{ 'is-over': title.length > 50 }">
                {{ title.length }} / 50
              </span>
            </div>
            <input
              id="pub-title"
              v-model="title"
              class="title-box"
              type="text"
              maxlength="50"
              :aria-invalid="fieldError?.id === 'pub-title' || undefined"
              :aria-describedby="fieldError?.id === 'pub-title' ? 'pub-title-error' : undefined"
              :placeholder="
                contentType === 2
                  ? '一句话说清你的具体问题，例如：Spring Boot Outbox 消费端幂等表怎么防死锁？'
                  : '记录校园近况、返校见闻或城市校友约局标题…'
              "
            />
            <p v-if="fieldError?.id === 'pub-title'" id="pub-title-error" role="alert">{{ fieldError.message }}</p>
          </div>

          <div>
            <div class="field__hd">
              <label class="field__label" for="pub-content">详细说明</label>
              <span class="field__count" :class="{ 'is-over': content.length > 500 }">
                {{ content.length }} / 500
              </span>
            </div>
            <div class="editor-wrap">
              <div class="editor-bar">
                <button type="button" @click="insertSnippet('```\n// 贴入关键代码或配置\n```')">
                  <svg class="i" viewBox="0 0 24 24">
                    <polyline points="16 18 22 12 16 6" />
                    <polyline points="8 6 2 12 8 18" />
                  </svg>
                  代码块
                </button>
                <button type="button" @click="insertSnippet('- 背景：\n- 已尝试方案：\n- 当前疑问：')">
                  <svg class="i" viewBox="0 0 24 24">
                    <line x1="8" y1="6" x2="21" y2="6" />
                    <line x1="8" y1="12" x2="21" y2="12" />
                    <line x1="8" y1="18" x2="21" y2="18" />
                    <line x1="3" y1="6" x2="3.01" y2="6" />
                    <line x1="3" y1="12" x2="3.01" y2="12" />
                    <line x1="3" y1="18" x2="3.01" y2="18" />
                  </svg>
                  要点列表
                </button>
                <button type="button" @click="triggerFilePick">
                  <svg class="i" viewBox="0 0 24 24">
                    <rect x="3" y="3" width="18" height="18" rx="2" />
                    <circle cx="9" cy="9" r="2" />
                    <path d="m21 15-3.086-3.086a2 2 0 0 0-2.828 0L6 21" />
                  </svg>
                  添加配图
                </button>
                <span class="editor-bar__tip">发布后可在评论区 @QuantaBot 获取初步思路</span>
              </div>
              <textarea
                id="pub-content"
                v-model="content"
                class="editor-body"
                maxlength="500"
                rows="8"
                :aria-invalid="fieldError?.id === 'pub-content' || undefined"
                :aria-describedby="fieldError?.id === 'pub-content' ? 'pub-content-error' : undefined"
                :placeholder="
                  contentType === 2
                    ? '补充背景、技术栈、已排查过的思路与遇到的卡点（500 字以内）…'
                    : '分享照片背后的故事、活动时间地点或想交流的话题（500 字以内）…'
                "
              />
            </div>
            <p v-if="fieldError?.id === 'pub-content'" id="pub-content-error" role="alert">{{ fieldError.message }}</p>
          </div>

          <div>
            <div class="field__hd">
              <span class="field__label">附图（可选）</span>
              <span class="field__count">{{ images.length }} / 5 张 · 支持 JPG、PNG、WebP、GIF、BMP（≤10MB）</span>
            </div>
            <input
              ref="fileInputRef"
              type="file"
              :accept="IMAGE_UPLOAD_ACCEPT"
              multiple
              style="display: none"
              @change="onFilesSelected"
            />
            <div class="upload-row">
              <div v-for="(img, idx) in images" :key="img.url + idx" class="up-item">
                <button type="button" aria-label="预览配图"
                  class="photo"
                  :class="{ 'photo--failed': img.failed }"
                  @click="lightbox.show(images.map((x) => x.url), idx)"
                >
                  <img :src="img.url" alt="已上传配图" />
                </button>
                <button
                  v-if="img.failed"
                  class="up-item__retry"
                  type="button"
                  @click="retryImage(idx)"
                >
                  重传
                </button>
                <button class="up-item__del" type="button" title="移除图片" @click="removeImage(idx)">
                  ×
                </button>
              </div>
              <button
                v-if="images.length < 5"
                class="up-add"
                type="button"
                :disabled="uploading"
                @click="triggerFilePick"
              >
                <svg class="i" viewBox="0 0 24 24" style="width: 20px; height: 20px">
                  <path d="M12 5v14M5 12h14" />
                </svg>
                <span>{{ uploading ? '上传中…' : '上传图片' }}</span>
              </button>
            </div>
          </div>

          <div class="topic-pick">
            <div class="field__hd" style="margin-bottom: 0">
              <span class="field__label">参考话题（发布后由后端按正文自动匹配推荐主题）</span>
              <span class="field__count">已选 {{ selectedTopics.length }} / 3</span>
            </div>
            <div v-if="selectedTopics.length" class="topic-selected">
              <button
                v-for="t in selectedTopics"
                :key="t"
                class="topic-chip"
                type="button"
                @click="toggleTopic(t)"
              >
                #{{ t }} <span>×</span>
              </button>
            </div>
            <div class="topic-suggest">
              <span class="topic-suggest__lbl">推荐添加：</span>
              <button v-for="t in suggestedTopics" :key="t" type="button" @click="toggleTopic(t)">
                + {{ t }}
              </button>
            </div>
          </div>
        </div>

        <div class="pub-foot">
          <div class="pub-verify">
            <VerifiedTick v-if="auth.displayUser.verified" />
            <span>
              {{
                auth.displayUser.verified
                  ? '已通过校友认证 · 提交后进入自动安全审核，通常数秒内可见'
                  : '未认证账号请先完成身份核验后再提交发布'
              }}
            </span>
          </div>
          <div class="pub-btns">
            <span v-if="submitting || uploading" class="sr-only" role="status">{{ submitting ? '正在提交' : '正在上传图片' }}</span>
            <button class="btn-ghost" type="button" @click="saveDraft(false)">存草稿</button>
            <button
              class="btn-cta"
              type="button"
              :disabled="submitting || uploading"
              @click="handleSubmit"
            >
              {{
                uploading
                  ? '图片上传中…'
                  : submitting
                    ? '提交中…'
                    : contentType === 2
                      ? '发布问答'
                      : '发布动态'
              }}
            </button>
          </div>
        </div>
      </section>
    </template>

    <template #aside>
      <div class="card side">
        <div class="side__hd"><h4>发帖指南</h4></div>
        <ul class="guide-list">
          <li>
            <span class="guide-num">1</span>
            <span><b>标题写清具体问题</b>，例如技术栈、场景或目标岗位，校友一眼能看懂。</span>
          </li>
          <li>
            <span class="guide-num">2</span>
            <span><b>补充你已经尝试过的做法</b>和遇到的瓶颈，能明显提高首答质量。</span>
          </li>
          <li>
            <span class="guide-num">3</span>
            <span><b>正文中包含关键词</b>，系统会自动识别归类并推送给对应方向的校友。</span>
          </li>
        </ul>
      </div>


      <div class="card side">
        <div class="side__hd"><h4>内容安全与审核说明</h4></div>
        <p class="rule-note">
          发布内容会经过自动敏感词与合规安全检测，请避免公开个人学号、手机号或未脱敏的企业内部机密信息。
        </p>
      </div>
    </template>
  </AppShell>
</template>

<style scoped>
.pub-hd {
  padding: 14px 24px;
  border-bottom: 1px solid var(--line);
  display: flex;
  align-items: center;
  gap: 20px;
}
.pub-hd__title {
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
}
.type-switch {
  display: inline-flex;
  padding: 3px;
  border-radius: 7px;
  background: var(--surface-soft);
  border: 1px solid var(--line);
}
.type-switch button {
  padding: 4px 14px;
  border-radius: 5px;
  font-size: 13px;
  color: var(--ink-3);
  transition: background-color 0.15s ease, color 0.15s ease;
}
.type-switch button.on {
  background: var(--surface);
  color: var(--ink);
  font-weight: 600;
  box-shadow: 0 1px 2px rgba(0, 0, 0, 0.08);
}
.pub-draft {
  margin-left: auto;
  font-size: 12px;
  color: var(--ink-3);
}

.pub-form {
  padding: 20px 24px 22px;
  display: flex;
  flex-direction: column;
  gap: 18px;
}
.unverified-bar {
  padding: 10px 14px;
  border-radius: 8px;
  background: var(--brand-soft);
  color: var(--ink-2);
  font-size: 13px;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.unverified-bar a {
  color: var(--brand-text);
  font-weight: 600;
}

.field__hd {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 8px;
}
.field__label {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
}
.field__count {
  font-size: 12px;
  color: var(--ink-3);
  font-variant-numeric: tabular-nums;
}
.field__count.is-over {
  color: var(--brand-text);
  font-weight: 600;
}

.title-box {
  width: 100%;
  padding: 12px 14px;
  border-radius: 8px;
  background: var(--surface);
  border: 1px solid var(--line-input);
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.45;
  outline: none;
  transition: border-color 0.15s ease;
}
.title-box:focus {
  border-color: var(--brand);
}
.title-box::placeholder {
  font-weight: 400;
  color: var(--ink-3);
}

.editor-wrap {
  border: 1px solid var(--line-input);
  border-radius: 8px;
  overflow: hidden;
  background: var(--surface);
  transition: border-color 0.15s ease;
}
.editor-wrap:focus-within {
  border-color: var(--brand);
}
.editor-bar {
  padding: 8px 14px;
  background: var(--surface-soft);
  border-bottom: 1px solid var(--line);
  display: flex;
  align-items: center;
  gap: 16px;
  font-size: 12px;
  color: var(--ink-3);
}
.editor-bar button {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  font-size: 12px;
  color: var(--ink-3);
}
.editor-bar button:hover {
  color: var(--ink);
}
.editor-bar__tip {
  margin-left: auto;
  color: var(--ink-3);
}
.editor-body {
  width: 100%;
  min-height: 188px;
  padding: 14px;
  border: 0;
  background: transparent;
  font-size: 14px;
  color: var(--ink);
  line-height: 1.75;
  resize: vertical;
  outline: none;
}
.editor-body::placeholder {
  color: var(--ink-3);
}

.upload-row {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}
.up-item {
  position: relative;
  width: 108px;
  height: 108px;
}
.up-item .photo {
  width: 108px;
  height: 108px;
  cursor: zoom-in;
}
.up-item .photo--failed {
  opacity: 0.55;
  outline: 2px solid var(--brand);
}
.up-item__retry {
  position: absolute;
  left: 6px;
  bottom: 6px;
  padding: 2px 7px;
  border-radius: 4px;
  background: rgba(20, 22, 26, 0.82);
  color: #ffffff;
  font-size: 11px;
}
.up-item__del {
  position: absolute;
  top: 6px;
  right: 6px;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: rgba(20, 22, 26, 0.72);
  color: #ffffff;
  font-size: 12px;
  display: flex;
  align-items: center;
  justify-content: center;
  line-height: 1;
}
.up-add {
  width: 108px;
  height: 108px;
  border-radius: 8px;
  border: 1px dashed var(--line-input);
  background: var(--surface-soft);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 6px;
  color: var(--ink-3);
  font-size: 12px;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.up-add:hover {
  background: var(--surface-hover);
  color: var(--ink);
}

.topic-pick {
  display: flex;
  flex-direction: column;
  gap: 10px;
}
.topic-selected {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
}
.topic-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 6px;
  font-size: 12px;
  font-weight: 500;
  background: var(--brand-soft);
  color: var(--brand-text);
}
.topic-suggest {
  display: flex;
  gap: 8px;
  flex-wrap: wrap;
  align-items: center;
}
.topic-suggest__lbl {
  font-size: 12px;
  color: var(--ink-3);
}
.topic-suggest button {
  font-size: 12px;
  color: var(--ink-2);
  background: var(--tag-bg);
  padding: 3px 10px;
  border-radius: 6px;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.topic-suggest button:hover {
  background: var(--surface-hover);
  color: var(--ink);
}

.pub-foot {
  padding: 16px 24px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}
.pub-verify {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--ink-3);
}
.pub-btns {
  display: flex;
  align-items: center;
  gap: 10px;
}
.pub-btns .btn-ghost {
  height: 32px;
  padding: 0 14px;
  font-size: 13px;
}

.guide-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 2px;
}
.guide-list li {
  font-size: 13px;
  color: var(--ink-2);
  line-height: 1.6;
  display: flex;
  gap: 8px;
}
.guide-list b {
  color: var(--ink);
}
.guide-num {
  width: 18px;
  height: 18px;
  border-radius: 50%;
  flex-shrink: 0;
  margin-top: 2px;
  background: var(--surface-soft);
  color: var(--ink-3);
  font-size: 11px;
  font-weight: 600;
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.rule-note {
  font-size: 12px;
  color: var(--ink-3);
  line-height: 1.7;
  padding: 2px;
}
</style>
