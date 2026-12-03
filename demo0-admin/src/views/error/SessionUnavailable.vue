<script setup>
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '../../stores/user'
import { resolveAdminRedirect } from '../../utils/admin-session'

const route = useRoute()
const router = useRouter()
const store = useUserStore()
const loading = ref(false)
async function retry() {
  loading.value = true
  try { await router.replace(resolveAdminRedirect(route.query.redirect)) }
  finally { loading.value = false }
}
function changeAccount() {
  store.clearSession()
  router.replace({ name: 'Login', query: { redirect: resolveAdminRedirect(route.query.redirect) } })
}
</script>

<template>
  <main class="session-recovery">
    <el-result icon="warning" title="权限读取失败" sub-title="服务暂时不可用，已保留登录信息。恢复后点击重试即可继续。">
      <template #extra>
        <el-button type="primary" :loading="loading" @click="retry">重试</el-button>
        <el-button @click="changeAccount">更换账号</el-button>
      </template>
    </el-result>
  </main>
</template>

<style scoped>
.session-recovery { min-height: 100vh; display: grid; place-items: center; }
</style>
