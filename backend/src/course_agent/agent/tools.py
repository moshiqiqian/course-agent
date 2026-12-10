"""Agent 可以调用的工具。

所有学分、规划都由确定性代码算出来；工具同时返回两样东西：
- content：给大模型看的简短文字摘要（用来写结论）；
- artifact：给前端渲染的结构化数据（学分表、课程建议表、四年总览），保证格式固定、数字准确。
"""

from __future__ import annotations

from typing import Literal

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from .. import changes as chg
from ..advise import course_table
from ..audit import audit
from ..models import Change, PlanPreference, StudentProfile
from ..planner import plan
from ..rag.retriever import get_retriever


class PlanArgs(BaseModel):
    mode: Literal["light_senior", "balanced", "none"] = Field(
        "balanced", description="light_senior=大四尽量少课；balanced=每学期尽量平均、轻松；none=不限，选课最少"
    )
    max_credits: float | None = Field(None, description="每学期学分上限（不含通识选修），用户没说就不填")
    min_credits: float | None = Field(None, description="每学期学分下限，用户没说就不填")
    include: list[str] = Field(default_factory=list, description="用户点名想选的专业选修课名")
    exclude: list[str] = Field(default_factory=list, description="用户不想选的课名")
    from_scratch: bool = Field(False, description="是否按新生从第 1 学期排（用户没上传成绩单或明确要求模拟时为 true）")


class RuleArgs(BaseModel):
    query: str = Field(description="要在培养方案里查的问题，例如「通识选修课有什么要求」")


class ChangeArgs(BaseModel):
    scope: Literal["program", "personal"] = Field(
        description="program=专业变更（学校改了培养方案，影响这个专业这个年级所有人）；"
                    "personal=个人记录（只关于这个学生自己：重修、加课、退课、免修、课程替代）"
    )
    op: Literal["add", "remove", "replace", "modify", "requirement", "limit",
                "retake", "drop", "exempt", "substitute"] = Field(
        description="program 可用：add 新开课 / remove 取消课程 / replace 换成别的课 / modify 改学分、学期、类别、必修选修 / "
                    "requirement 改某类别学分要求 / limit 学期选课学分上下限。"
                    "personal 可用：retake 重修 / add 加选 / drop 退课 / exempt 免修 / substitute 用已修课替代培养方案的课"
    )
    course: str | None = Field(None, description="涉及的课程名，尽量用用户原话里的课名，系统会纠正成培养方案里的名字")
    new_name: str | None = Field(None, description="replace 的新课名；program add 的新课名")
    category: str | None = Field(None, description="类别：通识必修/通识选修/学科基础/专业必修/专业选修/实践必修；用户没说就不填")
    credits: float | None = Field(None, description="学分（requirement 时是新的类别学分要求）；没说就不填")
    semester: int | None = Field(None, description="第几学期（1～8）。program add/modify：开课学期；"
                                                    "personal：哪个学期修/退。没说就不填（重修、加课默认下学期，退课默认本学期）")
    from_semester: int | None = Field(None, description="专业变更从第几学期起生效（1～8），「从下学期起」= 当前学期+1；没说就不填")
    required: bool | None = Field(None, description="modify 时改成必修(true)或选修(false)")
    max_credits: float | None = Field(None, description="limit：学分上限")
    min_credits: float | None = Field(None, description="limit：学分下限")
    substitute_with: str | None = Field(None, description="substitute：用哪门已经修过的课来替代")
    basis: str = Field("", description="依据，如「教务处 12 月通知」「辅导员说」；用户没说就写「用户口述」")


def build_tools(profile: StudentProfile | None, program_name: str, grade: int) -> list[StructuredTool]:
    raw_profile = profile
    profile, program = chg.resolve(profile, program_name, grade)

    def credit_summary() -> tuple[str, dict]:
        if profile is None:
            return "用户还没有上传成绩单，无法查学分。请提示用户先在「导入」页上传。", {}
        a = audit(profile, program)
        lines = [f"{c.category}：要求 {c.required:g}，已获 {c.earned:g}，在读 {c.in_progress:g}，还缺 {c.missing:g}"
                 + (f"（缺：{'、'.join(m.name + str(m.credits) + '分' for m in c.missing_courses)}）"
                    if c.missing_courses else "")
                 for c in a.categories]
        text = (f"毕业要求 {a.total_required:g} 学分；成绩单上已获 {a.total_earned:g}，计入毕业 {a.total_counted:g}，"
                f"还缺 {a.total_missing:g}（其中在读 {a.total_in_progress:g}）；GPA {a.gpa}。\n" + "\n".join(lines))
        if a.failed:
            text += "\n没通过且还没重修通过的课：" + "、".join(f"{f.name}（{f.score}分）" for f in a.failed) \
                + "。要问用户是否加入下学期计划。"
        if a.notes:
            text += "\n" + "\n".join(a.notes)
        return text, {"type": "credit_table", "data": a.model_dump()}

    def four_year_plan(**kw) -> tuple[str, dict]:
        pref = PlanPreference(**kw)
        if profile is None:
            pref.from_scratch = True
        r = plan(program, profile, pref)
        text = "\n".join(r.explanation)
        return text, {"type": "plan_overview", "data": r.model_dump()}

    def next_semester(**kw) -> tuple[str, dict]:
        pref = PlanPreference(**kw)
        if profile is None:
            pref.from_scratch = True
        r = plan(program, profile, pref)
        t = course_table(r, program)
        text = f"{t['label']} 建议：" + "；".join(
            f"{row['name']}（{row['category']} {row['credits']:g} 分，{row['reason']}）" for row in t["rows"]
        ) + f"。合计 {t['total']:g} 学分（不含通识选修）。"
        return text, t

    def search_rules(query: str) -> tuple[str, dict]:
        r = get_retriever(program_name, grade)
        hits = r.search(query, k=4)
        if not hits:
            return "培养方案里没找到相关内容。", {"type": "sources", "items": []}
        text = "\n".join(f"[培养方案第{c.page}页] {c.text}" for c, _ in hits)
        return text, {"type": "sources", "retriever": r.name,
                      "items": [{"page": c.page, "text": c.text, "score": round(s, 3)} for c, s in hits]}

    def propose_change(**kw) -> tuple[str, dict]:
        p = chg.preview(Change(**kw), raw_profile, program_name, grade)
        text = f"已生成确认卡：{p['op_label']}——{p['summary']}（{p['scope_label']}）。"
        if p["errors"]:
            text += "\n有问题，不能记录：" + "；".join(p["errors"]) + "。请把问题告诉用户，让他补充或更正后再提。"
        else:
            if p["warnings"]:
                text += "\n提醒：" + "；".join(p["warnings"])
            text += "\n影响：" + "；".join(p["impact"])
            text += "\n还没有写入，要等用户在界面上点「确认记录」。不要说已经记好了。"
        return text, p

    def list_changes() -> tuple[str, dict]:
        d = chg.listing(program_name, grade)
        rows = [("专业变更", e) for e in d["program_changes"]] + [("个人记录", e) for e in d["ledger"]]
        if not rows:
            return "还没有任何变更记录。", {"type": "change_list", **d}
        text = "\n".join(f"[{k}] {e['id']} {e['op_label']}：{e['summary']}（{e['status']}，{e['recorded_at']}，"
                         f"依据：{e.get('basis') or '无'}）" for k, e in rows)
        return text, {"type": "change_list", **d}

    return [
        StructuredTool.from_function(
            func=propose_change, name="propose_change", args_schema=ChangeArgs, response_format="content_and_artifact",
            description="用户说培养方案有变化（某课取消、换成别的课、改学分、新开课、学分要求或学期学分上下限变了），"
                        "或说自己的选课变动（重修、加选、退课、免修、课程替代）时调用。只生成确认卡，不会直接写入。",
        ),
        StructuredTool.from_function(
            func=list_changes, name="list_changes", response_format="content_and_artifact",
            description="查看已经记录的专业变更和个人记录（问「我记过哪些」「培养方案改过什么」时用）。",
        ),
        StructuredTool.from_function(
            func=credit_summary, name="get_credit_summary", response_format="content_and_artifact",
            description="查学分：各类别要求、已获、在读、还缺多少、缺哪些课、GPA、挂科情况。凡是问学分、能不能毕业、还差什么都用它。",
        ),
        StructuredTool.from_function(
            func=four_year_plan, name="plan_four_years", args_schema=PlanArgs, response_format="content_and_artifact",
            description="排四年（或剩余学期）的课程总览规划。用户提到大四少课、平均分布、每学期轻松、学分上限、想选/不想选某课时用。",
        ),
        StructuredTool.from_function(
            func=next_semester, name="suggest_next_semester", args_schema=PlanArgs,
            response_format="content_and_artifact",
            description="给出下学期具体选哪些课的建议表（课程、类别、学分、为什么、可以换成什么）。问「下学期选什么课」时用。",
        ),
        StructuredTool.from_function(
            func=search_rules, name="search_rules", args_schema=RuleArgs, response_format="content_and_artifact",
            description="在培养方案原文里查规定（学分要求、课程安排、第二课堂、通识选修模块等），返回原文和页码。",
        ),
    ]
