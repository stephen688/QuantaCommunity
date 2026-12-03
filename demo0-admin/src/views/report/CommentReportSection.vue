<script setup>
import { missingReportTarget, reportTargetError } from '../../utils/report-target.js'
import { createLatestRequest } from '../../utils/latest-request.js'
import { computed, reactive, ref, onMounted } from 'vue'
import { ElMessage } from 'element-plus'
import { Clock, Refresh, CircleCheck, CircleClose, ChatLineRound } from '@element-plus/icons-vue'
import { commentApi } from '../../api/comment'
import { publicReadApi } from '../../api/publicRead'
import { usePermission } from '../../composables/usePermission'
import TableEmptyState from '../../components/TableEmptyState.vue'

const listRequests = createLatestRequest()
const { hasAuthority } = usePermission()

const tableLoading = ref(false)
const list = ref([])
const total = ref(0)
const initialComplete = ref(false)
const loadError = ref(null)

const query = reactive({
  status: undefined,
  pageNum: 1,
  pageSize: 10,
})

const handleVisible = ref(false)
const handleRequests = createLatestRequest(() => handleVisible.value)
const handleLoading = ref(false)
const currentReport = ref(null)
const handleForm = reactive({
  handleResult: 1,
  handleRemark: '',
})

const drawerVisible = ref(false)
const detailRequests = createLatestRequest(() => drawerVisible.value)
const detailLoading = ref(false)
const detailError = ref(null)
const detailPostLoading = ref(false)
const detailReport = ref(null)
const commentDetail = ref(null)

const handleTargetLoading = ref(false)
const handleTargetError = ref(null)
const handlePostLoading = ref(false)
const handleTargetDetail = ref(null)

const reportTypeLabel = {
  1: '垃圾广告',
  2: '人身攻击',
  3: '违规内容',
  4: '虚假信息',
  5: '其他',
}

const statusLabel = {
  0: '待处理',
  1: '处理中',
  2: '已处理',
  3: '已驳回',
}

const handleResultSource = [
  { value: 1, label: '删除评论', requiredAuthority: 'CONTENT_DELETE' },
  { value: 2, label: '警告用户' },
  { value: 3, label: '删除评论 + 警告用户', requiredAuthority: 'CONTENT_DELETE' },
  { value: 4, label: '驳回举报' },
]

const handleResultOptions = computed(() =>
  handleResultSource.filter((opt) => {
    if (!opt.requiredAuthority) {
      return true
    }
    return hasAuthority(opt.requiredAuthority)
  })
)

function buildPageParams() {
  const p = { pageNum: query.pageNum, pageSize: query.pageSize }
  if (query.status !== undefined && query.status !== null && query.status !== '') {
    p.status = query.status
  }
  return p
}

async function fetchList() {
  const isCurrent = listRequests.begin()
  loadError.value = null
  tableLoading.value = true
  try {
    const data = await commentApi.reportPage(buildPageParams())
    if (!isCurrent()) return
    total.value = Number(data?.total ?? 0)
    list.value = Array.isArray(data?.records) ? data.records : []
  } catch (err) {
    if (!isCurrent()) return
    list.value = []
    total.value = 0
    loadError.value = { message: friendlyListError(err) }
  } finally {
    if (!isCurrent()) return
    tableLoading.value = false
    initialComplete.value = true
  }
}

function friendlyListError(err) {
  const status = err?.response?.status
  const dataMsg = err?.response?.data?.msg
  if (status === 502 || status === 503) return '服务暂时不可用（网关或上游异常），请稍后重试。'
  if (status === 504) return '网关超时，请稍后重试。'
  if (!err?.response) return '无法连接服务器，请确认网络或服务是否已启动。'
  return dataMsg || err?.message || '列表加载失败，请重试。'
}

function dismissError() {
  loadError.value = null
}

function retryFetch() {
  fetchList()
}

function onSearch() {
  query.pageNum = 1
  fetchList()
}

function onReset() {
  query.status = undefined
  query.pageNum = 1
  query.pageSize = 10
  fetchList()
}

function onPageChange(p) {
  query.pageNum = p
  fetchList()
}

function onSizeChange(s) {
  query.pageSize = s
  query.pageNum = 1
  fetchList()
}

function labelReportType(v) {
  if (v === undefined || v === null) return '-'
  return reportTypeLabel[v] ?? String(v)
}

function labelStatus(v) {
  if (v === undefined || v === null) return '-'
  return statusLabel[v] ?? String(v)
}

function statusTagType(v) {
  if (v === 0) return 'warning'
  if (v === 1) return 'info'
  if (v === 2) return 'success'
  if (v === 3) return 'danger'
  return ''
}

function portalReportStatusBadgeMod(v) {
  if (v === 0) return 'warning'
  if (v === 1) return 'info'
  if (v === 2) return 'success'
  if (v === 3) return 'danger'
  return 'muted'
}

function labelTargetAudit(value) {
  return ({ 0: '待审核', 1: '已通过', 2: '已驳回' })[value] ?? '—'
}

function canHandle(row) {
  return row.status === 0 || row.status === 1
}

/** 评论原文先显示，所属帖子失败不遮挡评论；两个读取共用当前面板请求序号。 */
async function loadCommentTarget(row, isCurrent, target, error, loading, postLoading) {
  target.value = null
  error.value = null
  loading.value = true
  postLoading.value = false
  try {
    const comment = await publicReadApi.getCommentDetail(row.commentId)
    if (!isCurrent()) return
    if (!comment) error.value = missingReportTarget('评论')
    else target.value = { ...comment, post: null, postError: null }
  } catch (readError) {
    if (isCurrent()) error.value = reportTargetError(readError, '评论')
  } finally {
    if (isCurrent()) loading.value = false
  }
  if (!isCurrent() || !target.value) return
  await loadPostContext(isCurrent, target, postLoading)
}

async function loadPostContext(isCurrent, target, loading) {
  loading.value = true
  target.value.postError = null
  try {
    const post = target.value.contentId ? await publicReadApi.getContentDetail(target.value.contentId) : null
    if (!isCurrent()) return
    target.value.post = post
    if (!post) target.value.postError = missingReportTarget('所属帖子')
  } catch (error) {
    if (isCurrent()) target.value.postError = reportTargetError(error, '所属帖子')
  } finally {
    if (isCurrent()) loading.value = false
  }
}

function retryPostContext(kind) {
  if (kind === 'detail') return loadPostContext(detailRequests.begin(), commentDetail, detailPostLoading)
  return loadPostContext(handleRequests.begin(), handleTargetDetail, handlePostLoading)
}

async function openDetail(row) {
  const isCurrent = detailRequests.begin()
  detailReport.value = row
  drawerVisible.value = true
  await loadCommentTarget(row, isCurrent, commentDetail, detailError, detailLoading, detailPostLoading)
}

function onDetailClosed() {
  if (drawerVisible.value) return
  detailRequests.invalidate()
  detailReport.value = null
  commentDetail.value = null
}

async function openHandle(row, retry = false) {
  const isCurrent = handleRequests.begin()
  if (!hasAuthority('CONTENT_AUDIT')) return
  if (!retry) {
    handleForm.handleResult = handleResultOptions.value[0]?.value ?? null
    handleForm.handleRemark = ''
  }
  currentReport.value = row
  handleVisible.value = true
  await loadCommentTarget(row, isCurrent, handleTargetDetail, handleTargetError, handleTargetLoading, handlePostLoading)
}

async function submitHandle() {
  if (!hasAuthority('CONTENT_AUDIT')) {
    ElMessage.warning('当前账号没有举报处理权限')
    return
  }
  if (!currentReport.value) return
  handleLoading.value = true
  try {
    await commentApi.reportHandle({
      reportId: currentReport.value.id,
      handleResult: handleForm.handleResult,
      handleRemark: handleForm.handleRemark?.trim() || undefined,
    })
    ElMessage.success('处理成功')
    handleVisible.value = false
    await fetchList()
  } finally {
    handleLoading.value = false
  }
}

function onHandleDialogClosed() {
  if (handleVisible.value) return
  handleRequests.invalidate()
  currentReport.value = null
  handleTargetDetail.value = null
}

const showListSkeleton = computed(() => tableLoading.value && !initialComplete.value)

onMounted(() => {
  fetchList()
})
</script>

<template>
  <div class="report-section">
    <el-card shadow="never" class="toolbar-card portal-panel">
      <el-form :inline="true" :model="query" class="filter-form" @submit.prevent="onSearch">
        <el-form-item label="处理状态">
          <el-select v-model="query.status" placeholder="全部" clearable style="width: 140px">
            <el-option label="待处理" :value="0" />
            <el-option label="处理中" :value="1" />
            <el-option label="已处理" :value="2" />
            <el-option label="已驳回" :value="3" />
          </el-select>
        </el-form-item>
        <el-form-item>
          <el-button type="primary" native-type="submit">搜索</el-button>
          <el-button @click="onReset">重置</el-button>
        </el-form-item>
      </el-form>
    </el-card>

    <el-card shadow="never" class="table-card portal-panel">
      <div v-if="loadError" class="list-error-bar" role="status">
        <span class="list-error-text">{{ loadError.message }}</span>
        <div class="list-error-actions">
          <el-button type="primary" link class="list-error-retry" @click="retryFetch">重试</el-button>
          <el-button text class="list-error-dismiss" @click="dismissError">关闭</el-button>
        </div>
      </div>

      <div v-if="showListSkeleton" class="list-skeleton" aria-busy="true" aria-label="加载评论举报列表">
        <el-skeleton :rows="8" animated />
      </div>

      <el-table
        v-show="!showListSkeleton"
        v-loading="tableLoading"
        class="portal-table"
        :data="list"
        row-key="id"
        size="small"
        style="width: 100%"
      >
        <template #empty>
          <TableEmptyState
            v-if="!loadError"
            :icon="ChatLineRound"
            title="暂无符合条件的评论举报"
            description="尝试调整筛选条件后重试。"
          />
          <TableEmptyState
            v-else
            error
            title="列表未展示"
            description="请查看上方提示或使用「重试」。"
          />
        </template>
        <el-table-column prop="id" label="举报ID" width="88" />
        <el-table-column prop="commentId" label="评论ID" width="88" />
        <el-table-column label="举报人ID" width="120">
          <template #default="{ row }">
            {{ row.reporterId }}
          </template>
        </el-table-column>
        <el-table-column label="类型" width="112" align="center">
          <template #default="{ row }">{{ labelReportType(row.reportType) }}</template>
        </el-table-column>
        <el-table-column label="状态" width="120" align="center">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" size="small" class="status-tag">
              <span class="status-tag-inner">
                <el-icon v-if="row.status === 0" :size="14"><Clock /></el-icon>
                <el-icon v-else-if="row.status === 1" :size="14"><Refresh /></el-icon>
                <el-icon v-else-if="row.status === 2" :size="14"><CircleCheck /></el-icon>
                <el-icon v-else-if="row.status === 3" :size="14"><CircleClose /></el-icon>
                {{ labelStatus(row.status) }}
              </span>
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column prop="handleRemark" label="备注" min-width="120" show-overflow-tooltip />
        <el-table-column label="操作" width="200" fixed="right" align="right" header-align="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button type="primary" plain size="small" class="action-detail" @click="openDetail(row)">
                查看详情
              </el-button>
              <el-button v-if="canHandle(row) && hasAuthority('CONTENT_AUDIT')" type="primary" plain size="small" @click="openHandle(row)">
                处理
              </el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>

      <div v-show="!showListSkeleton" class="pager">
        <el-pagination
          :current-page="query.pageNum"
          :page-size="query.pageSize"
          :total="total"
          :page-sizes="[10, 20, 50]"
          layout="total, sizes, prev, pager, next, jumper"
          background
          @current-change="onPageChange"
          @size-change="onSizeChange"
        />
      </div>
    </el-card>

    <el-drawer append-to-body
      v-model="drawerVisible"
      title="评论举报详情"
      size="520px"
      destroy-on-close
      class="portal-drawer"
      @closed="onDetailClosed"
    >
      <el-skeleton v-if="detailLoading" animated :rows="8" />
      <div v-else-if="detailReport" class="portal-detail-stack">
        <div class="portal-detail-summary">
          <div class="portal-detail-summary-icon" aria-hidden="true">
            <el-icon><ChatLineRound /></el-icon>
          </div>
          <div class="portal-detail-summary-main">
            <h3 class="portal-detail-summary-title portal-detail-summary-title--clamp">
              {{ commentDetail?.post?.title || `评论 ${detailReport.commentId}` }}
            </h3>
            <div class="portal-detail-summary-meta">
              <span class="portal-badge portal-badge--muted">举报 {{ detailReport.id }}</span>
              <span class="portal-badge portal-badge--muted">评论 {{ detailReport.commentId }}</span>
              <span class="portal-badge portal-badge--muted">{{ labelReportType(detailReport.reportType) }}</span>
              <span
                class="portal-badge"
                :class="'portal-badge--' + portalReportStatusBadgeMod(detailReport.status)"
              >
                {{ labelStatus(detailReport.status) }}
              </span>
            </div>
            <p class="portal-detail-summary-sub">
              举报人 ID {{ detailReport.reporterId }}·
              {{ detailReport.createTime ?? '—' }}
            </p>
          </div>
        </div>
        <el-descriptions class="portal-details-in-drawer" title="举报与处置" :column="1" border>
          <el-descriptions-item label="备注">{{ detailReport.handleRemark || '—' }}</el-descriptions-item>
        </el-descriptions>
        <template v-if="commentDetail">
          <el-descriptions class="portal-details-in-drawer" title="被举报评论（当前快照）" :column="1" border>
            <el-descriptions-item label="评论正文">
              <pre class="portal-readonly-block">{{ commentDetail.content ?? '—' }}</pre>
            </el-descriptions-item>
            <el-descriptions-item v-if="commentDetail.imageUrls?.length" label="图片">
              <div class="report-target-images">
                <el-image v-for="url in commentDetail.imageUrls" :key="url" :src="url" :preview-src-list="commentDetail.imageUrls" preview-teleported fit="cover" />
              </div>
            </el-descriptions-item>
            <el-descriptions-item label="评论人 ID">{{ commentDetail.userId ?? '—' }}</el-descriptions-item>
            <el-descriptions-item label="审核">{{ labelTargetAudit(commentDetail.auditStatus) }}</el-descriptions-item>
            <el-descriptions-item label="删除状态">{{ Number(commentDetail.isDeleted) === 1 ? '已软删除' : '未删除' }}</el-descriptions-item>
            <el-descriptions-item label="帖子 ID">{{ commentDetail.contentId ?? '—' }}</el-descriptions-item>
            <el-descriptions-item label="关联回答 ID">
              {{ commentDetail.answerId ?? '—' }}
            </el-descriptions-item>
            <el-descriptions-item label="发布时间">{{ commentDetail.createTime ?? '—' }}</el-descriptions-item>
          </el-descriptions>
          <el-descriptions v-if="commentDetail.post" class="portal-details-in-drawer" title="所属帖子上下文" :column="1" border>
            <el-descriptions-item label="标题">{{ commentDetail.post?.title ?? '—' }}</el-descriptions-item>
            <el-descriptions-item label="审核">{{ labelTargetAudit(commentDetail.post.auditStatus) }}</el-descriptions-item>
            <el-descriptions-item label="删除状态">{{ Number(commentDetail.post.isDeleted) === 1 ? '已软删除' : '未删除' }}</el-descriptions-item>
            <el-descriptions-item label="帖子正文">
              <pre class="portal-readonly-block">{{ commentDetail.post?.content ?? '—' }}</pre>
            </el-descriptions-item>
            <el-descriptions-item label="发布者 ID">{{ commentDetail.post?.publishUserId ?? '—' }}</el-descriptions-item>
          </el-descriptions>
          <el-skeleton v-if="detailPostLoading" animated :rows="3" />
          <div v-else-if="commentDetail.postError">
            <el-alert :title="commentDetail.postError.message" type="warning" :closable="false" show-icon />
            <el-button v-if="commentDetail.postError.canRetry" :icon="Refresh" @click="retryPostContext('detail')">重试帖子上下文</el-button>
          </div>
          <el-descriptions
            v-if="commentDetail.relatedAnswer"
            class="portal-details-in-drawer"
            title="被回复的回答（节选）"
            :column="1"
            border
          >
            <el-descriptions-item label="回答 ID">{{ commentDetail.relatedAnswer.answerId }}</el-descriptions-item>
            <el-descriptions-item label="作者 ID">{{ commentDetail.relatedAnswer.userId }}</el-descriptions-item>
            <el-descriptions-item label="正文">
              <pre class="portal-readonly-block">{{ commentDetail.relatedAnswer.content }}</pre>
            </el-descriptions-item>
          </el-descriptions>
        </template>
        <div v-else-if="detailError">
          <el-alert :title="detailError.message" type="warning" :closable="false" show-icon />
          <el-button v-if="detailError.canRetry" :icon="Refresh" @click="openDetail(detailReport)">重试原文</el-button>
        </div>
      </div>
    </el-drawer>

    <el-dialog
      v-model="handleVisible"
      title="处理评论举报"
      width="560px"
      class="portal-dialog-accent"
      destroy-on-close
      @closed="onHandleDialogClosed"
    >
      <template v-if="currentReport">
        <el-descriptions class="portal-details-in-drawer portal-dialog-detail-desc" title="举报工单" :column="1" border>
          <el-descriptions-item label="评论 ID">{{ currentReport.commentId }}</el-descriptions-item>
          <el-descriptions-item label="投诉类型">{{ labelReportType(currentReport.reportType) }}</el-descriptions-item>
          <el-descriptions-item label="举报人">
            {{ currentReport.reporterId }}
          </el-descriptions-item>
          <el-descriptions-item label="举报时间">{{ currentReport.createTime }}</el-descriptions-item>
          <el-descriptions-item label="工单状态">{{ labelStatus(currentReport.status) }}</el-descriptions-item>
        </el-descriptions>
        <div v-loading="handleTargetLoading" class="report-handle-target">
          <template v-if="handleTargetDetail">
            <el-descriptions
              class="portal-details-in-drawer portal-dialog-detail-desc"
              title="被举报评论（当前快照）"
              :column="1"
              border
            >
              <el-descriptions-item label="正文">
                <pre class="portal-readonly-block">{{ handleTargetDetail.content ?? '—' }}</pre>
              </el-descriptions-item>
              <el-descriptions-item v-if="handleTargetDetail.imageUrls?.length" label="图片">
              <div class="report-target-images">
                <el-image v-for="url in handleTargetDetail.imageUrls" :key="url" :src="url" :preview-src-list="handleTargetDetail.imageUrls" preview-teleported fit="cover" />
              </div>
            </el-descriptions-item>
            <el-descriptions-item label="评论人 ID">{{ handleTargetDetail.userId ?? '—' }}</el-descriptions-item>
            <el-descriptions-item label="审核">{{ labelTargetAudit(handleTargetDetail.auditStatus) }}</el-descriptions-item>
            <el-descriptions-item label="删除状态">{{ Number(handleTargetDetail.isDeleted) === 1 ? '已软删除' : '未删除' }}</el-descriptions-item>
            </el-descriptions>
            <el-descriptions
              v-if="handleTargetDetail.post"
              class="portal-details-in-drawer portal-dialog-detail-desc report-handle-post"
              title="帖子上下文"
              :column="1"
              border
            >
              <el-descriptions-item label="标题">{{ handleTargetDetail.post?.title ?? '—' }}</el-descriptions-item>
            <el-descriptions-item label="审核">{{ labelTargetAudit(handleTargetDetail.post.auditStatus) }}</el-descriptions-item>
            <el-descriptions-item label="删除状态">{{ Number(handleTargetDetail.post.isDeleted) === 1 ? '已软删除' : '未删除' }}</el-descriptions-item>
              <el-descriptions-item label="帖子正文">
                <pre class="portal-readonly-block">{{ handleTargetDetail.post?.content ?? '—' }}</pre>
              </el-descriptions-item>
            </el-descriptions>
            <el-skeleton v-if="handlePostLoading" animated :rows="3" />
            <div v-else-if="handleTargetDetail.postError">
              <el-alert :title="handleTargetDetail.postError.message" type="warning" :closable="false" show-icon />
              <el-button v-if="handleTargetDetail.postError.canRetry" :icon="Refresh" @click="retryPostContext('handle')">重试帖子上下文</el-button>
            </div>
          </template>
          <div v-else-if="!handleTargetLoading && handleTargetError" class="report-handle-alert">
            <el-alert :title="handleTargetError.message" type="warning" :closable="false" show-icon />
            <el-button v-if="handleTargetError.canRetry" :icon="Refresh" @click="openHandle(currentReport, true)">重试原文</el-button>
          </div>
        </div>
        <el-form label-width="100px" class="report-handle-form">
          <el-form-item label="处理结果" required>
            <el-radio-group v-model="handleForm.handleResult">
              <el-radio v-for="opt in handleResultOptions" :key="opt.value" :label="opt.value">
                {{ opt.label }}
              </el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="处理备注">
            <el-input
              v-model="handleForm.handleRemark"
              type="textarea"
              :rows="3"
              maxlength="500"
              show-word-limit
              placeholder="可选"
            />
          </el-form-item>
        </el-form>
      </template>
      <template #footer>
        <el-button @click="handleVisible = false">取消</el-button>
        <el-button type="primary" :loading="handleLoading" @click="submitHandle">提交</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<style scoped>
.report-target-images { display: flex; flex-wrap: wrap; gap: 8px; }
.report-target-images .el-image { width: 100px; height: 100px; }
.report-section {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.status-tag-inner {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}

.muted {
  color: var(--el-text-color-placeholder);
}

.reporter-id {
  font-size: 12px;
  font-variant-numeric: tabular-nums;
}

.report-handle-target {
  margin-top: 16px;
}

.report-handle-alert {
  margin-top: 4px;
}

.report-handle-post {
  margin-top: 12px;
}

.report-handle-form {
  margin-top: 16px;
}

:deep(.portal-dialog-detail-desc.el-descriptions) {
  --el-descriptions-table-border: 1px solid var(--admin-border);
  --el-descriptions-item-bordered-label-background: var(--admin-surface-soft);
}
</style>
