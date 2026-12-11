<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'
import { API, api, dateLabel, key } from './api'
import { reload, run, workspace } from './workspace'
import type { Application, ApplicationDraft, ApplicationStatus, Attempt, JobDetail, Snapshot } from './types'

const route = useRoute()
const active = ref<Application | null>(null)
const job = ref<JobDetail | null>(null)
const jobId = ref('')
const editing = ref(true)
const snapshot = ref<Snapshot | null>(null)
const confirmed = ref(false)
const requestKey = ref('')
const mockResult = ref<'submitted' | 'failed' | 'unknown'>('submitted')
const note = ref('')
const manualTime = ref('')
const form = reactive<ApplicationDraft>({
  job_revision_id: '', resume_version_id: '', recipient: '', subject: '', body: '', format: 'pdf',
})
const statuses: Record<ApplicationStatus, string> = {
  draft: '待确认', sending: '发送中', submitted: '已提交给邮件服务',
  failed: '发送失败', unknown: '结果待核对', manual_recorded: '已手工登记',
}
const canEdit = computed(() => active.value?.status === 'draft' || active.value?.status === 'failed')
const canReview = computed(() => active.value && ['submitted', 'manual_recorded', 'unknown'].includes(active.value.status))

function clearPreview() {
  snapshot.value = null
  confirmed.value = false
  requestKey.value = ''
}

function reset() {
  active.value = null
  job.value = null
  jobId.value = ''
  editing.value = true
  note.value = ''
  manualTime.value = ''
  clearPreview()
  Object.assign(form, {
    job_revision_id: '', resume_version_id: '', recipient: '', subject: '', body: '', format: 'pdf',
  })
}

async function selectJob(id: string, revision?: string) {
  job.value = await api<JobDetail>('/jobs/' + id)
  jobId.value = id
  form.job_revision_id = job.value.revisions.some(row => row.id === revision) ? revision! : job.value.current_revision.id
  form.recipient = job.value.email
}

function setActive(record: Application) {
  active.value = record
  editing.value = false
  clearPreview()
  note.value = record.note
}

onMounted(() => {
  if (typeof route.query.job !== 'string') return
  void run(async () => {
    await reload()
    await selectJob(String(route.query.job), typeof route.query.revision === 'string' ? route.query.revision : undefined)
    if (typeof route.query.version === 'string') form.resume_version_id = route.query.version
  })
})

function openApplication(id: string) {
  return run(async () => setActive(await api<Application>('/applications/' + id)))
}

function editDraft() {
  const row = active.value
  if (!row) return
  return run(async () => {
    await selectJob(row.job_id, row.job_revision_id)
    const { job_revision_id, resume_version_id, recipient, subject, body, format } = row
    Object.assign(form, { job_revision_id, resume_version_id, recipient, subject, body, format })
    clearPreview()
    editing.value = true
  })
}

function suggest() {
  if (!job.value) return
  const title = job.value.title
  form.subject ||= title + ' · 简历投递'
  form.body ||= '您好，\n\n我希望申请贵方的' + title + '岗位，随邮件附上我的简历，供您查阅。\n\n感谢您的时间，期待进一步沟通。'
}

function saveDraft() {
  return run(async () => {
    const row = active.value
    const record = await api<Application>('/applications' + (row ? '/' + row.id : ''), row ? 'PATCH' : 'POST',
      row ? { ...form, revision: row.revision } : form)
    setActive(record)
    await reload()
  }, '投递草稿已保存。')
}

function preview() {
  const row = active.value
  if (!row) return
  return run(async () => {
    snapshot.value = await api<Snapshot>('/applications/' + row.id + '/preview', 'POST', { revision: row.revision })
    requestKey.value = key()
    confirmed.value = false
  }, '附件已固定，请核对收件人、正文和附件。')
}

function send() {
  const row = active.value, current = snapshot.value
  if (!row || !current || !confirmed.value) return
  return run(async () => {
    const result = await api<{ application: Application }>('/applications/' + row.id + '/send', 'POST', {
      fingerprint: current.fingerprint, revision: current.revision, request_key: requestKey.value,
      mock_result: mockResult.value,
    })
    setActive(result.application)
    await reload()
  })
}

function record(outcome: 'manual_recorded' | 'submitted' | 'failed') {
  const row = active.value
  if (!row) return
  return run(async () => {
    setActive(await api<Application>('/applications/' + row.id + '/record', 'POST', {
      outcome, revision: row.revision, note: note.value,
      submitted_at: outcome === 'manual_recorded' && manualTime.value ? new Date(manualTime.value).toISOString() : null,
    }))
    await reload()
  }, '投递结果已登记。')
}

function remove() {
  const row = active.value
  if (!row || !window.confirm('删除该投递记录？')) return
  return run(async () => {
    await api('/applications/' + row.id, 'DELETE')
    reset()
    await reload()
  }, '投递记录已删除。')
}

function attachmentUrl(app: Application, preview: Snapshot, attempt?: Attempt): string {
  return API + '/applications/' + app.id + '/attachment?fingerprint=' + preview.fingerprint + (attempt ? '&attempt_id=' + attempt.id : '')
}

const jobUrl = computed(() => workspace.jobs.find(row => row.id === active.value?.job_id)?.url || '')
</script>

<template>
  <section aria-labelledby="applications-title">
    <div class="page-heading">
      <div><h1 id="applications-title">投递记录</h1><p>确认邮件和简历附件，或登记招聘网站上的申请。</p></div>
      <button class="button secondary" type="button" @click="reset">新建投递</button>
    </div>
    <div class="split">
      <div class="stack">
        <section v-if="editing" class="card">
          <div class="card-head"><div><h2>{{ active ? '编辑草稿' : '创建投递草稿' }}</h2><p>为本次投递选定 JD 和简历版本。</p></div></div>
          <form class="stack compact" @submit.prevent="saveDraft">
            <div class="form-grid">
              <label><span>岗位</span>
                <select v-model="jobId" required @change="run(() => selectJob(jobId))">
                  <option value="" disabled>选择岗位</option>
                  <option v-for="row in workspace.jobs" :key="row.id" :value="row.id">{{ row.title }}{{ row.company ? ' · ' + row.company : '' }}</option>
                </select>
              </label>
              <label><span>JD 版本</span>
                <select v-model="form.job_revision_id" required>
                  <option value="" disabled>选择 JD 版本</option>
                  <option v-for="row in job?.revisions ?? []" :key="row.id" :value="row.id">第 {{ row.number }} 版</option>
                </select>
              </label>
              <label><span>简历版本</span>
                <select v-model="form.resume_version_id" required>
                  <option value="" disabled>选择已保存简历</option>
                  <option v-for="row in workspace.versions" :key="row.id" :value="row.id">{{ row.title }}</option>
                </select>
              </label>
              <label><span>附件格式</span>
                <select v-model="form.format"><option value="pdf">PDF</option><option value="docx">DOCX</option></select>
              </label>
            </div>
            <details class="disclosure" open>
              <summary>邮件内容</summary>
              <div class="stack compact">
                <label><span>收件人</span><input v-model="form.recipient" type="email" maxlength="254" placeholder="网页申请时可留空"></label>
                <label><span>邮件主题</span><input v-model="form.subject" maxlength="300"></label>
                <label><span>邮件正文</span><textarea v-model="form.body" rows="6" maxlength="60000" /></label>
                <button type="button" class="button secondary" @click="suggest" :disabled="!job">填入邮件建议</button>
              </div>
            </details>
            <div class="actions">
              <button class="button primary" type="submit">保存投递草稿</button>
              <button v-if="active" type="button" class="button secondary" @click="editing = false">取消</button>
            </div>
          </form>
        </section>

        <template v-else-if="active">
          <section class="card">
            <div class="card-head">
              <div><h2>{{ active.job_title }}</h2><p>{{ active.company }}{{ active.company ? ' · ' : '' }}{{ active.channel === 'web' ? '网页申请' : '邮件投递' }}</p></div>
              <span :class="['status', active.status]">{{ statuses[active.status] }}</span>
            </div>
            <dl class="facts">
              <div><dt>简历版本</dt><dd>{{ workspace.versions.find(row => row.id === active?.resume_version_id)?.title }}</dd></div>
              <div v-if="active.recipient"><dt>收件人</dt><dd>{{ active.recipient }}</dd></div>
              <div v-if="active.submitted_at"><dt>提交时间</dt><dd>{{ dateLabel(active.submitted_at) }}</dd></div>
              <div v-if="active.note"><dt>备注</dt><dd class="pre">{{ active.note }}</dd></div>
            </dl>
            <div class="actions">
              <button v-if="canEdit" type="button" class="button primary" @click="preview">预览邮件与附件</button>
              <button v-if="canEdit" type="button" class="button secondary" @click="editDraft">编辑草稿</button>
              <button type="button" class="button secondary" @click="openApplication(active.id)">刷新状态</button>
              <RouterLink v-if="canReview" class="button secondary" :to="{ path: '/reviews', query: { application: active.id } }">导入真实面试记录</RouterLink>
              <button type="button" class="text-button danger" @click="remove">删除记录</button>
            </div>
          </section>

          <section v-if="snapshot && canEdit" class="card">
            <div class="card-head"><div><h2>最终发送预览</h2><p>{{ snapshot.job_title }} · {{ snapshot.resume_title }}</p></div></div>
            <dl class="facts">
              <div><dt>收件人</dt><dd>{{ snapshot.recipient }}</dd></div>
              <div><dt>主题</dt><dd>{{ snapshot.subject }}</dd></div>
              <div><dt>正文</dt><dd class="pre">{{ snapshot.body }}</dd></div>
              <div><dt>附件</dt><dd><a :href="attachmentUrl(active, snapshot)">{{ snapshot.filename }}</a></dd></div>
            </dl>
            <form class="stack compact" @submit.prevent="send">
              <label v-if="active.mail_mode === 'mock'"><span>模拟发送结果</span>
                <select v-model="mockResult"><option value="submitted">服务已接收</option><option value="unknown">结果待核对</option><option value="failed">发送失败</option></select>
              </label>
              <label class="check-label"><input v-model="confirmed" type="checkbox"><span>我确认预览中的收件人、正文和附件。</span></label>
              <div class="actions"><button class="button primary" type="submit" :disabled="!confirmed">{{ active.mail_mode === 'mock' ? '确认模拟发送' : '确认发送' }}</button></div>
            </form>
          </section>

          <section v-if="active.status === 'draft' && !active.attempts?.length" class="card">
            <div class="card-head"><div><h2>登记网页申请</h2><p>在招聘网站完成申请后，记录实际投递时间。</p></div></div>
            <form class="stack compact" @submit.prevent="record('manual_recorded')">
              <div v-if="jobUrl" class="actions"><a class="button secondary" :href="jobUrl" target="_blank" rel="noopener noreferrer">打开招聘页面</a></div>
              <label><span>投递时间</span><input v-model="manualTime" type="datetime-local"></label>
              <label><span>备注</span><textarea v-model="note" rows="3" maxlength="60000" /></label>
              <button class="button secondary" type="submit">登记已投递</button>
            </form>
          </section>

          <section v-if="active.status === 'unknown'" class="card">
            <div class="card-head"><div><h2>核对发送结果</h2><p>使用发送记录中的 Message-ID 检查发件记录或邮件服务回执。</p></div></div>
            <div class="stack compact">
              <label><span>核对备注</span><textarea v-model="note" rows="3" maxlength="60000" /></label>
              <div class="actions">
                <button class="button primary" type="button" @click="record('submitted')">确认已提交</button>
                <button class="button secondary" type="button" @click="record('failed')">确认未提交</button>
              </div>
            </div>
          </section>

          <section v-if="active.attempts?.length" class="card">
            <div class="card-head"><h2>发送记录</h2></div>
            <div v-for="attempt in active.attempts" :key="attempt.id" class="attempt">
              <strong>{{ statuses[attempt.status] }}</strong>
              <p>{{ attempt.result }} · {{ dateLabel(attempt.created_at) }}</p>
              <code>{{ attempt.message_id }}</code>
              <a :href="attachmentUrl(active, attempt.snapshot, attempt)">{{ attempt.snapshot.filename }}</a>
            </div>
          </section>
        </template>
      </div>

      <aside class="card collection">
        <div class="card-head"><div><h2>全部投递</h2><p>{{ workspace.applications.length }} 条记录</p></div></div>
        <p v-if="!workspace.applications.length" class="empty">已保存的草稿和投递结果会显示在这里。</p>
        <ul v-else class="record-list">
          <li v-for="row in workspace.applications" :key="row.id">
            <button type="button" class="record-button" :aria-current="active?.id === row.id ? 'true' : undefined" @click="openApplication(row.id)">
              <strong>{{ row.job_title }}</strong><small>{{ statuses[row.status] }} · {{ dateLabel(row.created_at) }}</small>
            </button>
          </li>
        </ul>
      </aside>
    </div>
  </section>
</template>
