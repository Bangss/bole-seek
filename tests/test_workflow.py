from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from hashlib import sha256
from io import BytesIO
from threading import Event
from uuid import uuid4

import pytest
from docx import Document
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfReader
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from backend import core, delivery, main
from backend.db import Base, session
from backend.documents import render_docx, render_pdf, resume_lines, structure_resume
from backend.models import SendAttempt, now


TEXT = "陆沐\n工作经历\n维护内部服务，使用 Java 编写订单服务\n专业技能\n熟悉 Docker 和 PostgreSQL"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'test.sqlite3'}")
    monkeypatch.setattr(core, "source_path", lambda key: tmp_path / "sources" / key)

    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _record):
        connection.execute("PRAGMA foreign_keys = ON")

    Base.metadata.create_all(engine)

    def test_session():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    main.app.dependency_overrides[session] = test_session
    with TestClient(main.app, base_url="http://localhost") as http:
        yield http, engine
    main.app.dependency_overrides.clear()
    engine.dispose()


def json_ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json()


def create_version(http, source, title="陆沐 · 基础简历", **updates):
    return json_ok(http.post("/api/v1/resume-versions", json={
        "source_id": source["id"], "title": title, "content": source["preview"], **updates,
    }), 201)


def create_job(http, title, jd):
    return json_ok(http.post("/api/v1/jobs", json={
        "title": title, "jd": jd, "company": "示例公司",
        "url": "https://example.com/jobs", "email": "recruiting@example.com",
    }), 201)


def create_draft(http):
    source = json_ok(http.post("/api/v1/resume-sources", data={"text": TEXT}), 201)
    resume = create_version(http, source)
    job = create_job(http, "Java 开发", "熟悉 Java 和 PostgreSQL。")
    data = {
        "job_revision_id": job["current_revision"]["id"], "resume_version_id": resume["id"],
        "recipient": "recruiting@example.com", "subject": "简历投递", "body": "您好，简历见附件。",
        "format": "docx",
    }
    draft = json_ok(http.post("/api/v1/applications", json=data), 201)
    return job, resume, draft


def preview(http, draft):
    return json_ok(http.post(
        f"/api/v1/applications/{draft['id']}/preview", json={"revision": draft["revision"]},
    ))


def to_send(snapshot, mock_result="submitted"):
    return {**{key: snapshot[key] for key in ("revision", "fingerprint")},
            "request_key": uuid4().hex, "mock_result": mock_result}


def test_chinese_import_and_scan_fallback(client):
    http, _ = client
    content = structure_resume(resume_lines(TEXT))
    for extension, content_type, data in (
        ("pdf", "application/pdf", render_pdf(content)),
        ("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", render_docx(content)),
    ):
        record = json_ok(http.post(
            "/api/v1/resume-sources", files={"file": (f"陆沐.{extension}", data, content_type)},
        ), 201)
        assert record["status"] == "parsed"
        assert "陆沐" in record["text"] and "使用 Java 编写订单服务" in record["text"]
        assert len(record["preview"]["sections"]) >= 3

    stream = BytesIO()
    page = Canvas(stream)
    page.drawImage(ImageReader(Image.new("RGB", (32, 32), "white")), 10, 10)
    page.save()
    scan = json_ok(http.post("/api/v1/resume-sources", files={
        "file": ("扫描件.pdf", stream.getvalue(), "application/pdf"),
    }), 201)
    assert scan["status"] == "needs_text" and scan["preview"] == {"sections": []}
    added = create_version(http, scan, content=content.model_dump())
    assert added["source_id"] == scan["id"]
    assert http.post("/api/v1/resume-sources", files={
        "file": ("错误格式.pdf", b"abc", "application/pdf"),
    }).status_code == 415


def test_two_independent_optimizations_and_chinese_exports(client):
    http, _ = client
    source = json_ok(http.post("/api/v1/resume-sources", data={"text": TEXT}), 201)
    base = create_version(http, source)
    java = create_job(http, "Java 开发", "熟悉 Java 和 PostgreSQL。")
    kubernetes = create_job(http, "容器运维", "熟悉 Kubernetes 和 Docker。")
    optimized_versions = []
    for job in (java, kubernetes):
        jd_ref = job["current_revision"]["id"]
        saved = json_ok(http.post(f"/api/v1/jobs/{job['id']}/resume-optimizations", json={
            "resume_version_id": base["id"], "job_revision_id": jd_ref,
        }), 201)
        result = saved["result"]
        assert saved["model"] == "mock"
        assert any(match["status"] == "supported" and match["evidence"] for match in result["matches"])
        if job == kubernetes:
            assert any(match["requirement"] == "Kubernetes" and match["status"] in {"missing", "adjacent"}
                       for match in result["matches"])
            assert "Kubernetes" not in str(result["draft"]) and "%" not in str(result["draft"])
        selected = result["changes"][0]
        point = next(point for section in base["content"]["sections"] for point in section["items"]
                     if point["id"] == selected["item_id"])
        assert point["text"] == selected["original"]
        changed = structure_resume(resume_lines(TEXT)).model_dump()
        accepted = next(
            point for section in changed["sections"] for point in section["items"]
            if point["text"] == selected["original"]
        )
        accepted["text"] = selected["text"] + "（已核对）"
        derived = create_version(http, source, title=job["title"] + " · 陆沐", content=changed,
                                 parent_id=base["id"], job_revision_id=jd_ref)
        optimized_versions.append(derived["id"])
        for export in ("pdf", "docx"):
            resp = http.get(f"/api/v1/resume-versions/{derived['id']}/export", params={"format": export})
            assert resp.is_success and "filename*=UTF-8''" in resp.headers["content-disposition"]
            if export == "pdf":
                pdf = PdfReader(BytesIO(resp.content))
                text = "\n".join(page.extract_text() for page in pdf.pages)
                fonts = pdf.pages[0]["/Resources"]["/Font"].values()
                assert any("/FontFile2" in font.get_object().get("/FontDescriptor", {}).get_object()
                           for font in fonts if "/FontDescriptor" in font.get_object())
            else:
                text = "\n".join(p.text for p in Document(BytesIO(resp.content)).paragraphs)
            assert "陆沐" in text and "已核对" in text
    assert len(set(optimized_versions)) == 2
    assert json_ok(http.get(f"/api/v1/resume-versions/{base['id']}"))["content"] == source["preview"]
    assert http.delete(f"/api/v1/resume-versions/{base['id']}").status_code == 409
    assert http.delete(f"/api/v1/resume-sources/{source['id']}").status_code == 204
    assert json_ok(http.get("/api/v1/resume-versions")) == []


def test_unknown_result_and_new_confirmation(client):
    http, _ = client
    _, _, draft = create_draft(http)
    path = f"/api/v1/applications/{draft['id']}"
    snapshot = preview(http, draft)
    assert preview(http, draft)["fingerprint"] == snapshot["fingerprint"]
    attachment = http.get(path + "/attachment", params={"fingerprint": snapshot["fingerprint"]})
    assert attachment.is_success and sha256(attachment.content).hexdigest() == snapshot["sha256"]
    first_payload = to_send(snapshot, mock_result="unknown")
    sent = json_ok(http.post(path + "/send", json=first_payload))
    assert sent["application"]["status"] == "unknown"
    duplicate = json_ok(http.post(path + "/send", json=first_payload))
    new_key = json_ok(http.post(path + "/send", json=to_send(snapshot)))
    assert duplicate["attempt"]["id"] == new_key["attempt"]["id"] == sent["attempt"]["id"]
    assert len(new_key["application"]["attempts"]) == 1
    assert http.post(path + "/preview", json={"revision": draft["revision"]}).status_code == 409
    recorded = json_ok(http.post(path + "/record", json={
        "outcome": "failed", "revision": draft["revision"], "note": "已核对发件记录。",
    }))
    assert recorded["status"] == "failed"
    assert http.post(path + "/send", json=to_send(snapshot)).status_code == 409
    fresh = preview(http, recorded)
    assert fresh["fingerprint"] != snapshot["fingerprint"]
    retried = json_ok(http.post(path + "/send", json=to_send(fresh)))
    assert retried["application"]["status"] == "submitted"
    assert len(retried["application"]["attempts"]) == 2
    old_attachment = http.get(path + "/attachment", params={
        "fingerprint": snapshot["fingerprint"], "attempt_id": sent["attempt"]["id"],
    })
    assert old_attachment.content == attachment.content


def test_concurrent_sends_and_stale_recovery(client, monkeypatch):
    http, engine = client
    _, _, draft = create_draft(http)
    path = f"/api/v1/applications/{draft['id']}"
    snapshot = preview(http, draft)
    entered, release = Event(), Event()
    calls = []

    def hold_send(payload, attachment, message_id, mock_result):
        calls.append(message_id)
        entered.set()
        assert release.wait(8)
        return "submitted", "测试服务已接收。"

    monkeypatch.setattr(delivery, "perform_send", hold_send)
    with ThreadPoolExecutor(max_workers=2) as pool:
        primary = pool.submit(http.post, path + "/send", json=to_send(snapshot))
        try:
            assert entered.wait(8)
            duplicate = json_ok(http.post(path + "/send", json=to_send(snapshot)))
            assert duplicate["application"]["status"] == "sending"
            assert len(calls) == 1
            with Session(engine) as db:
                attempt_row = db.scalar(select(SendAttempt))
                attempt_row.created_at = now() - timedelta(minutes=11)
                db.commit()
            recovered = json_ok(http.get(path))
            assert recovered["status"] == "unknown"
        finally:
            release.set()
        assert json_ok(primary.result())["application"]["status"] == "unknown"
    assert len(calls) == 1


def test_real_interview_uses_historical_versions_and_keeps_reports(client):
    http, _ = client
    job, version, draft = create_draft(http)
    path = f"/api/v1/applications/{draft['id']}"
    manual = json_ok(http.post(path + "/record", json={
        "outcome": "manual_recorded", "revision": draft["revision"], "note": "招聘网站已登记。",
    }))
    assert manual["status"] == "manual_recorded" and manual["channel"] == "web"
    updated = json_ok(http.patch(f"/api/v1/jobs/{job['id']}", json={
        "title": job["title"], "jd": "改为 Python 和 FastAPI。",
    }))
    assert updated["current_revision"]["id"] != draft["job_revision_id"]
    create_version(http, {"id": version["source_id"], "preview": version["content"]},
                   title="更新简历", parent_id=version["id"])
    response = json_ok(http.post("/api/v1/interviews/import", json={
        "application_id": draft["id"], "notes": "问：你怎样维护订单服务？",
        "turns": [
            {"question": "你怎样维护订单服务？", "answer": "我用 Java 编写订单服务，并用 PostgreSQL 记录订单。"},
            {"question": "技术难点是什么？", "answer": ""},
        ],
    }), 201)
    assert response["job_revision_id"] == draft["job_revision_id"] and response["jd_number"] == 1
    assert response["resume_version_id"] == version["id"]
    path = f"/api/v1/interviews/{response['id']}"
    report = json_ok(http.post(path + "/reports"), 201)
    assert report["result"]["evidence"]["score"] is None
    first = report["result"]["turns"][0]
    assert first["turn_id"] == response["turns"][0]["id"]
    assert first["quote"] in response["turns"][0]["answer"]
    json_ok(http.post(path + "/reports"), 201)
    assert len(json_ok(http.get(path))["reports"]) == 2
    assert json_ok(http.get(path + "/reports/" + report["id"])) == report
    assert http.delete(f"/api/v1/applications/{draft['id']}").status_code == 409


def test_api_rejects_cross_origin_writes(client):
    http, _ = client
    response = http.post("/api/v1/resume-sources", data={"text": TEXT}, headers={"Origin": "https://example.com"})
    assert response.status_code == 403
    assert json_ok(http.get("/api/v1/resume-sources")) == []


def test_simulated_interview_flow_with_instant_feedback_and_report(client):
    http, _ = client
    source = json_ok(http.post("/api/v1/resume-sources", data={"text": TEXT}), 201)
    resume = create_version(http, source)
    job = create_job(http, "Java 开发", "熟悉 Java、PostgreSQL 和 Docker 容器部署。")
    started = json_ok(http.post("/api/v1/interviews/simulate", json={
        "job_revision_id": job["current_revision"]["id"],
        "resume_version_id": resume["id"],
        "max_turns": 3,
        "focus": "comprehensive",
    }), 201)
    assert started["source"] == "simulated"
    assert started["simulation_status"] == "in_progress"
    assert len(started["turns"]) == 1 and started["turns"][0]["answer"] == ""

    after_first = json_ok(http.post(f"/api/v1/interviews/{started['id']}/answer", json={
        "answer": "我负责内部订单服务，使用 Java 和 PostgreSQL 实现核心下单链路，并通过索引优化解决了慢查询问题。",
    }))
    assert after_first["simulation_status"] == "in_progress"
    assert len(after_first["turns"]) == 2
    assert after_first["turns"][0]["feedback"]["score"] >= 1
    assert after_first["turns"][1]["answer"] == ""

    finished = json_ok(http.post(f"/api/v1/interviews/{started['id']}/finish"))
    assert finished["simulation_status"] == "completed"
    assert len(finished["turns"]) == 1

    report = json_ok(http.post(f"/api/v1/interviews/{started['id']}/reports"), 201)
    assert report["status"] == "ready"
    assert len(report["result"]["turns"]) == 1
