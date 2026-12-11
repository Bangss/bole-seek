export interface Row { id: string; created_at: string }
export type Format = 'pdf' | 'docx'
export type SectionKind = 'profile' | 'work' | 'project' | 'education' | 'skill' | 'other'
export interface Point { id: string; text: string }
export interface Section { id: string; kind: SectionKind; title: string; items: Point[] }
export interface ResumeContent { sections: Section[] }
export interface Source extends Row { name: string; kind: string; status: string }
export interface SourceDetail extends Source { text: string; preview: ResumeContent }
export interface Version extends Row {
  source_id: string; parent_id: string | null; job_revision_id: string | null; title: string
}
export interface VersionDetail extends Version { content: ResumeContent }
export interface JobRevision extends Row { job_id: string; number: number; jd: string }
export interface Job extends Row {
  title: string; company: string; email: string; url: string; current_revision: JobRevision
}
export interface JobDetail extends Job { revisions: JobRevision[] }
export interface JobDraft { title: string; company: string; email: string; url: string; jd: string }
export interface Change {
  item_id: string; requirement: string; evidence: string; text: string; reason: string; original: string
}
export interface Optimization extends Row {
  resume_version_id: string; job_revision_id: string; model: string; prompt_version: string
  result: {
    matches: {
      requirement: string; status: 'supported' | 'adjacent' | 'missing'
      evidence: { item_id: string; quote: string }[]; note: string
    }[]
    changes: Change[]
    draft: ResumeContent
  }
}
export interface ApplicationDraft {
  job_revision_id: string; resume_version_id: string; recipient: string; subject: string; body: string; format: Format
}
export type ApplicationStatus = 'draft' | 'sending' | 'submitted' | 'failed' | 'unknown' | 'manual_recorded'
export interface Snapshot extends ApplicationDraft {
  revision: number; job_title: string; resume_title: string; filename: string; sha256: string; fingerprint: string
}
export interface Attempt extends Row {
  status: ApplicationStatus; snapshot: Snapshot; message_id: string; result: string; finished_at: string | null
}
export interface Application extends Row, ApplicationDraft {
  job_id: string
  revision: number; status: ApplicationStatus; job_title: string; company: string; channel: 'email' | 'web'
  preview: Snapshot | null; submitted_at: string | null; note: string; mail_mode: 'mock' | 'smtp'; attempts?: Attempt[]
}
export type InterviewSource = 'notes' | 'transcript' | 'simulated'
export type InterviewFocus = 'comprehensive' | 'project' | 'technical' | 'system_design'
export interface TurnInstantFeedback {
  score: number; comment: string; strengths: string; improvements: string
}
export interface Interview extends Row {
  source: InterviewSource; application_id: string | null; job_revision_id: string; job_id: string
  resume_version_id: string; job_title: string; jd_number: number; resume_title: string
  simulation_status: 'in_progress' | 'completed' | null
  max_turns: number | null
  focus: InterviewFocus | null
  answered_count: number
}
export interface Turn { question: string; answer: string }
export interface SavedTurn extends Row, Turn {
  position: number
  topic: string | null
  is_followup: boolean
  feedback: TurnInstantFeedback | null
}
export interface Dimension { score: number | null; note: string }
export interface Feedback { turn_id: string; quote: string; feedback: string; example: string; practice: string }
export interface Report extends Row {
  interview_id: string; model: string; status: 'ready' | 'failed'; rubric: string
  result: (Record<'relevance' | 'structure' | 'evidence' | 'accuracy', Dimension> & { turns: Feedback[] }) | null
}
export interface InterviewDetail extends Interview { notes: string; turns: SavedTurn[]; reports: Report[] }
