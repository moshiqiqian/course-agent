"""FastAPI 后端。

无状态：前端上传成绩单后拿到去掉个人信息的 profile，之后每次请求都带上它，后端不存任何学生数据。
前端打包后（frontend/dist）由这里一起提供，启动一个进程就能用。
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .. import changes as chg
from ..advise import course_table
from ..audit import audit
from ..models import Change, PlanPreference, StudentProfile
from ..planner import plan
from ..program import list_programs
from ..transcript import TranscriptError, current_semester_index, parse_transcript

BACKEND_DIR = Path(__file__).resolve().parents[3]
load_dotenv(BACKEND_DIR / ".env")
logging.basicConfig(level=logging.INFO)
log = logging.getLogger("course_agent")

@asynccontextmanager
async def lifespan(_app):
    """向量模型加载要一两分钟，启动时在后台先加载，第一次问规则时就不用等。"""
    if os.getenv("RAG_BACKEND", "bge").lower() == "bge":
        import threading

        from ..rag.retriever import get_retriever

        threading.Thread(target=get_retriever, daemon=True).start()
    yield


app = FastAPI(title="选课规划 Agent", version="0.2.0", lifespan=lifespan)


class ProfileReq(BaseModel):
    profile: StudentProfile


class PlanReq(BaseModel):
    profile: StudentProfile | None = None
    program: str = "计算机科学与技术"
    grade: int = 2023
    preference: PlanPreference = Field(default_factory=PlanPreference)


class ChangeReq(BaseModel):
    change: Change
    profile: StudentProfile | None = None
    program: str = "计算机科学与技术"
    grade: int = 2023


class RevokeReq(BaseModel):
    scope: str
    id: str
    program: str = "计算机科学与技术"
    grade: int = 2023


class ChatReq(BaseModel):
    history: list[dict]
    profile: StudentProfile | None = None
    program: str = "计算机科学与技术"
    grade: int = 2023


@app.get("/api/health")
def health():
    return {"ok": True, "llm": bool(os.getenv("DEEPSEEK_API_KEY")), "rag_backend": os.getenv("RAG_BACKEND", "bge")}


@app.get("/api/programs")
def programs():
    return list_programs()


@app.get("/api/program/{grade}/{name}")
def program_detail(grade: int, name: str):
    try:
        return chg.effective_program(name, grade).model_dump()
    except FileNotFoundError as e:
        raise HTTPException(404, str(e)) from e


@app.post("/api/transcript")
async def upload_transcript(file: UploadFile = File(...), program: str = Form("计算机科学与技术"),
                            grade: int | None = Form(None)):
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "文件太大了，成绩单一般不超过 1MB")
    try:
        records, g = parse_transcript(data, grade)
        chg.effective_program(program, g)
    except (TranscriptError, FileNotFoundError) as e:
        raise HTTPException(400, str(e)) from e
    profile = StudentProfile(program=program, grade=g, records=records, current_semester=current_semester_index(g))
    rec = chg.reconcile(profile, program, g)  # 新成绩单和个人记录对账
    a = audit(*chg.resolve(profile, program, g))
    # 可能在读的课：还没通过的必修课，供前端勾选「本学期在读」
    candidates = [m.name for c in a.categories for m in c.missing_courses]
    return {"profile": profile.model_dump(), "audit": a.model_dump(), "in_progress_candidates": candidates,
            "reconcile": rec}


@app.post("/api/audit")
def do_audit(req: ProfileReq):
    return audit(*chg.resolve(req.profile, req.profile.program, req.profile.grade)).model_dump()


@app.post("/api/plan")
def do_plan(req: PlanReq):
    profile, prog = chg.resolve(req.profile, req.profile.program if req.profile else req.program,
                                req.profile.grade if req.profile else req.grade)
    r = plan(prog, profile, req.preference)
    return {"plan": r.model_dump(), "next_semester": course_table(r, prog)}


@app.post("/api/chat")
def do_chat(req: ChatReq):
    from ..agent.graph import chat

    program = req.profile.program if req.profile else req.program
    grade = req.profile.grade if req.profile else req.grade
    try:
        return chat(req.history[-12:], req.profile, program, grade)
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from e
    except Exception as e:
        log.exception("chat failed")
        raise HTTPException(502, f"大模型调用失败：{e}") from e


@app.get("/api/elective-options")
def elective_options(program: str = "计算机科学与技术", grade: int = 2023):
    prog = chg.effective_program(program, grade)
    return [{"name": c.name, "credits": c.credits, "semester": c.semester}
            for c in prog.courses if c.category == "专业选修"]


# ---------- 变更记录 ----------
@app.get("/api/changes")
def list_changes(program: str = "计算机科学与技术", grade: int = 2023):
    return chg.listing(program, grade)


@app.post("/api/changes/preview")
def preview_change(req: ChangeReq):
    try:
        return chg.preview(req.change, req.profile, req.program, req.grade)
    except FileNotFoundError as e:
        raise HTTPException(400, str(e)) from e


@app.post("/api/changes/commit")
def commit_change(req: ChangeReq):
    try:
        out = chg.commit(req.change, req.profile, req.program, req.grade, by="网页确认")
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(400, str(e)) from e
    if req.profile:
        out["audit"] = audit(*chg.resolve(req.profile, req.program, req.grade)).model_dump()
    return out


@app.post("/api/changes/revoke")
def revoke_change(req: RevokeReq):
    try:
        return chg.revoke(req.scope, req.id, req.program, req.grade)
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@app.get("/api/ledger/export")
def export_ledger():
    p = chg.ledger_path()
    text = p.read_text(encoding="utf-8") if p.exists() else "# 还没有个人记录\nentries: []\n"
    return PlainTextResponse(text, media_type="application/x-yaml",
                             headers={"Content-Disposition": "attachment; filename=my-course-ledger.yaml"})


@app.post("/api/ledger/import")
async def import_ledger(file: UploadFile = File(...), program: str = Form("计算机科学与技术"),
                        grade: int = Form(2023)):
    import yaml

    try:
        data = yaml.safe_load((await file.read()).decode("utf-8")) or {}
        entries = [Change.model_validate({**e, "scope": "personal"}) for e in data.get("entries") or []]
        base = chg.load_program(program, grade)
    except Exception as e:
        raise HTTPException(400, f"文件格式不对：{e}") from e
    path = chg.save_entries("personal", base, entries)
    return {"count": len(entries), "path": str(path)}


# ---------- 前端静态文件 ----------
DIST = BACKEND_DIR.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        f = DIST / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(DIST / "index.html")


def run():
    import uvicorn

    uvicorn.run("course_agent.api.main:app", host="127.0.0.1", port=int(os.getenv("PORT", "18501")))

