<script setup lang="ts">
import { computed, ref } from 'vue'
import { API, api, clone, dateLabel, key } from './api'
import { reload, run, workspace } from './workspace'
import ResumeEditor from './ResumeEditor.vue'
import ResumePaper from './ResumePaper.vue'
import type { ResumeContent, SourceDetail, VersionDetail } from './types'

const importType = ref<'file' | 'text'>('file')
const file = ref<File | null>(null)
const pasted = ref('')
const source = ref<SourceDetail | null>(null)
const active = ref<VersionDetail | null>(null)
const editing = ref(false)
const draft = ref<ResumeContent>({ sections: [] })
const title = ref('')
const fallback = ref('')
const versions = computed(() => workspace.versions.filter(row => row.source_id === source.value?.id))

function loadSource() {
  return run(async () => {
    if (importType.value === 'file' && !file.value) throw new Error('请选择简历文件。')
    if (importType.value === 'text' && !pasted.value.trim()) throw new Error('请粘贴简历原文。')
    const form = new FormData()
    if (importType.value === 'file' && file.value) form.set('file', file.value)
    else form.set('text', pasted.value)
    openSource(await api<SourceDetail>('/resume-sources', 'POST', form))
    await reload()
  }, '已导入，请核对并保存简历版本。')
}

function openSource(record: SourceDetail) {
  source.value = record
  active.value = null
  editing.value = true
  draft.value = clone(record.preview)
  fallback.value = record.text
  title.value = record.name.replace(/\.(pdf|docx)$/i, '').slice(0, 180)
}

function showSource(id: string) {
  return run(async () => openSource(await api<SourceDetail>('/resume-sources/' + id)))
}

function showVersion(id: string) {
  return run(async () => {
    const record = await api<VersionDetail>('/resume-versions/' + id)
    source.value = await api<SourceDetail>('/resume-sources/' + record.source_id)
    active.value = record
    editing.value = false
  })
}

function fillFallback() {
  const lines = fallback.value.split(/\r?\n/).map(line => line.trim()).filter(Boolean)
  if (lines.length > 500 || fallback.value.length > 60000) {
    workspace.error = '请将简历控制在 500 个条目、60,000 字以内。'
    return
  }
  draft.value = { sections: lines.length ? [{
    id: key(), kind: 'other', title: '简历正文',
    items: lines.flatMap(text => (text.match(/[\s\S]{1,2000}/gu) || []).map(part => ({ id: key(), text: part }))),
  }] : [] }
}

function copyVersion() {
  if (!active.value) return
  title.value = (active.value.title + ' · 修订').slice(0, 180)
  draft.value = clone(active.value.content)
  editing.value = true
}

function save() {
  if (!source.value) return
  return run(async () => {
    active.value = await api<VersionDetail>('/resume-versions', 'POST', {
      source_id: source.value?.id, parent_id: active.value?.id ?? null,
      job_revision_id: active.value?.job_revision_id ?? null,
      title: title.value, content: draft.value,
    })
    editing.value = false
    await reload()
  }, '简历版本已保存。')
}

function remove(kind: 'resume-sources' | 'resume-versions', id: string, label: string) {
  if (!window.confirm('删除「' + label + '」？')) return
  return run(async () => {
    await api('/' + kind + '/' + id, 'DELETE')
    active.value = null
    editing.value = false
    if (kind === 'resume-sources') source.value = null
    await reload()
  }, '已删除。')
}
</script>

<template>
  <section aria-labelledby="resume-title">
    <div class="page-heading">
      <div><h1 id="resume-title">简历库</h1><p>导入原始简历，核对栏目，再保存可用于岗位优化的版本。</p></div>
      <RouterLink class="button secondary" to="/jobs">岗位与优化</RouterLink>
    </div>

    <div class="split">
      <div class="stack">
        <section class="card import-card">
          <div class="card-head"><div><h2>导入简历</h2><p>支持 PDF、DOCX，或直接粘贴原文。</p></div></div>
          <div class="segmented" aria-label="导入方式">
            <button type="button" :aria-pressed="importType === 'file'" @click="importType = 'file'">上传文件</button>
            <button type="button" :aria-pressed="importType === 'text'" @click="importType = 'text'">粘贴文本</button>
          </div>
          <form class="stack compact" @submit.prevent="loadSource">
            <label v-if="importType === 'file'" class="file-field">
              <span>选择简历文件</span>
              <input type="file" accept=".pdf,.docx" required @change="file = ($event.target as HTMLInputElement).files?.[0] ?? null">
              <small>单个文件最大 10 MB。扫描件可在导入后补录文本。</small>
            </label>
            <label v-else><span>简历原文</span><textarea v-model="pasted" rows="6" maxlength="60000" required placeholder="粘贴姓名、工作经历、项目经历和技能等内容" /></label>
            <button class="button primary" type="submit">导入并核对</button>
          </form>
        </section>

        <section v-if="source && (editing || active)" class="card">
          <div class="card-head"><div>
            <h2>{{ editing ? '编辑简历' : active?.title }}</h2>
            <p>{{ active ? '版本 ' + dateLabel(active.created_at) : source.name }}</p>
          </div></div>

          <form v-if="editing" class="stack compact" @submit.prevent="save">
            <div v-if="source.status === 'needs_text' && !active" class="message note">
              暂未得到栏目预览。请粘贴可复制的原文，或手工添加栏目。
              <label><span>补录原文</span><textarea v-model="fallback" rows="5" maxlength="60000" /></label>
              <button type="button" class="button secondary" @click="fillFallback">填入简历正文</button>
            </div>
            <label><span>版本名称</span><input v-model="title" maxlength="180" required></label>
            <ResumeEditor v-model="draft" />
            <div class="actions"><button class="button primary" type="submit" :disabled="!draft.sections.length">保存为新版本</button></div>
          </form>

          <template v-else-if="active">
            <div class="actions">
              <button type="button" class="button secondary" @click="copyVersion">编辑并另存</button>
              <a class="button secondary" :href="API + '/resume-versions/' + active.id + '/export?format=pdf'">下载 PDF</a>
              <a class="button secondary" :href="API + '/resume-versions/' + active.id + '/export?format=docx'">下载 DOCX</a>
              <button type="button" class="text-button danger" @click="remove('resume-versions', active.id, active.title)">删除版本</button>
            </div>
            <ResumePaper :content="active.content" />
          </template>
        </section>
      </div>

      <aside class="stack">
        <section class="card collection">
          <div class="card-head"><div><h2>原始简历</h2><p>{{ workspace.sources.length }} 份来源</p></div></div>
          <p v-if="!workspace.sources.length" class="empty">导入后，原始简历会保存在这里。</p>
          <ul v-else class="record-list">
            <li v-for="record in workspace.sources" :key="record.id">
              <button type="button" class="record-button" :aria-current="source?.id === record.id ? 'true' : undefined" @click="showSource(record.id)">
                <strong>{{ record.name }}</strong><small>{{ record.kind.toUpperCase() }} · {{ dateLabel(record.created_at) }}</small>
              </button>
            </li>
          </ul>
          <div v-if="source" class="actions">
            <a class="text-button" :href="API + '/resume-sources/' + source.id + '/original'">下载所选原始简历</a>
            <button type="button" class="text-button danger" @click="remove('resume-sources', source.id, source.name + '及其版本')">删除所选来源</button>
          </div>
        </section>

        <section class="card collection">
          <div class="card-head"><div><h2>已保存版本</h2><p>{{ source ? source.name : '全部简历' }}</p></div></div>
          <p v-if="!(source ? versions : workspace.versions).length" class="empty">核对简历后即可保存第一个版本。</p>
          <ul v-else class="record-list">
            <li v-for="version in (source ? versions : workspace.versions)" :key="version.id">
              <button type="button" class="record-button" :aria-current="active?.id === version.id ? 'true' : undefined" @click="showVersion(version.id)">
                <strong>{{ version.title }}</strong>
                <small>{{ version.parent_id ? '派生版本' : '基础版本' }} · {{ dateLabel(version.created_at) }}</small>
              </button>
            </li>
          </ul>
        </section>
      </aside>
    </div>
  </section>
</template>
