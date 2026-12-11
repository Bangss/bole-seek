import { reactive } from 'vue'
import { api } from './api'
import type { Application, Interview, Job, Source, Version } from './types'

export const workspace = reactive({
  sources: [] as Source[],
  versions: [] as Version[],
  jobs: [] as Job[],
  applications: [] as Application[],
  interviews: [] as Interview[],
  modelMode: '',
  mailMode: '',
  busy: false,
  error: '',
  notice: '',
})

export async function reload() {
  const [sources, versions, jobs, applications, interviews, health] = await Promise.all([
    api<Source[]>('/resume-sources'), api<Version[]>('/resume-versions'), api<Job[]>('/jobs'),
    api<Application[]>('/applications'), api<Interview[]>('/interviews'),
    api<{ model_mode: string; mail_mode: string }>('/health'),
  ])
  Object.assign(workspace, { sources, versions, jobs, applications, interviews, modelMode: health.model_mode, mailMode: health.mail_mode })
}

export async function run(action: () => Promise<void>, notice = '') {
  if (workspace.busy) return
  workspace.busy = true
  workspace.error = ''
  workspace.notice = ''
  try {
    await action()
    workspace.notice = notice
  } catch (error) {
    workspace.error = error instanceof Error ? error.message : '操作失败，请重试。'
  } finally {
    workspace.busy = false
  }
}
