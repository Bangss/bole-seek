<script setup lang="ts">
import { computed, nextTick, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api, dateLabel } from './api'
import { reload, run, workspace } from './workspace'
import type { Application, InterviewDetail, InterviewFocus, JobDetail, Report, Turn } from './types'

const route = useRoute()
const mode = ref<'simulate' | 'import'>('simulate')
const active = ref<InterviewDetail | null>(null)
const report = ref<Report | null>(null)
const job = ref<JobDetail | null>(null)
const jobId = ref('')
const applicationId = ref('')
const jdId = ref('')
const versionId = ref('')
const maxTurns = ref(5)
const focus = ref<InterviewFocus>('comprehensive')
const answerDraft = ref('')
const source = ref<'notes' | 'transcript'>('notes')
const notes = ref('')
const turns = ref<Turn[]>([])

const historical = computed(() =>
  workspace.applications.filter(row => ['submitted', 'unknown', 'manual_recorded'].includes(row.status)),
)
const focusLabels: Record<InterviewFocus, string> = {
  comprehensive: '综合考察',
  project: '项目深挖',
  technical: '底层原理',
  system_design: '系统设计',
}
const dimensions = [
  ['relevance', '岗位相关性'],
  ['structure', '表达结构'],
  ['evidence', '证据具体程度'],
  ['accuracy', '技术准确性'],
] as const

const isSimulating = computed(() =>
  active.value?.source === 'simulated' && active.value.simulation_status === 'in_progress',
)
const pendingTurn = computed(() => {
  if (!isSimulating.value || !active.value?.turns.length) return null
  const last = active.value.turns[active.value.turns.length - 1]
  return last && !last.answer.trim() ? last : null
})
const progressPercent = computed(() => {
  if (!active.value || active.value.source !== 'simulated') return 0
  const total = active.value.max_turns || 5
  return Math.min(100, Math.round((active.value.answered_count / total) * 100))
})

function reset(nextMode: 'simulate' | 'import' = 'simulate') {
  mode.value = nextMode
  active.value = null
  report.value = null
  job.value = null
  applicationId.value = ''
  jobId.value = ''
  jdId.value = ''
  versionId.value = ''
  answerDraft.value = ''
  source.value = 'notes'
  notes.value = ''
  turns.value = []
  if (workspace.versions.length) versionId.value = workspace.versions[0]!.id
  if (workspace.jobs.length) void run(() => selectJob(workspace.jobs[0]!.id))
}

async function selectJob(id: string) {
  if (!id) return
  job.value = await api<JobDetail>('/jobs/' + id)
  jobId.value = id
  jdId.value = job.value.current_revision.id
}

async function selectHistory(id: string) {
  if (!id) return
  const record = await api<Application>('/applications/' + id)
  await selectJob(record.job_id)
  jdId.value = record.job_revision_id
  versionId.value = record.resume_version_id
}

onMounted(() => {
  const id = route.query.application
  if (typeof id === 'string') {
    mode.value = 'import'
    void run(async () => {
      await reload()
      applicationId.value = id
      await selectHistory(id)
    })
    return
  }
  void run(async () => {
    if (!workspace.jobs.length && !workspace.versions.length) await reload()
    if (!versionId.value && workspace.versions.length) versionId.value = workspace.versions[0]!.id
    if (!jobId.value && workspace.jobs.length) await selectJob(workspace.jobs[0]!.id)
  })
})

function scrollToBottom() {
  void nextTick(() => {
    document.getElementById('interview-bottom')?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  })
}

function startSimulation() {
  if (!jdId.value || !versionId.value) return
  return run(async () => {
    active.value = await api<InterviewDetail>('/interviews/simulate', 'POST', {
      job_revision_id: jdId.value,
      resume_version_id: versionId.value,
      max_turns: maxTurns.value,
      focus: focus.value,
    })
    report.value = null
    answerDraft.value = ''
    await reload()
    scrollToBottom()
  }, '模拟面试已开始，请作答第 1 题。')
}

function submitAnswer() {
  const current = active.value
  if (!current || !answerDraft.value.trim()) return
  const text = answerDraft.value.trim()
  return run(async () => {
    active.value = await api<InterviewDetail>('/interviews/' + current.id + '/answer', 'POST', {
      answer: text,
    })
    answerDraft.value = ''
    await reload()
    scrollToBottom()
  }, active.value?.simulation_status === 'completed' ? '全部轮次已完成，可生成综合复盘报告。' : '已生成即时点评并提出下一题。')
}

function onAnswerKeydown(event: KeyboardEvent) {
  if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
    event.preventDefault()
    void submitAnswer()
  }
}

function finishSimulation() {
  const current = active.value
  if (!current || !window.confirm('确认提前结束本次模拟面试？已回答的问题将保留并可用于生成复盘报告。')) return
  return run(async () => {
    active.value = await api<InterviewDetail>('/interviews/' + current.id + '/finish', 'POST')
    answerDraft.value = ''
    await reload()
  }, '模拟面试已结束，可点击生成综合复盘报告。')
}

function breakDown() {
  const entries: Turn[] = []
  let current: Turn | undefined
  const question = /^(?:Q(?:\d+)?[:：.]|问(?:题|\d+)?[:：]|面试官[:：])\s*/i
  const answer = /^(?:A(?:\d+)?[:：.]|答(?:案|\d+)?[:：]|候选人[:：])\s*/i
  for (const raw of notes.value.split(/\r?\n/)) {
    const line = raw.trim()
    if (!line) continue
    if (question.test(line) || (/[？?]$/.test(line) && !answer.test(line))) {
      current = { question: line.replace(question, ''), answer: '' }
      entries.push(current)
    } else if (!current) {
      current = { question: '', answer: line.replace(answer, '') }
      entries.push(current)
    } else {
      current.answer += (current.answer ? '\n' : '') + line.replace(answer, '')
    }
  }
  turns.value = entries.length ? entries : [{ question: '', answer: '' }]
}

function show(id: string) {
  return run(async () => {
    active.value = await api<InterviewDetail>('/interviews/' + id)
    report.value = active.value.reports.find(item => item.status === 'ready') ?? null
    answerDraft.value = ''
  })
}

function saveImport() {
  return run(async () => {
    active.value = await api<InterviewDetail>('/interviews/import', 'POST', {
      application_id: applicationId.value || null,
      job_revision_id: jdId.value,
      resume_version_id: versionId.value,
      source: source.value,
      notes: notes.value,
      turns: turns.value,
    })
    report.value = null
    await reload()
  }, '问答及关联版本已保存，可生成复盘报告。')
}

function generateReport() {
  const current = active.value
  if (!current) return
  return run(async () => {
    try {
      report.value = await api<Report>('/interviews/' + current.id + '/reports', 'POST')
    } finally {
      active.value = await api<InterviewDetail>('/interviews/' + current.id)
    }
  }, '综合复盘报告已生成。')
}

function remove() {
  if (!active.value || !window.confirm('删除此面试记录及全部报告？')) return
  return run(async () => {
    await api('/interviews/' + active.value?.id, 'DELETE')
    reset(mode.value)
    await reload()
  }, '面试记录已删除。')
}

function locate(id: string) {
  document.getElementById('answer-' + id)?.scrollIntoView({ behavior: 'smooth', block: 'center' })
}

function scoreTone(score: number): string {
  if (score >= 4) return 'supported'
  if (score >= 3) return 'adjacent'
  return 'missing'
}
</script>

<template>
  <section aria-labelledby="reviews-title">
    <div class="page-heading">
      <div>
        <h1 id="reviews-title">模拟面试与复盘</h1>
        <p>由大模型结合岗位 JD 与个人简历开展多轮文字模拟面试，每题即时点评并支持生成综合复盘。</p>
      </div>
      <div class="actions">
        <button type="button" class="button primary" @click="reset('simulate')">新建模拟面试</button>
        <button type="button" class="button secondary" @click="reset('import')">导入真实面试</button>
      </div>
    </div>

    <div class="split wide-left">
      <div class="stack">
        <!-- New Session Card with Primary/Secondary Tabs -->
        <section v-if="!active" class="card import-card">
          <div class="segmented" role="tablist" aria-label="面试模式">
            <button
              type="button"
              role="tab"
              :aria-pressed="mode === 'simulate'"
              :aria-selected="mode === 'simulate'"
              @click="mode = 'simulate'"
            >AI 模拟面试</button>
            <button
              type="button"
              role="tab"
              :aria-pressed="mode === 'import'"
              :aria-selected="mode === 'import'"
              @click="mode = 'import'"
            >导入真实面试</button>
          </div>

          <!-- Primary Tab: AI Mock Interview Setup -->
          <template v-if="mode === 'simulate'">
            <div class="card-head">
              <div>
                <h2>开始 AI 文字模拟面试</h2>
                <p>面试官将基于所选 JD 与简历出题；你每答完一题都会立刻收到评分点评，并视回答深度动态追问。</p>
              </div>
            </div>
            <div v-if="!workspace.jobs.length || !workspace.versions.length" class="message note">
              开始模拟面试前，请先在「简历库」保存一份简历版本，并在「岗位与优化」录入目标岗位 JD。
            </div>
            <form v-else class="stack compact" @submit.prevent="startSimulation">
              <div class="form-grid">
                <label>
                  <span>目标岗位</span>
                  <select v-model="jobId" required @change="run(() => selectJob(jobId))">
                    <option value="" disabled>选择岗位</option>
                    <option v-for="item in workspace.jobs" :key="item.id" :value="item.id">
                      {{ item.title }}{{ item.company ? ' · ' + item.company : '' }}
                    </option>
                  </select>
                </label>
                <label>
                  <span>JD 版本</span>
                  <select v-model="jdId" required>
                    <option value="" disabled>选择 JD 版本</option>
                    <option v-for="item in job?.revisions ?? []" :key="item.id" :value="item.id">第 {{ item.number }} 版</option>
                  </select>
                </label>
                <label>
                  <span>个人简历版本</span>
                  <select v-model="versionId" required>
                    <option value="" disabled>选择用于面试的简历</option>
                    <option v-for="item in workspace.versions" :key="item.id" :value="item.id">{{ item.title }}</option>
                  </select>
                </label>
                <label>
                  <span>考察侧重</span>
                  <select v-model="focus">
                    <option value="comprehensive">综合考察（项目 + 原理 + 场景）</option>
                    <option value="project">项目深挖（架构权衡 + 线上排障）</option>
                    <option value="technical">底层原理（语言 + 框架 + 存储）</option>
                    <option value="system_design">系统设计（高并发 + 分布式）</option>
                  </select>
                </label>
              </div>
              <label>
                <span>计划问答轮数</span>
                <div class="round-pills">
                  <button
                    v-for="count in [3, 5, 8]"
                    :key="count"
                    type="button"
                    class="pill-choice"
                    :aria-pressed="maxTurns === count"
                    @click="maxTurns = count"
                  >
                    <strong>{{ count }} 轮</strong>
                    <small>{{ count === 3 ? '快速演练' : count === 5 ? '标准面试' : '深度模拟' }}</small>
                  </button>
                </div>
              </label>
              <div class="actions">
                <button class="button primary" type="submit" :disabled="!jdId || !versionId">开始 AI 模拟面试</button>
              </div>
            </form>
          </template>

          <!-- Secondary Tab: Real Interview Import -->
          <template v-else>
            <div class="card-head">
              <div>
                <h2>导入真实面试记录</h2>
                <p>从历史投递导入时，默认关联当时的 JD 和简历版本；支持粘贴面试笔记或转写文本后拆分问答。</p>
              </div>
            </div>
            <form class="stack compact" @submit.prevent="saveImport">
              <label v-if="historical.length">
                <span>关联历史投递（可选）</span>
                <select v-model="applicationId" @change="run(() => selectHistory(applicationId))">
                  <option value="">不关联，手动选择岗位</option>
                  <option v-for="item in historical" :key="item.id" :value="item.id">
                    {{ item.job_title }} · {{ dateLabel(item.created_at) }}
                  </option>
                </select>
              </label>
              <div class="form-grid">
                <label>
                  <span>岗位</span>
                  <select v-model="jobId" required :disabled="!!applicationId" @change="run(() => selectJob(jobId))">
                    <option value="" disabled>选择岗位</option>
                    <option v-for="item in workspace.jobs" :key="item.id" :value="item.id">{{ item.title }}</option>
                  </select>
                </label>
                <label>
                  <span>JD 版本</span>
                  <select v-model="jdId" required>
                    <option value="" disabled>选择 JD 版本</option>
                    <option v-for="item in job?.revisions ?? []" :key="item.id" :value="item.id">第 {{ item.number }} 版</option>
                  </select>
                </label>
                <label>
                  <span>简历版本</span>
                  <select v-model="versionId" required>
                    <option value="" disabled>选择面试时使用的简历</option>
                    <option v-for="item in workspace.versions" :key="item.id" :value="item.id">{{ item.title }}</option>
                  </select>
                </label>
                <label>
                  <span>材料来源</span>
                  <select v-model="source">
                    <option value="notes">面试笔记</option>
                    <option value="transcript">已有转写文本</option>
                  </select>
                </label>
              </div>
              <label>
                <span>面试原文</span>
                <textarea v-model="notes" rows="6" maxlength="60000" required placeholder="问：你在项目中负责什么？&#10;答：粘贴当时的回答内容" />
              </label>
              <div class="actions">
                <button class="button secondary" type="button" :disabled="!notes.trim()" @click="breakDown">智能拆分问答</button>
              </div>
              <article v-for="(turn, index) in turns" :key="index" class="edit-section">
                <label><span>问题 {{ index + 1 }}</span><textarea v-model="turn.question" required rows="2" maxlength="2000" /></label>
                <label><span>回答 {{ index + 1 }}</span><textarea v-model="turn.answer" rows="4" maxlength="60000" placeholder="原记录缺少回答时可留空" /></label>
                <button type="button" class="text-button danger" @click="turns.splice(index, 1)">移除该题</button>
              </article>
              <div class="actions">
                <button v-if="turns.length" class="button secondary" type="button" @click="turns.push({ question: '', answer: '' })">添加问答</button>
                <button class="button primary" type="submit" :disabled="!turns.length">确认并保存问答</button>
              </div>
            </form>
          </template>
        </section>

        <!-- Active Interview Detail (Simulated or Imported) -->
        <template v-else>
          <section class="card">
            <div class="card-head">
              <div>
                <h2>{{ active.job_title }}</h2>
                <p>
                  JD 第 {{ active.jd_number }} 版 · {{ active.resume_title }}
                  <template v-if="active.source === 'simulated' && active.focus"> · {{ focusLabels[active.focus] }}</template>
                </p>
              </div>
              <span
                v-if="active.source === 'simulated'"
                :class="['status', active.simulation_status === 'in_progress' ? 'sending' : 'supported']"
              >
                {{ active.simulation_status === 'in_progress'
                  ? `进行中 · 已答 ${active.answered_count}/${active.max_turns ?? 5} 轮`
                  : `模拟完成 · 共 ${active.answered_count} 轮` }}
              </span>
              <span v-else class="status supported">{{ active.source === 'notes' ? '面试笔记' : '转写文本' }}</span>
            </div>

            <div v-if="active.source === 'simulated'" class="progress-track" aria-label="面试进度">
              <div class="progress-fill" :style="{ width: progressPercent + '%' }" />
            </div>

            <div class="actions">
              <button
                v-if="isSimulating && active.answered_count > 0"
                class="button secondary"
                type="button"
                @click="finishSimulation"
              >提前结束面试</button>
              <button
                v-if="!isSimulating"
                class="button primary"
                type="button"
                @click="generateReport"
              >{{ report ? '重新生成综合复盘' : '生成综合复盘报告' }}</button>
              <button class="text-button danger" type="button" @click="remove">删除面试记录</button>
            </div>

            <details v-if="active.source !== 'simulated'" class="disclosure">
              <summary>查看导入原文</summary>
              <p class="pre">{{ active.notes }}</p>
            </details>
          </section>

          <!-- Comprehensive Review Report (when generated) -->
          <section v-if="report?.result" class="card">
            <div class="card-head">
              <div>
                <h2>综合复盘报告</h2>
                <p>{{ report.model === 'mock' ? '模拟模型' : report.model }} · {{ dateLabel(report.created_at) }}</p>
              </div>
            </div>
            <div class="dimensions">
              <article v-for="[id, label] in dimensions" :key="id" class="match">
                <div class="match-heading">
                  <h3>{{ label }}</h3>
                  <span :class="['status', report.result[id].score === null ? 'missing' : scoreTone(report.result[id].score)]">
                    {{ report.result[id].score === null ? '证据不足' : report.result[id].score + ' / 5' }}
                  </span>
                </div>
                <p>{{ report.result[id].note }}</p>
              </article>
            </div>
            <h3>逐题复盘与示范</h3>
            <div class="suggestions">
              <article v-for="feedback in report.result.turns" :key="feedback.turn_id" class="suggestion">
                <h4>{{ active.turns.find(turn => turn.id === feedback.turn_id)?.question }}</h4>
                <blockquote v-if="feedback.quote">{{ feedback.quote }}</blockquote>
                <button type="button" class="text-button" @click="locate(feedback.turn_id)">定位对应问答</button>
                <dl class="facts">
                  <div><dt>复盘反馈</dt><dd>{{ feedback.feedback }}</dd></div>
                  <div><dt>示范回答</dt><dd class="pre">{{ feedback.example }}</dd></div>
                  <div><dt>下轮练习</dt><dd>{{ feedback.practice }}</dd></div>
                </dl>
              </article>
            </div>
          </section>

          <!-- Interactive Chat View for Simulated Interview -->
          <section v-if="active.source === 'simulated'" class="card chat-card">
            <div class="card-head">
              <div>
                <h2>模拟面试对话</h2>
                <p>每提交一轮回答，面试官会立即给出评分与改进建议，并结合上下文继续追问或切换考点。</p>
              </div>
            </div>

            <div class="chat-stream">
              <article v-for="turn in active.turns" :id="'answer-' + turn.id" :key="turn.id" class="chat-round">
                <!-- Interviewer Question -->
                <div class="bubble interviewer">
                  <div class="bubble-meta">
                    <span class="avatar interviewer-avatar" aria-hidden="true">AI</span>
                    <strong>第 {{ turn.position }} 题</strong>
                    <span v-if="turn.topic" class="tag">{{ turn.topic }}</span>
                    <span v-if="turn.is_followup" class="tag followup">追问</span>
                  </div>
                  <p class="pre bubble-body">{{ turn.question }}</p>
                </div>

                <!-- Candidate Answer -->
                <div v-if="turn.answer" class="bubble candidate">
                  <div class="bubble-meta">
                    <span class="avatar candidate-avatar" aria-hidden="true">我</span>
                    <strong>我的回答</strong>
                  </div>
                  <p class="pre bubble-body">{{ turn.answer }}</p>
                </div>

                <!-- Instant AI Critique -->
                <div v-if="turn.feedback" class="instant-feedback">
                  <div class="feedback-head">
                    <strong>即时点评</strong>
                    <span :class="['status', scoreTone(turn.feedback.score)]">{{ turn.feedback.score }} / 5 分</span>
                  </div>
                  <p class="feedback-summary">{{ turn.feedback.comment }}</p>
                  <div class="feedback-grid">
                    <div class="fb-box good">
                      <span>亮点</span>
                      <p>{{ turn.feedback.strengths }}</p>
                    </div>
                    <div class="fb-box improve">
                      <span>可改进 / 遗漏要点</span>
                      <p>{{ turn.feedback.improvements }}</p>
                    </div>
                  </div>
                </div>
              </article>
            </div>

            <!-- Answer Composer for Pending Question -->
            <form v-if="pendingTurn" class="answer-composer" @submit.prevent="submitAnswer">
              <label>
                <span>作答第 {{ pendingTurn.position }} 题 <small>（支持 Ctrl + Enter 提交）</small></span>
                <textarea
                  v-model="answerDraft"
                  rows="5"
                  maxlength="60000"
                  required
                  placeholder="请结合你的实际项目经历与技术细节作答，越具体点评越精准…"
                  @keydown="onAnswerKeydown"
                />
              </label>
              <div class="composer-bar">
                <small>{{ answerDraft.trim().length }} 字</small>
                <div class="actions">
                  <button
                    v-if="active.answered_count > 0"
                    type="button"
                    class="button secondary"
                    @click="finishSimulation"
                  >结束并复盘</button>
                  <button class="button primary" type="submit" :disabled="!answerDraft.trim()">提交回答并获取点评</button>
                </div>
              </div>
            </form>

            <div v-else class="completed-banner">
              <div>
                <strong>本次模拟面试已全部完成</strong>
                <p>你可以查看上方每题的即时点评，或点击生成四维度综合复盘与示范回答。</p>
              </div>
              <button class="button primary" type="button" @click="generateReport">
                {{ report ? '重新生成综合复盘' : '生成综合复盘报告' }}
              </button>
            </div>
            <div id="interview-bottom" />
          </section>

          <!-- Imported Q&A List (for real interview records) -->
          <section v-else class="card">
            <div class="card-head"><h2>已确认的问答</h2></div>
            <div class="suggestions">
              <article v-for="turn in active.turns" :id="'answer-' + turn.id" :key="turn.id" class="suggestion">
                <h3>{{ turn.question }}</h3>
                <p class="pre">{{ turn.answer || '原记录未填写回答' }}</p>
              </article>
            </div>
          </section>
        </template>
      </div>

      <!-- Right Sidebar: History & Reports -->
      <aside class="stack">
        <section class="card collection">
          <div class="card-head">
            <div>
              <h2>面试记录</h2>
              <p>{{ workspace.interviews.length }} 条记录</p>
            </div>
          </div>
          <p v-if="!workspace.interviews.length" class="empty">开始模拟面试或导入真实面试后，记录会保存在这里。</p>
          <ul v-else class="record-list">
            <li v-for="item in workspace.interviews" :key="item.id">
              <button
                type="button"
                class="record-button"
                :aria-current="active?.id === item.id ? 'true' : undefined"
                @click="show(item.id)"
              >
                <div class="record-top">
                  <strong>{{ item.job_title }}</strong>
                  <span
                    :class="[
                      'status',
                      item.source === 'simulated'
                        ? (item.simulation_status === 'in_progress' ? 'sending' : 'supported')
                        : 'adjacent',
                    ]"
                  >
                    {{ item.source === 'simulated'
                      ? (item.simulation_status === 'in_progress' ? '进行中' : '模拟')
                      : '真实' }}
                  </span>
                </div>
                <small>
                  JD 第 {{ item.jd_number }} 版
                  <template v-if="item.source === 'simulated'"> · 已答 {{ item.answered_count }}/{{ item.max_turns ?? 5 }} 轮</template>
                  · {{ dateLabel(item.created_at) }}
                </small>
              </button>
            </li>
          </ul>
        </section>

        <section v-if="active?.reports.length" class="card collection">
          <div class="card-head"><h2>历史复盘报告</h2></div>
          <ul class="record-list">
            <li v-for="item in active.reports" :key="item.id">
              <button
                type="button"
                class="record-button"
                :disabled="item.status !== 'ready'"
                :aria-current="report?.id === item.id ? 'true' : undefined"
                @click="report = item"
              >
                <strong>{{ item.status === 'ready' ? '综合复盘报告' : '生成失败' }}</strong>
                <small>{{ dateLabel(item.created_at) }}</small>
              </button>
            </li>
          </ul>
        </section>
      </aside>
    </div>
  </section>
</template>
