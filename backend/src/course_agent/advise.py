"""把规划结果整理成固定格式的「课程建议表」。

格式（2026-12-10 定）：课程建议一律给表格，列为
课程｜类别｜学分｜线上/线下｜开课学期｜为什么推荐｜可以换成
"""

from __future__ import annotations

from .models import PlanResult, Program
from .program import norm


def course_table(result: PlanResult, program: Program, semester: int | None = None) -> dict:
    todo = [sp for sp in result.semesters if not sp.done]
    if not todo:
        return {"type": "course_table", "semester": None, "label": "没有可排的学期", "rows": [], "total": 0}
    sp = next((s for s in todo if s.semester == semester), todo[0])
    chosen = {norm(c.name) for c in sp.courses}
    rows = []
    for c in sp.courses:
        pc = next((p for p in program.courses if norm(p.name) == norm(c.name)), None)
        if c.kind == "选修":
            alts = [
                p.name for p in program.courses
                if p.category == c.category and p.semester == sp.semester and norm(p.name) not in chosen
                and abs(p.credits - c.credits) <= 1
            ][:2]
            why = "补专业选修学分；按你的偏好排在这学期"
        elif c.kind == "重修":
            alts, why = [], "没通过，按你的记录重修"
        elif c.kind == "加课":
            alts, why = [], "按你的记录加选"
        elif c.kind == "实践":
            alts, why = [], "实践必修，培养方案规定在这学期做"
        else:
            alts = []
            why = "培养方案规定的必修课"
            if pc and pc.semester and pc.semester < sp.semester:
                why = f"必修课，原定第 {pc.semester} 学期，还没修，需补修（安排找教务确认）"
        rows.append({
            "name": c.name, "category": c.category, "credits": c.credits,
            "mode": "线下", "semester": pc.semester if pc else sp.semester,
            "reason": why, "alternatives": alts, "page": c.page, "kind": c.kind,
        })
    if sp.general_elective:
        rows.append({
            "name": "通识选修（自选）", "category": "通识选修", "credits": sp.general_elective,
            "mode": "线上或线下", "semester": None,
            "reason": "通识选修还没修满，这学期课少，适合选；不计入每学期选课学分",
            "alternatives": [], "page": program.general_elective.page, "kind": "通识选修",
        })
    return {
        "type": "course_table", "semester": sp.semester, "label": sp.label, "rows": rows,
        "total": sp.credits, "general_elective": sp.general_elective,
        "limit": result.preference.max_credits,
    }
