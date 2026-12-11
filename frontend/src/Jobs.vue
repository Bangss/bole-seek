<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { api, clone, dateLabel } from './api'
import { reload, run, workspace } from './workspace'
import ResumeEditor from './ResumeEditor.vue'
import ResumePaper from './ResumePaper.vue'
import type { Change, JobDetail, JobDraft, Optimization, ResumeContent, VersionDetail } from './types'

const blankJob = (): JobDraft => ({ title: '', company: '', email: '', url: '', jd: '' })
const form = reactive(blankJob())
const job = ref<JobDetail | null>(null)
const edit = ref(true)
const jdId = ref('')
const versionId = ref('')
const original = ref<VersionDetail | null>(null)
const optimization = ref<Optimization | null>(null)
const past = ref<Optimization[]>([])
const draft = ref<ResumeContent>({ sections: [] })
const selected = ref(new Set<string>())
const title = ref('')
const saved = ref<VersionDetail | null>(null)
const revision = computed(() => job.value?.revisions.find(record => record.id === jdId.value))
const statuses = { supported: '有简历证据', adjacent: '可用相近经历说明', missing: '待补充' }

function resetOptimization() {
  optimization.value = null
  original.value = null
  saved.value = null
}

function newJob() {
  job.value = null
  edit.value = true
  jdId.value = ''
  past.value = []
  Object.assign(form, blankJob())
  resetOptimization()
}

function display(record: JobDetail) {
  job.value = record
  edit.value = false
  jdId.value = record.current_revision.id
  Object.assign(form, {
    title: record.title, company: record.company, email: record.email, url: record.url,
    jd: record.current_revision.jd,
  })
  if (!versionId.value) versionId.value = workspace.versions[0]?.id ?? ''
  resetOptimization()
}

function openJob(id: string) {
  return run(async () => {
    display(await api<JobDetail>('/jobs/' + id))
    past.value = await api<Optimization[]>('/jobs/' + id + '/resume-optimizations')
  })
}

function saveJob() {
  return run(async () => {
    const id = job.value?.id
    const record = await api<JobDetail>('/jobs' + (id ? '/' + id : ''), id ? 'PATCH' : 'POST', form)
    display(record)
    past.value = await api<Optimization[]>('/jobs/' + record.id + '/resume-optimizations')
    await reload()
    if (!workspace.versions.some(row => row.id === versionId.value)) versionId.value = workspace.versions[0]?.id ?? ''
  }, '岗位已保存。')
}

function deleteJob() {
  const record = job.value
  if (!record || !window.confirm('删除岗位「' + record.title + '」及其匹配记录？')) return
  return run(async () => {
    await api('/jobs/' + record.id, 'DELETE')
    newJob()
    await reload()
  }, '岗位已删除。')
}

async function loadResult(result: Optimization) {
  const version = await api<VersionDetail>('/resume-versions/' + result.resume_version_id)
  versionId.value = result.resume_version_id
  jdId.value = result.job_revision_id
  optimization.value = result
  original.value = version
  selected.value = new Set()
  draft.value = clone(version.content)
  title.value = (job.value?.title + ' · ' + version.title).slice(0, 180)
  saved.value = null
}

function generate() {
  const record = job.value
  if (!record) return
  return run(async () => {
    const result = await api<Optimization>('/jobs/' + record.id + '/resume-optimizations', 'POST', {
      resume_version_id: versionId.value, job_revision_id: jdId.value,
    })
    past.value = [result, ...past.value]
    await loadResult(result)
  }, '匹配和修改建议已生成。')
}

function toggle(change: Change, checked: boolean) {
  const section = draft.value.sections.find(section => section.items.some(item => item.id === change.item_id))
  const item = section?.items.find(item => item.id === change.item_id)
  if (!section || !item) return
  if (checked) {
    selected.value.add(change.item_id)
    if (item.text === change.original) item.text = change.text
  } else {
    selected.value.delete(change.item_id)
    if (item.text === change.text) item.text = change.original
  }
  const previous = original.value?.content.sections.find(entry => entry.id === section.id)
  const order = new Map(previous?.items.map((entry, index) => [entry.id, index]))
  section.items.sort((a, b) => Number(selected.value.has(b.id)) - Number(selected.value.has(a.id))
    || (order.get(a.id) ?? Number.MAX_SAFE_INTEGER) - (order.get(b.id) ?? Number.MAX_SAFE_INTEGER))
  saved.value = null
}

function saveVersion() {
  if (!original.value || !optimization.value) return
  return run(async () => {
    saved.value = await api<VersionDetail>('/resume-versions', 'POST', {
      source_id: original.value?.source_id, parent_id: original.value?.id,
      job_revision_id: optimization.value?.job_revision_id, title: title.value, content: draft.value,
    })
    await reload()
  }, '目标岗位简历版本已保存。')
}
</script>

<template>
  <section aria-labelledby="job-title">
    <div class="page-heading">
      <div><h1 id="job-title">岗位与优化</h1><p>用同一份基础简历匹配不同岗位，逐项核对证据和修改。</p></div>
      <button type="button" class="button secondary" @click="newJob">新建岗位</button>
    </div>

    <div class="split wide-left">
      <div class="stack">
        <section v-if="edit" class="card">
          <div class="card-head"><h2>{{ job ? '编辑岗位' : '录入岗位' }}</h2></div>
          <form class="stack compact" @submit.prevent="saveJob">
            <div class="form-grid">
              <label><span>岗位名称</span><input v-model="form.title" placeholder="例如 Java 开发工程师" maxlength="180" required></label>
              <label><span>公司</span><input v-model="form.company" maxlength="180"></label>
              <label><span>招聘页链接</span><input v-model="form.url" type="url" maxlength="2048"></label>
              <label><span>投递邮箱</span><input v-model="form.email" type="email" maxlength="254"></label>
            </div>
            <label><span>岗位描述（JD）</span><textarea v-model="form.jd" rows="7" maxlength="60000" required placeholder="粘贴职位职责与任职要求" /></label>
            <div class="actions"><button class="button primary" type="submit">保存岗位</button><button v-if="job" type="button" class="button secondary" @click="edit = false">取消</button></div>
          </form>
        </section>

        <template v-else-if="job">
          <section class="card">
            <div class="card-head">
              <div><h2>{{ job.title }}</h2><p v-if="job.company">{{ job.company }}</p></div>
              <button class="button secondary" type="button" @click="edit = true">编辑岗位</button>
            </div>
            <form class="stack compact" @submit.prevent="generate">
              <div class="form-grid">
                <label><span>JD 版本</span>
                  <select v-model="jdId" required @change="resetOptimization">
                    <option v-for="row in job.revisions" :key="row.id" :value="row.id">第 {{ row.number }} 版 · {{ dateLabel(row.created_at) }}</option>
                  </select>
                </label>
                <label><span>源简历版本</span>
                  <select v-model="versionId" required @change="resetOptimization">
                    <option value="" disabled>选择已保存简历</option>
                    <option v-for="row in workspace.versions" :key="row.id" :value="row.id">{{ row.title }}</option>
                  </select>
                </label>
              </div>
              <details v-if="revision" class="disclosure"><summary>查看所选 JD 原文</summary><p class="pre">{{ revision.jd }}</p></details>
              <div class="actions">
                <button class="button primary" type="submit" :disabled="!versionId || !jdId">生成匹配与优化建议</button>
                <RouterLink class="button secondary" v-if="!workspace.versions.length" to="/resumes">导入简历</RouterLink>
                <button type="button" class="text-button danger" @click="deleteJob">删除岗位</button>
              </div>
            </form>
          </section>
        </template>
      </div>

      <aside class="stack">
        <section class="card collection">
          <div class="card-head"><div><h2>已保存岗位</h2><p>{{ workspace.jobs.length }} 个岗位</p></div></div>
          <p v-if="!workspace.jobs.length" class="empty">保存岗位后，可在这里查看 JD 历史。</p>
          <ul v-else class="record-list">
            <li v-for="row in workspace.jobs" :key="row.id">
              <button class="record-button" type="button" :aria-current="job?.id === row.id ? 'true' : undefined" @click="openJob(row.id)">
                <strong>{{ row.title }}</strong><small>{{ row.company || '公司未填写' }} · JD 第 {{ row.current_revision.number }} 版</small>
              </button>
            </li>
          </ul>
        </section>
        <section v-if="job && past.length" class="card collection">
          <div class="card-head"><h2>匹配历史</h2></div>
          <ul class="record-list">
            <li v-for="row in past" :key="row.id">
              <button type="button" class="record-button" :aria-current="optimization?.id === row.id ? 'true' : undefined" @click="run(() => loadResult(row))">
                <strong>{{ workspace.versions.find(version => version.id === row.resume_version_id)?.title || '历史简历' }}</strong>
                <small>JD 第 {{ job.revisions.find(rev => rev.id === row.job_revision_id)?.number }} 版 · {{ dateLabel(row.created_at) }}</small>
              </button>
            </li>
          </ul>
        </section>
      </aside>
    </div>

    <section v-if="optimization && original" class="card output" aria-labelledby="matches">
      <div class="card-head"><div><h2 id="matches">匹配与简历对照</h2><p>{{ optimization.model === 'mock' ? '模拟模型' : optimization.model }} · {{ original.title }} · JD 第 {{ revision?.number }} 版</p></div></div>
      <div class="results">
        <article v-for="(item, index) in optimization.result.matches" :key="index" class="match">
          <div class="match-heading"><h3>{{ item.requirement }}</h3><span :class="['status', item.status]">{{ statuses[item.status] }}</span></div>
          <p>{{ item.note }}</p>
          <blockquote v-for="evidence in item.evidence" :key="evidence.item_id">{{ evidence.quote }}</blockquote>
        </article>
      </div>
      <h3>修改建议</h3>
      <p v-if="!optimization.result.changes.length" class="empty">当前没有可依据原文的自动修改，可在完整草稿中手工编辑。</p>
      <div v-else class="suggestions">
        <article v-for="change in optimization.result.changes" :key="change.item_id" class="suggestion">
          <label class="check-label">
            <input type="checkbox" :checked="selected.has(change.item_id)" @change="toggle(change, ($event.target as HTMLInputElement).checked)">
            <strong>接受建议 · {{ change.requirement }}</strong>
          </label>
          <p>{{ change.reason }}</p>
          <div class="comparison">
            <div><small>原文与依据</small><p class="pre">{{ change.original }}</p></div>
            <div><small>调整后的条目</small><p class="pre">{{ change.text }}</p></div>
          </div>
        </article>
      </div>
      <form class="stack compact" @submit.prevent="saveVersion">
        <div class="comparison">
          <div><h3>原始版本</h3><ResumePaper :content="original.content" /></div>
          <div><h3>完整草稿预览</h3><ResumePaper :content="draft" /></div>
        </div>
        <details class="disclosure"><summary>手工编辑完整草稿</summary><ResumeEditor v-model="draft" /></details>
        <label><span>目标版本名称</span><input v-model="title" maxlength="180" required></label>
        <div class="actions">
          <button class="button primary" type="submit" :disabled="!draft.sections.length">保存目标岗位简历</button>
          <RouterLink v-if="saved" class="button secondary" :to="{ path: '/applications', query: { job: job?.id, revision: saved.job_revision_id, version: saved.id } }">使用已保存版本创建投递</RouterLink>
        </div>
      </form>
    </section>
  </section>
</template>
