"""变更记录：专业变更、个人记录、叠加计算、对账、接口。"""

from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from course_agent import changes as chg
from course_agent.api.main import app
from course_agent.audit import audit
from course_agent.models import Change, PlanPreference, StudentProfile
from course_agent.planner import plan
from course_agent.transcript import parse_transcript

SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "sample_transcript_cs_2023.xlsx"
CS, G = "计算机科学与技术", 2023


@pytest.fixture
def profile():
    records, grade = parse_transcript(SAMPLE.read_bytes())
    return StudentProfile(program=CS, grade=grade, records=records, current_semester=7, in_progress=["创新创业实践"])


def commit(profile=None, **kw):
    return chg.commit(Change(**kw), profile, CS, G)


def resolved_audit(profile):
    return audit(*chg.resolve(profile, CS, G))


def names(r):
    return {c.name for sp in r.semesters for c in sp.courses}


# ---------------- 专业变更
def test_replace_keeps_old_course_valid(profile):
    commit(scope="program", op="replace", course="操作系统", new_name="操作系统原理与实践", basis="测试")
    prog = chg.effective_program(CS, G)
    assert any(c.name == "操作系统原理与实践" for c in prog.courses)
    assert not any(c.name == "操作系统" for c in prog.courses)
    # 已经修过旧课的照样算，学分统计不变
    assert resolved_audit(profile).total_missing == 16
    # 新生规划排的是新课
    r = plan(prog, None, PlanPreference(from_scratch=True))
    assert "操作系统原理与实践" in names(r) and "操作系统" not in names(r)


def test_remove_elective_and_from_semester():
    commit(scope="program", op="remove", course="编译原理", from_semester=5)
    commit(scope="program", op="remove", course="机器学习", from_semester=5)  # 第 4 学期开，不受影响
    prog = chg.effective_program(CS, G)
    got = {c.name for c in prog.courses}
    assert "编译原理" not in got and "机器学习" in got
    assert any("不受影响" in s for s in prog.changes_applied)


def test_requirement_and_sum_warning(profile):
    p = chg.preview(Change(scope="program", op="modify", course="软件工程", credits=3), profile, CS, G)
    assert not p["errors"]
    assert any("专业必修" in w and "合计 38.5" in w for w in p["warnings"])
    commit(scope="program", op="requirement", category="专业必修", credits=38.5)
    prog = chg.effective_program(CS, G)
    assert prog.requirement("专业必修") == 38.5 and prog.total_required == 167


def test_semester_limit_used_by_planner():
    commit(scope="program", op="limit", max_credits=18)
    prog = chg.effective_program(CS, G)
    r = plan(prog, None, PlanPreference(from_scratch=True))
    assert any("变更记录里的" in e for e in r.explanation)


def test_unknown_course_suggests():
    p = chg.preview(Change(scope="program", op="remove", course="操作系"), None, CS, G)
    assert p["errors"] and "操作系统" in p["errors"][0]
    with pytest.raises(ValueError):
        commit(scope="program", op="remove", course="不存在的课")


def test_revoke_restores():
    e = commit(scope="program", op="remove", course="编译原理")["entry"]
    chg.revoke("program", e["id"], CS, G)
    assert any(c.name == "编译原理" for c in chg.effective_program(CS, G).courses)
    data = yaml.safe_load(chg.program_changes_path(chg.load_program(CS, G)).read_text(encoding="utf-8"))
    assert data["entries"][0]["status"] == "已撤销"  # 只改状态，不删


# ---------------- 个人记录
def test_exempt_counts_but_not_gpa(profile):
    before = resolved_audit(profile)
    commit(profile, scope="personal", op="exempt", course="创业基础", basis="教务批准")
    after = resolved_audit(profile)
    assert after.total_missing == before.total_missing - 1
    assert after.gpa == before.gpa


def test_add_elective_current_and_future(profile):
    p = profile.model_copy(deep=True)
    p.current_semester = 5
    commit(p, scope="personal", op="add", course="人机交互", semester=6)
    r = plan(*reversed(chg.resolve(p, CS, G)), PlanPreference())
    sem6 = next(sp for sp in r.semesters if sp.semester == 6)
    assert sum(c.name == "人机交互" for c in sem6.courses) == 1
    assert any(c.kind == "加课" for c in sem6.courses)


def test_retake_and_reconcile(profile):
    p = profile.model_copy(deep=True)
    p.current_semester = 1
    p.records = [r for r in p.records if r.semester_index <= 1]  # 只看第 1 学期：军事理论没过
    commit(p, scope="personal", op="retake", course="军事理论")
    r = plan(*reversed(chg.resolve(p, CS, G)), PlanPreference())
    sem2 = next(sp for sp in r.semesters if sp.semester == 2)
    assert sum(c.name == "军事理论" for c in sem2.courses) == 1  # 不重复排
    # 第 2 学期成绩出来：重修通过 → 自动标记已完成
    out = chg.reconcile(profile, CS, G)
    assert out["updates"] and "军事理论" in out["updates"][0]
    assert chg.load_entries("personal", chg.load_program(CS, G))[0].status == "已完成"


def test_drop_current_removes_in_progress(profile):
    commit(profile, scope="personal", op="drop", course="创新创业实践")
    p, _ = chg.resolve(profile, CS, G)
    assert "创新创业实践" not in p.in_progress
    assert resolved_audit(profile).total_in_progress == 0


def test_personal_needs_transcript():
    p = chg.preview(Change(scope="personal", op="retake", course="军事理论"), None, CS, G)
    assert p["errors"]


# ---------------- 接口
def test_api_preview_commit_revoke(profile):
    c = TestClient(app)
    body = {"change": {"scope": "personal", "op": "exempt", "course": "创业基础"}, "profile": profile.model_dump()}
    r = c.post("/api/changes/preview", json=body)
    assert r.status_code == 200 and r.json()["impact"]
    assert not chg.ledger_path().exists()  # 预览不写文件
    r = c.post("/api/changes/commit", json=body)
    assert r.status_code == 200 and r.json()["audit"]["total_missing"] == 15
    lst = c.get("/api/changes").json()
    assert lst["ledger"][0]["id"] == "me-001"
    r = c.post("/api/changes/revoke", json={"scope": "personal", "id": "me-001"})
    assert r.status_code == 200
    r = c.post("/api/audit", json={"profile": profile.model_dump()})
    assert r.json()["total_missing"] == 16
    r = c.post("/api/changes/commit", json={"change": {"scope": "program", "op": "remove", "course": "无此课"}})
    assert r.status_code == 400
    exp = c.get("/api/ledger/export")
    assert "entries" in exp.text
    r = c.post("/api/ledger/import", files={"file": ("l.yaml", exp.content)})
    assert r.status_code == 200 and r.json()["count"] == 1


def test_chat_tool_does_not_write(profile):
    from course_agent.agent.tools import build_tools

    tools = {t.name: t for t in build_tools(profile, CS, G)}
    msg = tools["propose_change"].invoke(
        {"type": "tool_call", "id": "1", "name": "propose_change",
         "args": {"scope": "program", "op": "replace", "course": "软件工程", "new_name": "软件工程导论"}})
    assert msg.artifact["type"] == "change_proposal" and "还没有写入" in msg.content
    assert not chg.program_changes_path(chg.load_program(CS, G)).exists()
