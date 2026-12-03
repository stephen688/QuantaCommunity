<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppShell from '@/components/layout/AppShell.vue'
import VerifiedTick from '@/components/common/VerifiedTick.vue'
import FeedSkeleton from '@/components/common/FeedSkeleton.vue'
import FeedLoadMore from '@/components/common/FeedLoadMore.vue'
import { authApi, contentApi, extractPageList, followApi, uploadApi, userApi } from '@/api'
import { isBackendError } from '@/api/http'
import { usePagedList } from '@/composables/usePagedList'
import type { ContentVO, UserProfileVO } from '@/types/models'
import { formatRelativeTime } from '@/utils/format'
import { IMAGE_UPLOAD_ACCEPT, markBrokenMedia, resolveAvatarUrl } from '@/utils/media'
import { useAuthStore } from '@/stores/auth'
import { useTopicsStore } from '@/stores/topics'
import { useLightboxStore } from '@/stores/lightbox'
import { useToastStore } from '@/stores/toast'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const topicsStore = useTopicsStore()
const lightbox = useLightboxStore()
const toast = useToastStore()

type ProfileTab = 'posts' | 'collect' | 'liked' | 'history'
type AuditFilter = 'ALL' | 'APPROVED' | 'PENDING'

const targetUserId = computed(() => {
  const paramId = Number(route.params.id)
  if (paramId) return paramId
  return auth.displayUser.userId
})

const profileUnauthorized = ref(false)
const requiresLogin = computed(() => profileUnauthorized.value || (!route.params.id && !auth.isLoggedIn))
const isSelf = computed(
  () => auth.isLoggedIn && (!route.params.id || Number(route.params.id) === auth.user?.userId)
)

const validTabs: ProfileTab[] = ['posts', 'collect', 'liked', 'history']
const validAudits: AuditFilter[] = ['ALL', 'APPROVED', 'PENDING']
const activeTab = ref<ProfileTab>(
  validTabs.includes(route.query.tab as ProfileTab) ? (route.query.tab as ProfileTab) : 'posts'
)
const auditFilter = ref<AuditFilter>(
  validAudits.includes(route.query.audit as AuditFilter) ? (route.query.audit as AuditFilter) : 'ALL'
)
const loggingOut = ref(false)
const brokenUrls = ref<Record<string, boolean>>({})
function markBroken(url: string) {
  if (!url) return
  brokenUrls.value = { ...brokenUrls.value, [url]: true }
}

function ownProfile(): UserProfileVO {
  return {
    userId: auth.displayUser.userId,
    nickName: auth.displayUser.nickName,
    avatarUrl: auth.displayUser.avatarUrl,
    authStatus: auth.displayUser.verified ? 2 : 0,
    quantaDepartment: auth.displayUser.quantaDepartment || '',
    quantaBatch: auth.displayUser.quantaBatch || '',
    contentCount: auth.displayUser.contentCount ?? 0,
    followingCount: auth.displayUser.followingCount ?? 0,
    followerCount: 0,
    isFollowed: false,
    isSelf: true,
  }
}
const profile = ref(ownProfile())
let profileRequest = 0

const editModalOpen = ref(false)
const editNickName = ref('')
const editAvatarUrl = ref('')
const savingProfile = ref(false)
const avatarInputRef = ref<HTMLInputElement | null>(null)

const isProfileVerified = computed(() => profile.value.authStatus === 2)
const profileSubLine = computed(() => {
  if (!isProfileVerified.value) return '未认证成员'
  const parts = [profile.value.quantaDepartment, profile.value.quantaBatch].filter(Boolean)
  return parts.length ? `${parts.join(' · ')} · 在校成员` : '已认证校友'
})

const { items: visibleList, loading, error: listError, hasMore, reset: loadList, loadMore } =
  usePagedList<ContentVO, number>(async (current = 1) => {
    if (loggingOut.value || (!route.params.id && !auth.isLoggedIn)) return { list: [] }
    const params = { current, size: 15 }
    const page = !isSelf.value ? await userApi.userContents(targetUserId.value, params)
      : activeTab.value === 'posts' ? await userApi.myContents({ ...params, auditStatus: auditFilter.value === 'ALL' ? undefined : auditFilter.value })
      : activeTab.value === 'collect' ? await userApi.myCollect(params)
      : activeTab.value === 'liked' ? await userApi.myLiked(params)
      : await userApi.myBrowseHistory(params)
    return { list: extractPageList(page), next: page.hasMore ? current + 1 : undefined }
  }, (item) => item.contentId)

async function loadProfile() {
  const request = ++profileRequest
  const token = auth.token
  profileUnauthorized.value = false
  if (loggingOut.value || (!route.params.id && !auth.isLoggedIn)) return
  const id = targetUserId.value
  profile.value = isSelf.value ? ownProfile() : {
    userId: id, nickName: '校友资料', avatarUrl: '', authStatus: 0,
    contentCount: 0, followingCount: 0, followerCount: 0, isFollowed: false, isSelf: false,
  }
  try {
    const data = await authApi.getProfile(id)
    if (request === profileRequest && token === auth.token) profile.value = data
  } catch (error) {
    if (request !== profileRequest || token !== auth.token) return
    if (isBackendError(error) && error.code === 401) profileUnauthorized.value = true
    else toast.push('暂时无法读取校友资料', 'error')
  }
}

function openEditModal() {
  if (!isSelf.value) return
  editNickName.value = profile.value.nickName
  editAvatarUrl.value = profile.value.avatarUrl
  editModalOpen.value = true
}

async function onAvatarFileChange(e: Event) {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  try {
    editAvatarUrl.value = await uploadApi.uploadImage(file)
    toast.push('头像已上传，保存资料后生效', 'success')
  } catch (err) {
    toast.push(err instanceof Error ? err.message : '头像上传失败，请稍后重试', 'error')
  }
}

async function saveProfileEdit() {
  if (!isSelf.value) return
  const name = editNickName.value.trim()
  if (!name) {
    toast.push('昵称不能为空', 'error')
    return
  }
  savingProfile.value = true
  try {
    if (!auth.user?.isDemoSession) {
      await authApi.updateUserInfo({ nickName: name, avatarUrl: editAvatarUrl.value })
      profile.value.nickName = name
      profile.value.avatarUrl = editAvatarUrl.value
      await auth.hydrateFromServer()
      toast.push('个人资料已更新', 'success')
      editModalOpen.value = false
    } else {
      profile.value.nickName = name
      profile.value.avatarUrl = editAvatarUrl.value
      auth.user.nickName = name
      auth.user.avatarUrl = editAvatarUrl.value
      toast.push('资料已更新（演示态）', 'success')
      editModalOpen.value = false
    }
  } catch (err) {
    toast.push(err instanceof Error ? err.message : '资料保存失败，请检查输入后重试', 'error')
  } finally {
    savingProfile.value = false
  }
}

async function deleteItem(item: ContentVO) {
  if (!window.confirm(`确定删除《${item.title}》吗？`)) return
  try {
    if (!auth.user?.isDemoSession) {
      await contentApi.delete(item.contentId)
    }
    await loadList()
    profile.value.contentCount = Math.max(0, profile.value.contentCount - 1)
    toast.push('已删除该内容', 'success')
  } catch (err) {
    toast.push(err instanceof Error ? err.message : '删除失败，请稍后重试', 'error')
  }
}

async function clearHistory() {
  if (!window.confirm('确定清空全部浏览历史吗？')) return
  try {
    if (!auth.user?.isDemoSession) {
      await userApi.clearBrowseHistory()
    }
    await loadList()
    toast.push('浏览记录已清空', 'success')
  } catch (err) {
    toast.push(err instanceof Error ? err.message : '清空浏览记录失败，请稍后重试', 'error')
  }
}

async function toggleFollowUser() {
  const next = !profile.value.isFollowed
  profile.value.isFollowed = next
  profile.value.followerCount = Math.max(0, profile.value.followerCount + (next ? 1 : -1))
  try {
    await followApi.setFollow(profile.value.userId, next)
  } catch {
    /* 演示态 */
  }
  toast.push(next ? `已关注 ${profile.value.nickName}` : '已取消关注')
}

async function handleLogout() {
  loggingOut.value = true
  await auth.logout()
  toast.push('已退出登录')
  await router.replace('/login')
}

function onKeydown(e: KeyboardEvent) {
  if (e.key === 'Escape' && editModalOpen.value) {
    editModalOpen.value = false
  }
}

function statusBadge(item: ContentVO) {
  if (item.auditStatus === 0) return { cls: 'badge-wait', text: '审核中' }
  if (item.auditStatus === 2) return { cls: 'badge-neutral', text: '未通过' }
  if (item.accepted) return { cls: 'badge-ok', text: '已采纳' }
  return { cls: 'badge-neutral', text: '已发布' }
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  loadProfile()
  loadList()
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', onKeydown)
})
watch([targetUserId, activeTab, auditFilter, () => auth.token], () => {
  if (loggingOut.value) return
  loadProfile()
  loadList()
})
</script>

<template>
  <AppShell>
    <template #default>
      <section v-if="requiresLogin" class="card empty-box">
        <h1>{{ route.params.id ? '校友主页' : '个人主页' }}</h1>
        <p>{{ route.params.id ? '登录后可查看这位校友的资料。' : '登录后可查看自己的帖子、收藏和浏览历史。' }}</p>
        <RouterLink class="btn-cta" :to="{ path: '/login', query: { redirect: route.fullPath } }">前往登录</RouterLink>
      </section>
      <template v-else>
      <!-- 1. 扁平素净个人信息头卡 -->
      <section class="card prof-card">
        <div class="prof-top">
          <img
            class="av av64"
            :src="resolveAvatarUrl(profile.avatarUrl)"
            :alt="profile.nickName"
            @error="markBrokenMedia(profile.avatarUrl)"
          />
          <div class="prof-info">
            <div class="prof-name-row">
              <h1 class="prof-name">{{ profile.nickName }}</h1>
              <VerifiedTick v-if="isProfileVerified" />
            </div>
            <div class="prof-sub">{{ profileSubLine }}</div>
          </div>
          <div class="prof-actions">
            <button v-if="isSelf" class="btn-ghost" type="button" @click="openEditModal">编辑资料</button>
            <button
              v-else
              class="btn-ghost"
              :class="{ 'btn-ghost--done': profile.isFollowed }"
              type="button"
              @click="toggleFollowUser"
            >
              {{ profile.isFollowed ? '已关注' : '+ 关注' }}
            </button>
          </div>
        </div>

        <div class="prof-stats">
          <div class="prof-stat"><b>{{ profile.contentCount }}</b><span>发布</span></div>
          <div class="prof-stat"><b>{{ profile.followingCount }}</b><span>关注</span></div>
          <div class="prof-stat"><b>{{ profile.followerCount }}</b><span>粉丝</span></div>
        </div>
      </section>

      <!-- 2. 内容管理 Tab 卡 -->
      <section class="card">
        <div class="tabs-row">
          <button type="button" :class="{ on: activeTab === 'posts' }" @click="activeTab = 'posts'">
            {{ isSelf ? '发布' : 'TA 的发布' }} {{ profile.contentCount }}
          </button>
          <template v-if="isSelf">
            <button type="button" :class="{ on: activeTab === 'collect' }" @click="activeTab = 'collect'">
              收藏
            </button>
            <button type="button" :class="{ on: activeTab === 'liked' }" @click="activeTab = 'liked'">
              赞同
            </button>
            <button type="button" :class="{ on: activeTab === 'history' }" @click="activeTab = 'history'">
              浏览历史
            </button>
          </template>

          <div class="tabs-row__right">
            <div v-if="isSelf && activeTab === 'posts'" class="sort-links">
              <button type="button" :class="{ on: auditFilter === 'ALL' }" @click="auditFilter = 'ALL'">全部</button>
              <button type="button" :class="{ on: auditFilter === 'APPROVED' }" @click="auditFilter = 'APPROVED'">
                已发布
              </button>
              <button type="button" :class="{ on: auditFilter === 'PENDING' }" @click="auditFilter = 'PENDING'">
                审核中
              </button>
            </div>
            <button
              v-else-if="isSelf && activeTab === 'history' && visibleList.length"
              class="btn-ghost"
              type="button"
              @click="clearHistory"
            >
              清空记录
            </button>
          </div>
        </div>

        <FeedSkeleton v-if="loading && !visibleList.length" :rows="3" />

        <div v-else-if="!visibleList.length && !hasMore && !listError" class="empty-box">
          {{ activeTab === 'history' ? '暂无浏览历史记录' : '当前分类下还没有内容' }}
        </div>

        <template v-if="visibleList.length">
          <article v-for="item in visibleList" :key="item.contentId" class="feed-row">
            <div class="my-row-top">
              <span>
                {{ item.contentType === 2 ? '专业问答' : '校园生活' }} · {{ formatRelativeTime(item.createTime) }}
                <template v-if="item.location"> · {{ item.location }}</template>
              </span>
              <span :class="statusBadge(item).cls">{{ statusBadge(item).text }}</span>
            </div>

            <div v-if="item.images?.length && !brokenUrls[item.images[0]]" class="my-split">
              <div class="my-split__txt">
                <h3 class="feed-title">
                  <RouterLink :to="`/post/${item.contentId}`">{{ item.title }}</RouterLink>
                </h3>
                <p class="feed-desc">{{ item.content }}</p>
                <div v-if="item.tags?.length" class="tags" style="margin-top: 10px">
                  <span v-for="t in item.tags" :key="t">{{ t }}</span>
                </div>
              </div>
              <button type="button" aria-label="预览配图" class="photo" @click="lightbox.show(item.images!, 0)">
                <img :src="item.images[0]" alt="配图" @error="markBroken(item.images![0])" />
              </button>
            </div>

            <template v-else>
              <h3 class="feed-title">
                <RouterLink :to="`/post/${item.contentId}`">
                  <span v-if="item.contentType === 2 && item.commentCount === 0 && item.auditStatus !== 0" class="badge-ask">
                    求首答
                  </span>
                  {{ item.title }}
                </RouterLink>
              </h3>
              <p class="feed-desc">{{ item.content }}</p>
            </template>
        <FeedLoadMore :has-more="hasMore" :loading="loading" :error="listError" @load-more="loadMore" />

            <div class="meta-row">
              <template v-if="item.auditStatus === 0">
                <span class="meta-row__item">预计 1 分钟内完成自动安全审核</span>
              </template>
              <template v-else>
                <span class="meta-row__item meta-row__item--strong">
                  {{ item.commentCount }} {{ item.contentType === 2 ? '回答' : '评论' }}
                </span>
                <span class="meta-row__item">{{ item.liked }} 赞同</span>
                <span class="meta-row__item">{{ item.collectCount }} 收藏</span>
              </template>
              <div v-if="isSelf && activeTab === 'posts'" class="my-row-ops">
                <RouterLink :to="`/post/${item.contentId}`">查看</RouterLink>
                <button type="button" @click="deleteItem(item)">删除</button>
              </div>
            </div>
          </article>
        </template>
      </section>

      <!-- 编辑资料弹窗 -->
      <div v-if="editModalOpen" class="modal-mask" @click.self="editModalOpen = false">
        <div class="modal-card card">
          <div class="modal-card__hd">
            <h3>编辑个人资料</h3>
            <button type="button" @click="editModalOpen = false">×</button>
          </div>
          <div class="edit-form">
            <div class="edit-av-row">
              <img class="av av64" :src="editAvatarUrl" alt="头像预览" />
              <div>
                <input
                  ref="avatarInputRef"
                  type="file"
                  :accept="IMAGE_UPLOAD_ACCEPT"
                  style="display: none"
                  @change="onAvatarFileChange"
                />
                <button class="btn-ghost" type="button" @click="avatarInputRef?.click()">更换头像</button>
                <div class="edit-tip">支持 JPG、PNG、WebP、GIF 和 BMP，大小不超过 10MB</div>
              </div>
            </div>
            <div>
              <label class="edit-lbl" for="edit-nick">社区昵称</label>
              <input id="edit-nick" v-model="editNickName" class="edit-inp" type="text" maxlength="20" />
            </div>
          </div>
          <div class="modal-card__foot">
            <button class="btn-ghost" type="button" @click="editModalOpen = false">取消</button>
            <button class="btn-cta" type="button" :disabled="savingProfile" @click="saveProfileEdit">
              {{ savingProfile ? '保存中…' : '保存修改' }}
            </button>
          </div>
        </div>
      </div>
      </template>
    </template>

    <template #aside>
      <template v-if="!requiresLogin">
      <div class="card side">
        <div class="side__hd">
          <h4>校友身份与概览</h4>
          <button v-if="isSelf" type="button" @click="openEditModal">修改资料 ›</button>
        </div>
        <ul class="info-list">
          <li>
            <span>认证状态</span>
            <b v-if="isProfileVerified" style="color: var(--success)">校友认证已通过</b>
            <RouterLink v-else to="/verify" style="color: var(--brand-text); font-weight: 600">
              去认证 ›
            </RouterLink>
          </li>
          <li>
            <span>部门与届数</span>
            <b>{{
              isProfileVerified
                ? [profile.quantaDepartment, profile.quantaBatch].filter(Boolean).join(' · ') || 'Quanta 成员'
                : '未认证'
            }}</b>
          </li>
          <li><span>回答被采纳</span><b>4 次</b></li>
          <li><span>加入社区</span><b>286 天</b></li>
        </ul>
      </div>

      <div class="card side">
        <div class="side__hd">
          <h4>关注的话题（{{ topicsStore.followedTopics.length }}）</h4>
          <RouterLink to="/topics">管理 ›</RouterLink>
        </div>
        <div class="topic-pills">
          <RouterLink
            v-for="t in topicsStore.followedTopics"
            :key="t.id"
            :to="{ path: '/search', query: { q: t.label } }"
          >
            {{ t.label }}
          </RouterLink>
        </div>
      </div>

      <div v-if="isSelf" class="card side">
        <div class="side__hd"><h4>快捷管理</h4></div>
        <ul class="info-list">
          <li>
            <button type="button" @click="activeTab = 'collect'">我的收藏夹</button>
            <span>›</span>
          </li>
          <li>
            <button type="button" @click="activeTab = 'history'">最近浏览记录</button>
            <span>›</span>
          </li>
          <li>
            <RouterLink to="/verify">身份认证中心</RouterLink>
            <span>›</span>
          </li>
          <li>
            <button type="button" @click="handleLogout">切换账号 / 退出登录</button>
            <span>›</span>
          </li>
        </ul>
      </div>
      </template>
    </template>
  </AppShell>
</template>

<style scoped>
.prof-card {
  padding: 22px 24px 18px;
}
.prof-top {
  display: flex;
  align-items: flex-start;
  gap: 16px;
}
.av64 {
  width: 64px;
  height: 64px;
}
.prof-info {
  flex: 1;
  min-width: 0;
}
.prof-name-row {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.prof-name {
  font-size: 20px;
  font-weight: 600;
  color: var(--ink);
  line-height: 1.3;
}
.prof-sub {
  font-size: 13px;
  color: var(--ink-3);
  margin-top: 4px;
}
.prof-actions {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-shrink: 0;
}
.prof-actions .btn-ghost {
  height: 32px;
  padding: 0 14px;
  font-size: 13px;
}

.prof-stats {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--line);
  display: flex;
  align-items: center;
  gap: 28px;
  font-variant-numeric: tabular-nums;
}
.prof-stat {
  display: flex;
  align-items: baseline;
  gap: 5px;
}
.prof-stat b {
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
}
.prof-stat span {
  font-size: 12px;
  color: var(--ink-3);
}

.my-split {
  display: flex;
  gap: 18px;
  margin-top: 8px;
  align-items: flex-start;
}
.my-split__txt {
  flex: 1;
  min-width: 0;
}
.my-split__txt .feed-title {
  margin-top: 0;
}
.my-split .photo {
  width: 160px;
  height: 120px;
  cursor: zoom-in;
}
.my-row-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  font-size: 12px;
  color: var(--ink-3);
}
.my-row-ops {
  margin-left: auto;
  display: inline-flex;
  align-items: center;
  gap: 12px;
  opacity: 0;
  transition: opacity 0.15s ease;
}
.feed-row:hover .my-row-ops {
  opacity: 1;
}
.my-row-ops a,
.my-row-ops button {
  font-size: 12px;
  color: var(--ink-3);
}
.my-row-ops a:hover,
.my-row-ops button:hover {
  color: var(--brand-text);
}

.empty-box {
  padding: 40px 24px;
  text-align: center;
  font-size: 13px;
  color: var(--ink-3);
}

.info-list {
  list-style: none;
  display: flex;
  flex-direction: column;
  gap: 10px;
  padding: 2px;
}
.info-list li {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: 13px;
}
.info-list span {
  color: var(--ink-3);
}
.info-list b {
  color: var(--ink);
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.info-list a,
.info-list button {
  font-size: 13px;
  color: var(--ink-2);
}
.info-list a:hover,
.info-list button:hover {
  color: var(--brand-text);
}

.topic-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 2px;
}
.topic-pills a {
  font-size: 12px;
  color: var(--ink-2);
  background: var(--tag-bg);
  padding: 4px 10px;
  border-radius: 6px;
  transition: background-color 0.15s ease, color 0.15s ease;
}
.topic-pills a:hover {
  background: var(--brand-soft);
  color: var(--brand-text);
}

.modal-mask {
  position: fixed;
  inset: 0;
  z-index: 60;
  background: rgba(15, 17, 21, 0.55);
  display: flex;
  align-items: center;
  justify-content: center;
}
.modal-card {
  width: 420px;
  padding: 20px 22px;
}
.modal-card__hd {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.modal-card__hd h3 {
  font-size: 16px;
  font-weight: 600;
  color: var(--ink);
}
.modal-card__hd button {
  font-size: 20px;
  color: var(--ink-3);
}
.edit-form {
  display: flex;
  flex-direction: column;
  gap: 16px;
  margin-bottom: 20px;
}
.edit-av-row {
  display: flex;
  align-items: center;
  gap: 14px;
}
.edit-tip {
  font-size: 12px;
  color: var(--ink-3);
  margin-top: 6px;
}
.edit-lbl {
  display: block;
  font-size: 13px;
  font-weight: 600;
  color: var(--ink);
  margin-bottom: 6px;
}
.edit-inp {
  width: 100%;
  height: 38px;
  padding: 0 12px;
  border-radius: 8px;
  border: 1px solid var(--line-input);
  background: var(--surface);
  color: var(--ink);
  font-size: 14px;
  outline: none;
}
.edit-inp:focus {
  border-color: var(--brand);
}
.modal-card__foot {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
}
</style>
