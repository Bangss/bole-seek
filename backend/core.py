from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlsplit
import re

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import select, text

from .config import MAX_UPLOAD
from .db import DB, commit, require
from .documents import (
    DOCX_TYPE, MIME_TYPES, DocumentError, clean_text, export_resume, filename,
    read_resume, resume_lines, source_path,
)
from .generation import MODEL_LABEL, PROMPT_VERSION, ModelError, optimize, parse_resume
from .models import (
    Application, Interview, Job, JobRevision, Optimization, ResumeSource, ResumeVersion, new_id,
)
from .schemas import (
    DocFormat, JobDetail, JobView, JobWrite, OptimizationView, OptimizeInput,
    ResumeContent, SourceDetail, SourceView, VersionCreate, VersionDetail, VersionView,
)


router = APIRouter()
EMAIL = re.compile(r"[^@\s,<>;]+@[^@\s,<>;]+\.[^@\s,<>;]+")


def entity(row, *fields: str) -> dict:
    values = {"id": row.id, "created_at": row.created_at, **{field: getattr(row, field) for field in fields}}
    return {
        key: value.replace(tzinfo=timezone.utc)
        if isinstance(value, datetime) and value.tzinfo is None else value
        for key, value in values.items()
    }


def source_view(source: ResumeSource, *, detailed: bool = False) -> dict:
    data = entity(source, "name", "kind", "status")
    if detailed:
        data.update(preview=source.preview, text=source.raw_text)
    return data


def version_view(version: ResumeVersion, *, detailed: bool = False) -> dict:
    data = entity(version, "source_id", "parent_id", "job_revision_id", "title")
    if detailed:
        data["content"] = version.content
    return data


def optimization_view(row: Optimization) -> dict:
    return entity(row, "resume_version_id", "job_revision_id", "result", "model", "prompt_version")


def job_view(db: DB, job: Job, *, detailed: bool = False) -> dict:
    revisions = db.scalars(
        select(JobRevision).where(JobRevision.job_id == job.id).order_by(JobRevision.number.desc())
    ).all()
    data = entity(job, "title", "company", "url", "email")
    data["current_revision"] = entity(revisions[0], "number", "jd", "job_id")
    if detailed:
        data["revisions"] = [entity(row, "number", "jd", "job_id") for row in revisions]
    return data


def upload_kind(name: str, mime: str | None) -> str:
    kind = Path(name).suffix.lower().removeprefix(".")
    if kind not in {"pdf", "docx"} or mime not in {
        "", None, "application/octet-stream", MIME_TYPES.get(kind), DOCX_TYPE if kind == "docx" else None,
    }:
        raise HTTPException(415, "请选择 PDF 或 DOCX 文件。")
    return kind


@router.post("/resume-sources", status_code=201, response_model=SourceDetail)
def create_source(
    db: DB, file: Annotated[UploadFile | None, File()] = None,
    text: Annotated[str | None, Form()] = None,
    name: Annotated[str | None, Form(max_length=180)] = None,
):
    if file is None and not (text or "").strip():
        raise HTTPException(422, "请上传一份简历，或粘贴简历原文。")
    key, kind, status, data = None, "text", "parsed", b""
    name = (name or "").strip() or "粘贴简历"
    if file is not None:
        original_name = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        name = original_name[:250]
        kind = upload_kind(original_name, file.content_type)
        data = file.file.read(MAX_UPLOAD + 1)
        if not data or len(data) > MAX_UPLOAD:
            raise HTTPException(413, "请选择大小不超过 10 MB 的非空文件。")
        if not data.startswith(b"%PDF-" if kind == "pdf" else b"PK\x03\x04"):
            raise HTTPException(415, "文件内容与扩展名不符。")
        key = new_id()
        try:
            text = read_resume(kind, data)
        except DocumentError:
            text, status = "", "needs_text"
    cleaned = clean_text(text or "")
    try:
        preview = parse_resume(resume_lines(cleaned))
    except ModelError:
        preview = parse_resume([]).model_dump()
        status = "needs_text"
    else:
        preview = preview.model_dump()
    if not preview["sections"]:
        status = "needs_text"
    file_path = source_path(key) if key else None
    if file_path:
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(data)
    source = ResumeSource(name=name, kind=kind, status=status, raw_text=cleaned, preview=preview, file_key=key)
    db.add(source)
    try:
        commit(db)
    except Exception:
        if file_path:
            file_path.unlink(missing_ok=True)
        raise
    return source_view(source, detailed=True)


@router.get("/resume-sources", response_model=list[SourceView])
def list_sources(db: DB):
    return [source_view(row) for row in db.scalars(select(ResumeSource).order_by(ResumeSource.created_at.desc()))]


@router.get("/resume-sources/{source_id}", response_model=SourceDetail)
def get_source(source_id: str, db: DB):
    return source_view(require(db, ResumeSource, source_id), detailed=True)


@router.get("/resume-sources/{source_id}/original")
def download_original(source_id: str, db: DB):
    source = require(db, ResumeSource, source_id)
    if source.file_key:
        path = source_path(source.file_key)
        if not path.is_file():
            raise HTTPException(404, "原始文件已丢失。")
        return FileResponse(path, filename=source.name, media_type=MIME_TYPES[source.kind])
    name = quote(filename(source.name, "txt"))
    return Response(source.raw_text, media_type="text/plain",
                    headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}"})


@router.get("/resume-sources/{source_id}/versions", response_model=list[VersionView])
def list_versions(source_id: str, db: DB):
    require(db, ResumeSource, source_id)
    versions = db.scalars(
        select(ResumeVersion).where(ResumeVersion.source_id == source_id).order_by(ResumeVersion.created_at.desc())
    )
    return [version_view(version) for version in versions]


@router.get("/resume-versions", response_model=list[VersionView])
def all_versions(db: DB):
    return [version_view(row) for row in db.scalars(select(ResumeVersion).order_by(ResumeVersion.created_at.desc()))]


@router.post("/resume-versions", status_code=201, response_model=VersionDetail)
def save_version(payload: VersionCreate, db: DB):
    require(db, ResumeSource, payload.source_id)
    if not payload.content.sections:
        raise HTTPException(422, "请至少填写一个简历条目。")
    if payload.parent_id:
        parent = require(db, ResumeVersion, payload.parent_id)
        if parent.source_id != payload.source_id:
            raise HTTPException(422, "来源简历与父版本不一致。")
    if payload.job_revision_id:
        require(db, JobRevision, payload.job_revision_id)
    version = ResumeVersion(**payload.model_dump())
    db.add(version)
    commit(db)
    return version_view(version, detailed=True)


@router.get("/resume-versions/{version_id}", response_model=VersionDetail)
def get_version(version_id: str, db: DB):
    return version_view(require(db, ResumeVersion, version_id), detailed=True)


@router.get("/resume-versions/{version_id}/export")
def download_resume(version_id: str, db: DB, format: DocFormat = "pdf"):
    version = require(db, ResumeVersion, version_id)
    data = export_resume(ResumeContent.model_validate(version.content), format)
    name = quote(filename(version.title, format))
    return Response(
        data, media_type=MIME_TYPES[format],
        headers={"Content-Disposition": f"attachment; filename*=UTF-8''{name}", "Cache-Control": "no-store"},
    )


@router.delete("/resume-versions/{version_id}", status_code=204)
def delete_version(version_id: str, db: DB):
    version = require(db, ResumeVersion, version_id)
    for model, fk, message in (
        (ResumeVersion, ResumeVersion.parent_id, "请先删除依赖该版本的派生简历。"),
        (Application, Application.resume_version_id, "请先删除引用该版本的投递。"),
        (Interview, Interview.resume_version_id, "请先删除引用该版本的复盘记录。"),
    ):
        if db.scalar(select(model.id).where(fk == version_id).limit(1)):
            raise HTTPException(409, message)
    db.delete(version)
    commit(db)


@router.delete("/resume-sources/{source_id}", status_code=204)
def delete_source(source_id: str, db: DB):
    source = require(db, ResumeSource, source_id)
    version_ids = select(ResumeVersion.id).where(ResumeVersion.source_id == source_id)
    if db.scalar(select(Application.id).where(Application.resume_version_id.in_(version_ids)).limit(1)):
        raise HTTPException(409, "请先删除引用此简历的投递记录。")
    if db.scalar(select(Interview.id).where(Interview.resume_version_id.in_(version_ids)).limit(1)):
        raise HTTPException(409, "请先删除引用此简历的面试复盘记录。")
    key = source.file_key
    db.delete(source)
    commit(db)
    if key:
        source_path(key).unlink(missing_ok=True)


def job_fields(payload: JobWrite) -> dict:
    fields = payload.model_dump(exclude={"jd"})
    fields = {key: value.strip() for key, value in fields.items()}
    if fields["url"]:
        try:
            url = urlsplit(fields["url"])
            if url.scheme not in {"https", "http"} or not url.hostname or url.username:
                raise ValueError
        except ValueError as error:
            raise HTTPException(422, "招聘页链接须为有效的 HTTP 或 HTTPS 地址。") from error
    if fields["email"] and not EMAIL.fullmatch(fields["email"]):
        raise HTTPException(422, "投递邮箱格式不正确。")
    return fields


@router.post("/jobs", status_code=201, response_model=JobDetail)
def create_job(payload: JobWrite, db: DB):
    job = Job(id=new_id(), **job_fields(payload))
    db.add(job)
    db.flush()
    db.add(JobRevision(job_id=job.id, number=1, jd=payload.jd))
    commit(db)
    return job_view(db, job, detailed=True)


@router.get("/jobs", response_model=list[JobView])
def list_jobs(db: DB):
    jobs = db.scalars(select(Job).order_by(Job.created_at.desc())).all()
    return [job_view(db, job) for job in jobs]


@router.get("/jobs/{job_id}", response_model=JobDetail)
def get_job(job_id: str, db: DB):
    return job_view(db, require(db, Job, job_id), detailed=True)


@router.patch("/jobs/{job_id}", response_model=JobDetail)
def update_job(job_id: str, payload: JobWrite, db: DB):
    if db.bind.dialect.name == "sqlite":
        db.execute(text("BEGIN IMMEDIATE"))
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        raise HTTPException(404, "岗位不存在。")
    previous = db.scalar(
        select(JobRevision).where(JobRevision.job_id == job_id, JobRevision.number == job.latest_number)
    )
    for field, value in job_fields(payload).items():
        setattr(job, field, value)
    if previous.jd != payload.jd:
        job.latest_number += 1
        db.add(JobRevision(job_id=job.id, number=job.latest_number, jd=payload.jd))
    commit(db)
    return job_view(db, job, detailed=True)


@router.delete("/jobs/{job_id}", status_code=204)
def delete_job(job_id: str, db: DB):
    job = require(db, Job, job_id)
    revisions = select(JobRevision.id).where(JobRevision.job_id == job_id)
    for model, fk, message in (
        (ResumeVersion, ResumeVersion.job_revision_id, "请先删除关联的岗位简历版本。"),
        (Application, Application.job_revision_id, "请先删除关联的投递记录。"),
        (Interview, Interview.job_revision_id, "请先删除关联的真实面试复盘。"),
    ):
        if db.scalar(select(model.id).where(fk.in_(revisions)).limit(1)):
            raise HTTPException(409, message)
    db.delete(job)
    commit(db)


@router.post("/jobs/{job_id}/resume-optimizations", status_code=201, response_model=OptimizationView)
def optimize_version(job_id: str, payload: OptimizeInput, db: DB):
    revision = require(db, JobRevision, payload.job_revision_id)
    version = require(db, ResumeVersion, payload.resume_version_id)
    if revision.job_id != job_id:
        raise HTTPException(422, "所选 JD 版本不属于该岗位。")
    result = optimize(ResumeContent.model_validate(version.content), revision.jd)
    row = Optimization(
        **payload.model_dump(), result=result, model=MODEL_LABEL, prompt_version=PROMPT_VERSION,
    )
    db.add(row)
    commit(db)
    return optimization_view(row)


@router.get("/jobs/{job_id}/resume-optimizations", response_model=list[OptimizationView])
def list_optimizations(job_id: str, db: DB):
    require(db, Job, job_id)
    rows = db.scalars(
        select(Optimization).join(JobRevision).where(JobRevision.job_id == job_id)
        .order_by(Optimization.created_at.desc())
    )
    return [optimization_view(row) for row in rows]
