import hashlib
import json
import os
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.policy import SMTP
from urllib.parse import quote

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from sqlalchemy import select, text

from .config import MAIL_MODE
from .core import EMAIL, entity
from .db import DB, commit, require
from .documents import MIME_TYPES, export_resume, filename
from .models import Application, Interview, Job, JobRevision, ResumeVersion, SendAttempt, new_id, now
from .schemas import (
    ApplicationPatch, ApplicationView, ApplicationWrite, RecordApplication, ResumeContent,
    RevisionCheck, SendConfirm, SendView, SnapshotView,
)


router = APIRouter(prefix="/applications")
STALE_AFTER = timedelta(minutes=10)


def attempt_view(attempt: SendAttempt) -> dict:
    return entity(attempt, "status", "snapshot", "message_id", "result", "finished_at")


def app_view(db: DB, row: Application, attempts: list[SendAttempt] | None = None) -> dict:
    result = entity(
        row, "job_revision_id", "resume_version_id", "job_title", "company", "recipient",
        "subject", "body", "format", "channel", "status", "revision", "preview", "submitted_at", "note",
    )
    result["job_id"] = require(db, JobRevision, row.job_revision_id).job_id
    result["mail_mode"] = MAIL_MODE
    if attempts is not None:
        result["attempts"] = [attempt_view(attempt) for attempt in attempts]
    return result


def history(db: DB, application_id: str) -> list[SendAttempt]:
    return list(db.scalars(
        select(SendAttempt).where(SendAttempt.application_id == application_id)
        .order_by(SendAttempt.created_at.desc())
    ))


def locked_application(db: DB, application_id: str) -> Application:
    if db.bind.dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    row = db.scalar(select(Application).where(Application.id == application_id).with_for_update())
    if not row:
        raise HTTPException(404, "投递记录不存在。")
    return row


def recover(db: DB, row: Application, attempts: list[SendAttempt]) -> None:
    if row.status != "sending" or not attempts:
        return
    active = attempts[0]
    started = active.created_at
    if started.tzinfo is None:
        started = started.replace(tzinfo=timezone.utc)
    if started <= now() - STALE_AFTER:
        finish_attempt(row, active, "unknown", "发送进程已超时，请根据 Message-ID 核对。")
        db.flush()


def check_draft(row: Application, revision: int) -> None:
    if revision != row.revision:
        raise HTTPException(409, "草稿版本已变化，请刷新后重新确认。")
    if row.status not in {"draft", "failed"}:
        raise HTTPException(409, "当前状态需要先核对，或已完成投递。")


def draft_fields(db: DB, payload: ApplicationWrite) -> dict:
    revision = require(db, JobRevision, payload.job_revision_id)
    job = require(db, Job, revision.job_id)
    require(db, ResumeVersion, payload.resume_version_id)
    recipient = payload.recipient.strip()
    subject = payload.subject.strip()
    if recipient and not EMAIL.fullmatch(recipient):
        raise HTTPException(422, "请填写单个有效收件邮箱。")
    if "\r" in subject or "\n" in subject:
        raise HTTPException(422, "邮件主题须为单行。")
    return {
        **payload.model_dump(exclude={"revision"}),
        "recipient": recipient, "subject": subject,
        "job_title": job.title, "company": job.company,
    }


@router.get("", response_model=list[ApplicationView])
def list_applications(db: DB):
    rows = db.scalars(select(Application).order_by(Application.created_at.desc()))
    return [app_view(db, row) for row in rows]


@router.post("", status_code=201, response_model=ApplicationView)
def create_application(payload: ApplicationWrite, db: DB):
    data = draft_fields(db, payload)
    row = Application(**data)
    db.add(row)
    commit(db)
    return app_view(db, row, [])


@router.patch("/{application_id}", response_model=ApplicationView)
def edit_application(application_id: str, payload: ApplicationPatch, db: DB):
    row = locked_application(db, application_id)
    check_draft(row, payload.revision)
    data = draft_fields(db, payload)
    for key, value in data.items():
        setattr(row, key, value)
    row.revision += 1
    row.preview, row.attachment, row.status = None, None, "draft"
    commit(db)
    return app_view(db, row, history(db, application_id))


@router.get("/{application_id}", response_model=ApplicationView)
def get_application(application_id: str, db: DB):
    row = locked_application(db, application_id)
    attempts = history(db, application_id)
    recover(db, row, attempts)
    commit(db)
    return app_view(db, row, attempts)


@router.post("/{application_id}/preview", response_model=SnapshotView)
def preview_application(application_id: str, payload: RevisionCheck, db: DB):
    row = locked_application(db, application_id)
    check_draft(row, payload.revision)
    if not (row.recipient and row.subject and row.body):
        raise HTTPException(422, "邮件预览需要收件人、主题和正文。")
    if row.preview and row.preview["revision"] == row.revision and row.attachment:
        return row.preview
    version = require(db, ResumeVersion, row.resume_version_id)
    attachment = export_resume(ResumeContent.model_validate(version.content), row.format)
    snapshot = {
        "revision": row.revision,
        "job_revision_id": row.job_revision_id, "resume_version_id": row.resume_version_id,
        "job_title": row.job_title, "resume_title": version.title,
        "recipient": row.recipient, "subject": row.subject, "body": row.body,
        "filename": filename(version.title, row.format), "format": row.format,
        "sha256": hashlib.sha256(attachment).hexdigest(),
    }
    encoded = json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()
    snapshot["fingerprint"] = hashlib.sha256(encoded).hexdigest()
    row.preview, row.attachment = snapshot, attachment
    commit(db)
    return snapshot


@router.get("/{application_id}/attachment")
def get_attachment(application_id: str, db: DB, fingerprint: str, attempt_id: str | None = None):
    row = require(db, Application, application_id)
    if attempt_id:
        attempt = require(db, SendAttempt, attempt_id)
        if attempt.application_id != row.id:
            raise HTTPException(404, "该投递不存在此附件。")
        snapshot, attachment = attempt.snapshot, attempt.attachment
    else:
        snapshot, attachment = row.preview, row.attachment
    if not snapshot or snapshot["fingerprint"] != fingerprint or not attachment:
        raise HTTPException(404, "附件预览已失效，请重新生成。")
    return Response(
        attachment, media_type=MIME_TYPES[snapshot["format"]],
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(snapshot['filename'])}",
            "Cache-Control": "no-store",
        },
    )


def finish_attempt(row: Application, attempt: SendAttempt, outcome: str, result: str) -> None:
    row.status = outcome
    if outcome == "submitted":
        row.submitted_at = now()
    if outcome == "failed":
        row.revision += 1
    attempt.status, attempt.result, attempt.finished_at = outcome, result, now()


def perform_send(snapshot: dict, attachment: bytes, message_id: str, mock_result: str) -> tuple[str, str]:
    if MAIL_MODE == "mock":
        return mock_result, {
            "submitted": "模拟邮件服务已接收。",
            "failed": "模拟邮件服务拒绝了提交。",
            "unknown": "模拟邮件服务响应超时。请核对后登记。",
        }[mock_result]

    host = os.getenv("BOLE_SMTP_HOST")
    sender = os.getenv("BOLE_SMTP_SENDER")
    user = os.getenv("BOLE_SMTP_USER")
    password = os.getenv("BOLE_SMTP_PASSWORD")
    security = os.getenv("BOLE_SMTP_SECURITY", "starttls")
    if not host or not sender or not EMAIL.fullmatch(sender) or not user or not password:
        return "failed", "SMTP 配置不完整，请核对服务器、发件人及登录配置。"
    if security not in {"ssl", "starttls"}:
        return "failed", "SMTP 必须通过 SSL 或 STARTTLS 建立连接。"
    client = None
    in_data = False
    try:
        port = int(os.getenv("BOLE_SMTP_PORT", "465" if security == "ssl" else "587"))
        message = EmailMessage(policy=SMTP)
        message["From"], message["To"] = sender, snapshot["recipient"]
        message["Subject"], message["Message-ID"] = snapshot["subject"], message_id
        message.set_content(snapshot["body"])
        mime = MIME_TYPES[snapshot["format"]].split("/")
        message.add_attachment(attachment, maintype=mime[0], subtype=mime[1], filename=snapshot["filename"])
        tls = ssl.create_default_context()
        if security == "ssl":
            client = smtplib.SMTP_SSL(host, port, timeout=20, context=tls)
        else:
            client = smtplib.SMTP(host, port, timeout=20)
            client.starttls(context=tls)
        client.login(user, password)
        code, _ = client.mail(sender)
        if code != 250:
            return "failed", f"SMTP 拒绝发件人，状态码 {code}。"
        code, _ = client.rcpt(snapshot["recipient"])
        if code not in {250, 251, 252}:
            return "failed", f"SMTP 拒绝收件人，状态码 {code}。"
        wire = message.as_bytes()
        in_data = True
        code, _ = client.data(wire)
        if code == 250:
            return "submitted", "邮件服务已接收提交。"
        return "failed", f"SMTP 拒绝邮件数据，状态码 {code}。"
    except smtplib.SMTPDataError as error:
        if 400 <= error.smtp_code < 600:
            return "failed", f"SMTP 拒绝邮件数据，状态码 {error.smtp_code}。"
        return "unknown", "邮件数据提交结果待核对。"
    except (OSError, ValueError, smtplib.SMTPException):
        if in_data:
            return "unknown", "发送后未收到明确回执，请使用 Message-ID 核实。"
        return "failed", "SMTP 连接或登录失败，请核对服务配置后重新确认。"
    finally:
        if client is not None:
            try:
                client.close()
            except OSError:
                pass


@router.post("/{application_id}/send", response_model=SendView)
def send_application(application_id: str, payload: SendConfirm, db: DB):
    row = locked_application(db, application_id)
    attempts = history(db, application_id)
    recover(db, row, attempts)
    previous = next((attempt for attempt in attempts if attempt.request_key == payload.request_key), None)
    if previous:
        if previous.fingerprint != payload.fingerprint:
            raise HTTPException(409, "发送幂等键已用于另一份预览。")
        commit(db)
        return {"application": app_view(db, row, attempts), "attempt": attempt_view(previous)}
    if row.status in {"sending", "submitted", "unknown"} and attempts:
        commit(db)
        if attempts[0].fingerprint != payload.fingerprint:
            raise HTTPException(409, "投递已有发送记录，请先核对当前状态。")
        return {"application": app_view(db, row, attempts), "attempt": attempt_view(attempts[0])}
    check_draft(row, payload.revision)
    snapshot, attachment = row.preview, row.attachment
    if (
        not snapshot or snapshot["fingerprint"] != payload.fingerprint or not attachment
        or snapshot["revision"] != payload.revision
        or hashlib.sha256(attachment).hexdigest() != snapshot["sha256"]
    ):
        raise HTTPException(409, "预览与草稿不一致，请重新预览并确认。")
    attempt_id = new_id()
    message_id = f"<{attempt_id}@bole-seek.invalid>"
    attempt = SendAttempt(
        id=attempt_id, application_id=row.id, request_key=payload.request_key,
        fingerprint=payload.fingerprint, snapshot=snapshot, attachment=attachment,
        message_id=message_id, status="sending",
    )
    row.status = "sending"
    db.add(attempt)
    commit(db)

    outcome, result = perform_send(snapshot, attachment, message_id, payload.mock_result)
    db.expire_all()
    row = locked_application(db, application_id)
    attempt = require(db, SendAttempt, attempt_id)
    if attempt.status == "sending":
        finish_attempt(row, attempt, outcome, result)
        commit(db)
    return {"application": app_view(db, row, history(db, application_id)), "attempt": attempt_view(attempt)}


@router.post("/{application_id}/record", response_model=ApplicationView)
def record_application(application_id: str, payload: RecordApplication, db: DB):
    row = locked_application(db, application_id)
    attempts = history(db, application_id)
    recover(db, row, attempts)
    if payload.revision != row.revision:
        raise HTTPException(409, "投递记录已变化，请刷新。")
    if payload.outcome == "manual_recorded":
        if row.status != "draft" or attempts:
            raise HTTPException(409, "此记录已有邮件发送进度，请先核对。")
        try:
            stamp = datetime.fromisoformat(payload.submitted_at) if payload.submitted_at else now()
            if stamp.tzinfo is None:
                raise ValueError
        except ValueError as error:
            raise HTTPException(422, "请填写含时区的投递时间。") from error
        row.channel, row.status, row.submitted_at = "web", "manual_recorded", stamp
    else:
        if row.status != "unknown" or not attempts:
            raise HTTPException(409, "只有结果待核对的投递可登记核对结果。")
        finish_attempt(row, attempts[0], payload.outcome, "用户已核对发送结果。")
    row.note = payload.note
    commit(db)
    return app_view(db, row, attempts)


@router.delete("/{application_id}", status_code=204)
def delete_application(application_id: str, db: DB):
    row = locked_application(db, application_id)
    attempts = history(db, application_id)
    recover(db, row, attempts)
    if row.status == "sending":
        raise HTTPException(409, "发送中的记录需等待返回结果。")
    if db.scalar(select(Interview.id).where(Interview.application_id == application_id).limit(1)):
        raise HTTPException(409, "请先删除引用该投递的复盘记录。")
    db.delete(row)
    commit(db)
