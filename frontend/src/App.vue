<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useRoute } from 'vue-router'
import { reload, run, workspace } from './workspace'

const route = useRoute()

const navigation = [
  { to: '/resumes', label: '简历库', icon: 'resume' },
  { to: '/jobs', label: '岗位与优化', icon: 'job' },
  { to: '/applications', label: '投递记录', icon: 'mail' },
  { to: '/reviews', label: '模拟面试与复盘', icon: 'interview' },
] as const

const currentTitle = computed(() =>
  navigation.find(item => route.path.startsWith(item.to))?.label ?? '求职工作台',
)

const modelLabel = computed(() => {
  if (!workspace.modelMode) return ''
  if (workspace.modelMode === 'mock') return '模拟模型'
  if (workspace.modelMode === 'qwen') return '百炼模型'
  return workspace.modelMode.toUpperCase() + ' 模型'
})

onMounted(() => {
  if (!workspace.busy) void run(reload)
})
</script>

<template>
  <div class="shell">
    <aside class="sidebar">
      <RouterLink to="/resumes" class="brand">
        <span class="brand-mark" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
            <path d="M12 3l8 4.5v9L12 21l-8-4.5v-9L12 3z" />
            <path d="M12 12l8-4.5M12 12v9M12 12L4 7.5" />
          </svg>
        </span>
        <span class="brand-copy">
          <strong>伯乐</strong>
          <small>AI 求职工作台</small>
        </span>
      </RouterLink>

      <nav class="nav" aria-label="工作台导航">
        <RouterLink v-for="item in navigation" :key="item.to" :to="item.to">
          <span class="nav-mark" aria-hidden="true">
            <svg v-if="item.icon === 'resume'" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z" />
              <polyline points="14 2 14 8 20 8" />
              <line x1="8" y1="13" x2="16" y2="13" />
              <line x1="8" y1="17" x2="13" y2="17" />
            </svg>
            <svg v-else-if="item.icon === 'job'" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <rect x="2" y="7" width="20" height="14" rx="2" />
              <path d="M16 7V5a2 2 0 0 0-2-2h-4a2 2 0 0 0-2 2v2" />
              <line x1="12" y1="12" x2="12" y2="16" />
              <line x1="10" y1="14" x2="14" y2="14" />
            </svg>
            <svg v-else-if="item.icon === 'mail'" viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <line x1="22" y1="2" x2="11" y2="13" />
              <polygon points="22 2 15 22 11 13 2 9 22 2" />
            </svg>
            <svg v-else viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
              <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
              <line x1="8" y1="9" x2="16" y2="9" />
              <line x1="8" y1="13" x2="13" y2="13" />
            </svg>
          </span>
          <span>{{ item.label }}</span>
        </RouterLink>
      </nav>

      <div class="sidebar-footer">
        <div class="sidebar-stat">
          <span>简历版本</span><strong>{{ workspace.versions.length }}</strong>
        </div>
        <div class="sidebar-stat">
          <span>跟踪岗位</span><strong>{{ workspace.jobs.length }}</strong>
        </div>
        <div class="sidebar-stat">
          <span>面试记录</span><strong>{{ workspace.interviews.length }}</strong>
        </div>
      </div>
    </aside>

    <main id="main" class="main">
      <header class="topbar">
        <div class="topbar-title">
          <span class="crumb-root">个人工作台</span>
          <span class="crumb-sep" aria-hidden="true">/</span>
          <strong>{{ currentTitle }}</strong>
        </div>
        <div class="mode-strip" v-if="workspace.modelMode">
          <span class="mode-pill">
            <i class="status-dot" :class="{ live: workspace.modelMode !== 'mock' }" />
            {{ modelLabel }}
          </span>
          <span class="mode-pill">
            <i class="status-dot" :class="{ live: workspace.mailMode !== 'mock' }" />
            {{ workspace.mailMode === 'mock' ? '模拟邮件' : 'SMTP 邮件' }}
          </span>
        </div>
      </header>

      <div class="workspace">
        <div v-if="workspace.error" class="message error" role="alert">
          <span>{{ workspace.error }}</span>
          <button class="text-button" @click="workspace.error = ''">关闭</button>
        </div>
        <div v-if="workspace.notice" class="message success" role="status">
          <span>{{ workspace.notice }}</span>
          <button class="text-button" @click="workspace.notice = ''">关闭</button>
        </div>
        <div v-if="workspace.busy" class="loading" role="status">
          <span class="spinner" aria-hidden="true" />
          <span>正在处理请求，模型生成可能需要数秒，请稍候…</span>
        </div>
        <fieldset class="view" :disabled="workspace.busy">
          <RouterView />
        </fieldset>
      </div>
    </main>
  </div>
</template>
