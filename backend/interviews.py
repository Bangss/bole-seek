import json

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from .core import entity
from .db import DB, commit, require
from .generation import (
    MODEL_LABEL, PROMPT_VERSION, ModelError,
    advance_mock_interview, make_review, start_mock_interview,
)
from .models import Application, Interview, InterviewReport, InterviewTurn, Job, JobRevision, ResumeVersion, new_id
from .schemas import (
    AnswerInput, InterviewDetail, InterviewInput, InterviewView,
    ReportView, ResumeContent, SimulateStartInput,
)


router = APIRouter(prefix="/interviews")
RUBRIC = "real-interview-1"


def _load_sim_meta(row: Interview) -> dict:
    if row.source != "simulated":
        return {}
    try:
        data = json.loads(row.notes)
        if isinstance(data, dict):
            return data
    except (ValueError, TypeError):
        pass
    return {"status": "completed", "max_turns": 5, "focus": "comprehensive", "feedbacks": {}, "meta": {}}


def _dump_sim_meta(meta: dict) -> str:
    return json.dumps(meta, ensure_ascii=False)


def report_view(report: InterviewReport) -> dict:
    return entity(report, "interview_id", "model", "rubric", "prompt_version", "status", "result")


def get_turns(db: DB, interview_id: str, sim_meta: dict | None = None) -> list[dict]:
    meta_map = (sim_meta or {}).get("meta", {})
    fb_map = (sim_meta or {}).get("feedbacks", {})
    rows = db.scalars(
        select(InterviewTurn).where(InterviewTurn.interview_id == interview_id)
        .order_by(InterviewTurn.position)
    )
    items = []
    for row in rows:
        item = entity(row, "position", "question", "answer")
        turn_meta = meta_map.get(row.id) or {}
        item["topic"] = turn_meta.get("topic")
        item["is_followup"] = bool(turn_meta.get("is_followup", False))
        item["feedback"] = fb_map.get(row.id)
        items.append(item)
    return items


def interview_view(db: DB, row: Interview, *, detailed: bool = False) -> dict:
    revision = require(db, JobRevision, row.job_revision_id)
    job = require(db, Job, revision.job_id)
    version = require(db, ResumeVersion, row.resume_version_id)
    sim_meta = _load_sim_meta(row)
    turns = get_turns(db, row.id, sim_meta)
    answered_count = sum(1 for turn in turns if turn["answer"].strip())
    result = entity(row, "source", "application_id", "job_revision_id", "resume_version_id")
    result.update(
        job_id=job.id,
        job_title=job.title,
        jd_number=revision.number,
        resume_title=version.title,
        simulation_status=sim_meta.get("status") if row.source == "simulated" else None,
        max_turns=sim_meta.get("max_turns") if row.source == "simulated" else None,
        focus=sim_meta.get("focus") if row.source == "simulated" else None,
        answered_count=answered_count,
    )
    if detailed:
        reports = db.scalars(
            select(InterviewReport).where(InterviewReport.interview_id == row.id)
            .order_by(InterviewReport.created_at.desc())
        )
        result.update(notes=row.notes, turns=turns, reports=[report_view(report) for report in reports])
    return result


@router.get("", response_model=list[InterviewView])
def list_interviews(db: DB):
    return [
        interview_view(db, row)
        for row in db.scalars(select(Interview).order_by(Interview.created_at.desc())).all()
    ]


@router.post("/simulate", status_code=201, response_model=InterviewDetail)
def start_simulation(payload: SimulateStartInput, db: DB):
    revision = require(db, JobRevision, payload.job_revision_id)
    version = require(db, ResumeVersion, payload.resume_version_id)
    if payload.application_id:
        application = require(db, Application, payload.application_id)
        previous_revision = require(db, JobRevision, application.job_revision_id)
        if previous_revision.job_id != revision.job_id:
            raise HTTPException(422, "模拟面试使用的 JD 与所选投递不属于同一岗位。")
    jd = revision.jd
    content = ResumeContent.model_validate(version.content)
    db.rollback()

    opening = start_mock_interview(jd, content, focus=payload.focus, max_turns=payload.max_turns)
    first_turn_id = new_id()
    meta = {
        "status": "in_progress",
        "max_turns": payload.max_turns,
        "focus": payload.focus,
        "feedbacks": {},
        "meta": {
            first_turn_id: {"topic": opening.topic, "is_followup": False},
        },
    }
    interview = Interview(
        job_revision_id=payload.job_revision_id,
        resume_version_id=payload.resume_version_id,
        application_id=payload.application_id,
        source="simulated",
        notes=_dump_sim_meta(meta),
    )
    db.add(interview)
    db.flush()
    db.add(InterviewTurn(
        id=first_turn_id,
        interview_id=interview.id,
        position=1,
        question=opening.question,
        answer="",
    ))
    commit(db)
    return interview_view(db, interview, detailed=True)


@router.post("/{interview_id}/answer", response_model=InterviewDetail)
def submit_answer(interview_id: str, payload: AnswerInput, db: DB):
    row = require(db, Interview, interview_id)
    if row.source != "simulated":
        raise HTTPException(422, "仅模拟面试支持在线提交回答。")
    meta = _load_sim_meta(row)
    if meta.get("status") != "in_progress":
        raise HTTPException(409, "当前模拟面试已结束，可以直接查看或生成复盘报告。")
    turn_rows = list(db.scalars(
        select(InterviewTurn).where(InterviewTurn.interview_id == row.id).order_by(InterviewTurn.position)
    ))
    if not turn_rows or turn_rows[-1].answer.strip():
        raise HTTPException(409, "当前没有待回答的问题。")
    current_turn = turn_rows[-1]
    revision = require(db, JobRevision, row.job_revision_id)
    version = require(db, ResumeVersion, row.resume_version_id)
    jd = revision.jd
    content = ResumeContent.model_validate(version.content)
    max_turns = int(meta.get("max_turns") or 5)
    focus = str(meta.get("focus") or "comprehensive")

    history = [
        {"id": t.id, "question": t.question, "answer": payload.answer if t.id == current_turn.id else t.answer}
        for t in turn_rows
    ]
    current_turn_id = current_turn.id
    next_position = current_turn.position + 1
    db.rollback()

    step = advance_mock_interview(jd, content, history, focus=focus, max_turns=max_turns)

    row = require(db, Interview, interview_id)
    turn_to_update = require(db, InterviewTurn, current_turn_id)
    meta = _load_sim_meta(row)
    if meta.get("status") != "in_progress" or turn_to_update.answer.strip():
        raise HTTPException(409, "本轮回答已提交，请刷新页面。")

    turn_to_update.answer = payload.answer
    meta.setdefault("feedbacks", {})[current_turn_id] = step.feedback.model_dump()
    if step.should_finish or len(history) >= max_turns or not step.next_question.strip():
        meta["status"] = "completed"
    else:
        next_turn_id = new_id()
        meta.setdefault("meta", {})[next_turn_id] = {
            "topic": step.next_topic or ("深度追问" if step.is_followup else "延伸考察"),
            "is_followup": step.is_followup,
        }
        db.add(InterviewTurn(
            id=next_turn_id,
            interview_id=row.id,
            position=next_position,
            question=step.next_question.strip(),
            answer="",
        ))
    row.notes = _dump_sim_meta(meta)
    commit(db)
    return interview_view(db, row, detailed=True)


@router.post("/{interview_id}/finish", response_model=InterviewDetail)
def finish_simulation(interview_id: str, db: DB):
    row = require(db, Interview, interview_id)
    if row.source != "simulated":
        raise HTTPException(422, "仅模拟面试支持结束操作。")
    meta = _load_sim_meta(row)
    turn_rows = list(db.scalars(
        select(InterviewTurn).where(InterviewTurn.interview_id == row.id).order_by(InterviewTurn.position)
    ))
    answered = [t for t in turn_rows if t.answer.strip()]
    if not answered:
        raise HTTPException(422, "请至少完成 1 道题的回答后再结束面试。")
    for t in turn_rows:
        if not t.answer.strip():
            db.delete(t)
    meta["status"] = "completed"
    row.notes = _dump_sim_meta(meta)
    commit(db)
    return interview_view(db, row, detailed=True)


@router.post("/import", status_code=201, response_model=InterviewDetail)
def import_interview(payload: InterviewInput, db: DB):
    rev_id, version_id = payload.job_revision_id, payload.resume_version_id
    if payload.application_id:
        application = require(db, Application, payload.application_id)
        if application.status not in {"submitted", "manual_recorded", "unknown"}:
            raise HTTPException(422, "请选择有历史提交记录的投递。")
        rev_id = rev_id or application.job_revision_id
        version_id = version_id or application.resume_version_id
        revision = require(db, JobRevision, rev_id)
        previous_revision = require(db, JobRevision, application.job_revision_id)
        if previous_revision.job_id != revision.job_id:
            raise HTTPException(422, "面试使用的 JD 与历史投递不属于同一岗位。")
    if not rev_id or not version_id:
        raise HTTPException(422, "请选择用于复盘的 JD 版本和简历版本。")
    require(db, JobRevision, rev_id)
    require(db, ResumeVersion, version_id)
    interview = Interview(
        job_revision_id=rev_id, resume_version_id=version_id, application_id=payload.application_id,
        source=payload.source, notes=payload.notes,
    )
    db.add(interview)
    db.flush()
    db.add_all([
        InterviewTurn(interview_id=interview.id, position=index, **turn.model_dump())
        for index, turn in enumerate(payload.turns, 1)
    ])
    commit(db)
    return interview_view(db, interview, detailed=True)


@router.get("/{interview_id}", response_model=InterviewDetail)
def get_interview(interview_id: str, db: DB):
    return interview_view(db, require(db, Interview, interview_id), detailed=True)


@router.post("/{interview_id}/reports", status_code=201, response_model=ReportView)
def generate_report(interview_id: str, db: DB):
    row = require(db, Interview, interview_id)
    revision = require(db, JobRevision, row.job_revision_id)
    version = require(db, ResumeVersion, row.resume_version_id)
    sim_meta = _load_sim_meta(row)
    turns = get_turns(db, row.id, sim_meta)
    if row.source == "simulated":
        turns = [turn for turn in turns if turn["answer"].strip()]
        if not turns:
            raise HTTPException(422, "请至少回答 1 道题后再生成复盘报告。")
    jd = revision.jd
    content = ResumeContent.model_validate(version.content)
    db.rollback()
    try:
        result = make_review(jd, turns, content)
    except ModelError:
        report = InterviewReport(
            interview_id=interview_id, model=MODEL_LABEL, rubric=RUBRIC, prompt_version=PROMPT_VERSION,
            status="failed", result=None,
        )
        db.add(report)
        commit(db)
        raise
    report = InterviewReport(
        interview_id=interview_id, model=MODEL_LABEL, rubric=RUBRIC, prompt_version=PROMPT_VERSION,
        status="ready", result=result,
    )
    db.add(report)
    commit(db)
    return report_view(report)


@router.get("/{interview_id}/reports/{report_id}", response_model=ReportView)
def get_report(interview_id: str, report_id: str, db: DB):
    row = require(db, InterviewReport, report_id)
    if row.interview_id != interview_id:
        raise HTTPException(404, "该记录不存在此报告。")
    return report_view(row)


@router.delete("/{interview_id}", status_code=204)
def delete_interview(interview_id: str, db: DB):
    db.delete(require(db, Interview, interview_id))
    commit(db)
