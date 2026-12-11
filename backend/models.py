from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    JSON, DateTime, ForeignKey, LargeBinary, String, Text, UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base


def new_id() -> str:
    return uuid4().hex


def now() -> datetime:
    return datetime.now(timezone.utc)


class Record:
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class ResumeSource(Record, Base):
    __tablename__ = "resume_sources"

    name: Mapped[str] = mapped_column(String(250))
    kind: Mapped[str] = mapped_column(String(12))
    file_key: Mapped[str | None] = mapped_column(String(32))
    raw_text: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20))
    preview: Mapped[dict] = mapped_column(JSON)


class Job(Record, Base):
    __tablename__ = "jobs"

    title: Mapped[str] = mapped_column(String(180))
    company: Mapped[str] = mapped_column(String(180))
    url: Mapped[str] = mapped_column(String(2048))
    email: Mapped[str] = mapped_column(String(254))
    latest_number: Mapped[int] = mapped_column(default=1)


class JobRevision(Record, Base):
    __tablename__ = "job_revisions"
    __table_args__ = (UniqueConstraint("job_id", "number"),)

    job_id: Mapped[str] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), index=True)
    number: Mapped[int]
    jd: Mapped[str] = mapped_column(Text)


class ResumeVersion(Record, Base):
    __tablename__ = "resume_versions"

    source_id: Mapped[str] = mapped_column(ForeignKey("resume_sources.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("resume_versions.id"), index=True)
    job_revision_id: Mapped[str | None] = mapped_column(ForeignKey("job_revisions.id"), index=True)
    title: Mapped[str] = mapped_column(String(180))
    content: Mapped[dict] = mapped_column(JSON)


class Optimization(Record, Base):
    __tablename__ = "resume_optimizations"

    resume_version_id: Mapped[str] = mapped_column(ForeignKey("resume_versions.id", ondelete="CASCADE"), index=True)
    job_revision_id: Mapped[str] = mapped_column(ForeignKey("job_revisions.id", ondelete="CASCADE"), index=True)
    result: Mapped[dict] = mapped_column(JSON)
    model: Mapped[str] = mapped_column(String(180))
    prompt_version: Mapped[str] = mapped_column(String(30))


class Application(Record, Base):
    __tablename__ = "applications"

    job_revision_id: Mapped[str] = mapped_column(ForeignKey("job_revisions.id"), index=True)
    resume_version_id: Mapped[str] = mapped_column(ForeignKey("resume_versions.id"), index=True)
    job_title: Mapped[str] = mapped_column(String(180))
    company: Mapped[str] = mapped_column(String(180))
    recipient: Mapped[str] = mapped_column(String(254))
    subject: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    format: Mapped[str] = mapped_column(String(5))
    channel: Mapped[str] = mapped_column(String(12), default="email")
    status: Mapped[str] = mapped_column(String(20), default="draft")
    revision: Mapped[int] = mapped_column(default=1)
    preview: Mapped[dict | None] = mapped_column(JSON)
    attachment: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str] = mapped_column(Text, default="")


class SendAttempt(Record, Base):
    __tablename__ = "application_send_attempts"
    __table_args__ = (UniqueConstraint("application_id", "request_key"),)

    application_id: Mapped[str] = mapped_column(ForeignKey("applications.id", ondelete="CASCADE"), index=True)
    request_key: Mapped[str] = mapped_column(String(80))
    fingerprint: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON)
    attachment: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    message_id: Mapped[str] = mapped_column(String(120))
    status: Mapped[str] = mapped_column(String(20))
    result: Mapped[str] = mapped_column(String(250), default="")
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Interview(Record, Base):
    __tablename__ = "interviews"

    job_revision_id: Mapped[str] = mapped_column(ForeignKey("job_revisions.id"), index=True)
    resume_version_id: Mapped[str] = mapped_column(ForeignKey("resume_versions.id"), index=True)
    application_id: Mapped[str | None] = mapped_column(ForeignKey("applications.id"), index=True)
    source: Mapped[str] = mapped_column(String(12))
    notes: Mapped[str] = mapped_column(Text)


class InterviewTurn(Record, Base):
    __tablename__ = "interview_turns"
    __table_args__ = (UniqueConstraint("interview_id", "position"),)

    interview_id: Mapped[str] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"), index=True)
    position: Mapped[int]
    question: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text)


class InterviewReport(Record, Base):
    __tablename__ = "interview_reports"

    interview_id: Mapped[str] = mapped_column(ForeignKey("interviews.id", ondelete="CASCADE"), index=True)
    model: Mapped[str] = mapped_column(String(180))
    rubric: Mapped[str] = mapped_column(String(30))
    prompt_version: Mapped[str] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(15))
    result: Mapped[dict | None] = mapped_column(JSON)
