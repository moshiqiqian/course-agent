"""核心规则测试。标准答案来自教务系统「学生学业情况查询」页面（2026-12-09 19:13）。"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from course_agent.api.main import app
from course_agent.audit import audit
from course_agent.models import PlanPreference, StudentProfile
from course_agent.planner import plan
from course_agent.program import load_program, norm
from course_agent.transcript import current_semester_index, parse_transcript

SAMPLE = Path(__file__).resolve().parents[2] / "samples" / "sample_transcript_cs_2023.xlsx"


@pytest.fixture(scope="module")
def profile():
    records, grade = parse_transcript(SAMPLE.read_bytes())
    return StudentProfile(program="计算机科学与技术", grade=grade, records=records, current_semester=7,
                          in_progress=["创新创业实践"])


def test_program_sums_match_requirements():
    p = load_program("计算机科学与技术", 2023)
    for cat in ["通识必修", "学科基础", "专业必修"]:
        assert sum(c.credits for c in p.courses if c.category == cat and c.required) == pytest.approx(p.requirement(cat))
    practice = sum(c.credits for c in p.courses if c.category == "实践必修") + sum(b.credits for b in p.buckets)
    assert practice == pytest.approx(p.requirement("实践必修"))


def test_parse_drops_personal_info():
    records, grade = parse_transcript(SAMPLE.read_bytes())
    assert grade == 2023 and len(records) == 74
    assert not hasattr(records[0], "student_id")


def test_audit_matches_official_page(profile):
    a = audit(profile)
    assert a.total_earned == 153  # 页面「获得总学分」
    assert a.total_missing == 16  # 166 − 150
    assert a.total_in_progress == 3
    assert a.gpa == pytest.approx(3.424, abs=0.0005)
    missing = {m.name: m.credits for c in a.categories for m in c.missing_courses}
    assert missing == {
        "创业基础": 1.0,
        "创新创业实践": 3.0,
        "毕业实习": 4.0,
        "毕业论文（设计）": 6.0,
        "第二课堂（含社会实践、劳动教育及其它活动）": 2.0,
    }
    ge = next(c for c in a.categories if c.category == "通识选修")
    assert ge.earned == 9 and ge.counted == 6  # 多修不外溢


def test_retake_counts_once(profile):
    a = audit(profile)
    assert a.failed == []  # 军事理论第 1 学期没过，第 2 学期重修通过
    assert any("军事理论" in n for n in a.notes)


def test_japanese_not_required(profile):
    """大学日语不在计科培养方案课程表里，不能算成缺课。"""
    a = audit(profile)
    assert not any("日语" in m.name for c in a.categories for m in c.missing_courses)


@pytest.mark.parametrize("mode", ["light_senior", "balanced", "none"])
def test_plan_from_scratch_valid(mode):
    prog = load_program("计算机科学与技术", 2023)
    r = plan(prog, None, PlanPreference(mode=mode, from_scratch=True))
    assert r.feasible
    assert r.elective_total >= 33
    offered = {norm(c.name): c.semester for c in prog.courses}
    for sp in r.semesters:
        for c in sp.courses:
            assert offered[norm(c.name)] == sp.semester  # 只排在开课学期
        assert sp.general_elective <= 2  # 通识选修分散、单独算


def test_light_senior_lighter_than_balanced():
    prog = load_program("计算机科学与技术", 2023)
    light = plan(prog, None, PlanPreference(mode="light_senior", from_scratch=True))
    bal = plan(prog, None, PlanPreference(mode="balanced", from_scratch=True))
    senior = lambda r: sum(s.credits for s in r.semesters if s.semester >= 7)
    spread = lambda r: max(s.credits for s in r.semesters[2:7]) - min(s.credits for s in r.semesters[2:7])
    assert senior(light) <= senior(bal)
    assert spread(bal) <= spread(light)


def test_include_exclude():
    prog = load_program("计算机科学与技术", 2023)
    r = plan(prog, None, PlanPreference(from_scratch=True, include=["机器学习"], exclude=["编译原理"]))
    names = {c.name for sp in r.semesters for c in sp.courses}
    assert "机器学习" in names and "编译原理" not in names


def test_retake_goes_to_next_semester(profile):
    p = profile.model_copy(deep=True)
    p.current_semester = 3
    p.retake_plan = ["线性代数Ⅰ"]
    r = plan(None, p, PlanPreference())
    assert any(c.kind == "重修" for c in r.semesters[3].courses)


def test_current_semester_index():
    import datetime as dt

    assert current_semester_index(2023, dt.date(2026, 12, 10)) == 7
    assert current_semester_index(2023, dt.date(2027, 3, 1)) == 8
    assert current_semester_index(2023, dt.date(2024, 1, 5)) == 1


def test_api_flow():
    c = TestClient(app)
    r = c.post("/api/transcript", files={"file": ("a.xlsx", SAMPLE.read_bytes())},
               data={"program": "计算机科学与技术"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["audit"]["total_missing"] == 16
    prof = body["profile"]
    assert "姓名" not in str(prof)
    r = c.post("/api/plan", json={"profile": prof, "preference": {"mode": "light_senior"}})
    assert r.status_code == 200
    assert r.json()["next_semester"]["semester"] == 8
    r = c.post("/api/transcript", files={"file": ("a.txt", b"not excel")})
    assert r.status_code == 400
