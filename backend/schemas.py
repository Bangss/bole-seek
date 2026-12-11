from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

from .config import MAX_TEXT


Short = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=180)]
NoteText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
Key = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{32}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_TEXT)]
RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT)]
PointText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Kind = Literal["profile", "work", "project", "education", "skill", "other"]
DocFormat = Literal["pdf", "docx"]


class Point(BaseModel):
    id: Key
    text: PointText


class Section(BaseModel):
    id: Key
    kind: Kind
    title: Short
    items: list[Point] = Field(min_length=1, max_length=500)


class ResumeContent(BaseModel):
    sections: list[Section] = Field(max_length=80)

    @model_validator(mode="after")
    def validate_content(self):
        items = [item for section in self.sections for item in section.items]
        keys = [section.id for section in self.sections] + [item.id for item in items]
        if len(keys) != len(set(keys)):
            raise ValueError("简历条目标识重复。")
        if sum(len(item.text) for item in items) > MAX_TEXT or len(items) > 500:
            raise ValueError("简历内容过长。")
        return self


class VersionCreate(BaseModel):
    source_id: Key
    parent_id: Key | None = None
    job_revision_id: Key | None = None
    title: Short
    content: ResumeContent


class JobWrite(BaseModel):
    title: Short
    company: str = Field(default="", max_length=180)
    url: str = Field(default="", max_length=2048)
    email: str = Field(default="", max_length=254)
    jd: RequiredText


class OptimizeInput(BaseModel):
    resume_version_id: Key
    job_revision_id: Key


class Evidence(BaseModel):
    item_id: Key
    quote: PointText


class Match(BaseModel):
    requirement: PointText
    status: Literal["supported", "adjacent", "missing"]
    evidence: list[Evidence] = Field(default_factory=list, max_length=8)
    note: NoteText


class Change(BaseModel):
    item_id: Key
    requirement: PointText
    evidence: PointText
    text: PointText
    reason: NoteText


class Suggestions(BaseModel):
    matches: list[Match] = Field(max_length=80)
    changes: list[Change] = Field(max_length=80)


class ApplicationWrite(BaseModel):
    job_revision_id: Key
    resume_version_id: Key
    recipient: str = Field(default="", max_length=254)
    subject: str = Field(default="", max_length=300)
    body: Text = ""
    format: DocFormat = "pdf"


class ApplicationPatch(ApplicationWrite):
    revision: int = Field(ge=1)


class RevisionCheck(BaseModel):
    revision: int = Field(ge=1)


class SendConfirm(RevisionCheck):
    fingerprint: Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
    request_key: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{16,80}$")]
    mock_result: Literal["submitted", "failed", "unknown"] = "submitted"


class RecordApplication(RevisionCheck):
    outcome: Literal["manual_recorded", "submitted", "failed"]
    note: Text = ""
    submitted_at: str | None = None


InterviewSource = Literal["notes", "transcript", "simulated"]
InterviewFocus = Literal["comprehensive", "project", "technical", "system_design"]


class TurnInput(BaseModel):
    question: PointText
    answer: Text = ""


class InterviewInput(BaseModel):
    job_revision_id: Key | None = None
    resume_version_id: Key | None = None
    application_id: Key | None = None
    source: Literal["notes", "transcript"] = "notes"
    notes: RequiredText
    turns: list[TurnInput] = Field(min_length=1, max_length=80)


class SimulateStartInput(BaseModel):
    job_revision_id: Key
    resume_version_id: Key
    application_id: Key | None = None
    max_turns: int = Field(default=5, ge=2, le=12)
    focus: InterviewFocus = "comprehensive"


class AnswerInput(BaseModel):
    answer: RequiredText


class TurnInstantFeedback(BaseModel):
    score: int = Field(ge=1, le=5)
    comment: NoteText
    strengths: NoteText
    improvements: NoteText


class OpeningQuestion(BaseModel):
    topic: Short
    question: PointText


class NextInterviewStep(BaseModel):
    feedback: TurnInstantFeedback
    should_finish: bool = False
    is_followup: bool = False
    next_topic: str = Field(default="", max_length=180)
    next_question: str = Field(default="", max_length=2000)


class Assessment(BaseModel):
    score: int | None = Field(ge=1, le=5)
    note: NoteText


class TurnFeedback(BaseModel):
    turn_id: Key
    quote: str = Field(max_length=600)
    feedback: RequiredText
    example: RequiredText
    practice: PointText


class Review(BaseModel):
    relevance: Assessment
    structure: Assessment
    evidence: Assessment
    accuracy: Assessment
    turns: list[TurnFeedback] = Field(max_length=80)


class RowView(BaseModel):
    id: Key
    created_at: datetime


class SourceView(RowView):
    name: str
    kind: Literal["text", "pdf", "docx"]
    status: Literal["parsed", "needs_text"]


class SourceDetail(SourceView):
    preview: ResumeContent
    text: str


class VersionView(RowView):
    source_id: Key
    parent_id: Key | None
    job_revision_id: Key | None
    title: str


class VersionDetail(VersionView):
    content: ResumeContent


class RevisionView(RowView):
    job_id: Key
    number: int
    jd: str


class JobView(RowView):
    title: str
    company: str
    url: str
    email: str
    current_revision: RevisionView


class JobDetail(JobView):
    revisions: list[RevisionView]


class ChangeView(Change):
    original: PointText


class OptimizationResult(BaseModel):
    matches: list[Match]
    changes: list[ChangeView]
    draft: ResumeContent


class OptimizationView(RowView):
    resume_version_id: Key
    job_revision_id: Key
    result: OptimizationResult
    model: str
    prompt_version: str


ApplicationStatus = Literal["draft", "sending", "submitted", "failed", "unknown", "manual_recorded"]


class SnapshotView(ApplicationWrite):
    revision: int
    job_title: str
    resume_title: str
    filename: str
    sha256: str
    fingerprint: str


class AttemptView(RowView):
    status: ApplicationStatus
    snapshot: SnapshotView
    message_id: str
    result: str
    finished_at: datetime | None


class ApplicationView(ApplicationWrite, RowView):
    job_id: Key
    job_title: str
    company: str
    revision: int
    status: ApplicationStatus
    channel: Literal["email", "web"]
    mail_mode: Literal["mock", "smtp"]
    preview: SnapshotView | None
    submitted_at: datetime | None
    note: str
    attempts: list[AttemptView] = Field(default_factory=list)


class SendView(BaseModel):
    application: ApplicationView
    attempt: AttemptView


class SavedTurn(RowView, TurnInput):
    position: int
    topic: str | None = None
    is_followup: bool = False
    feedback: TurnInstantFeedback | None = None


class ReportView(RowView):
    interview_id: Key
    model: str
    rubric: str
    prompt_version: str
    status: Literal["ready", "failed"]
    result: Review | None


class InterviewView(RowView):
    job_id: Key
    job_title: str
    job_revision_id: Key
    jd_number: int
    resume_version_id: Key
    resume_title: str
    application_id: Key | None
    source: InterviewSource
    simulation_status: Literal["in_progress", "completed"] | None = None
    max_turns: int | None = None
    focus: InterviewFocus | None = None
    answered_count: int = 0


class InterviewDetail(InterviewView):
    notes: str
    turns: list[SavedTurn]
    reports: list[ReportView]
