"""学分审核：已有多少、还缺多少、缺哪些课。

规则（2026-12-10 与本人逐条确认，见项目数据说明.md）：
1. 每个类别各自达标，多修的学分不能抵别的类别。
2. 本专业培养方案课程表里列出的必修课必须修；教务系统里有、培养方案没列的课只算学分。
3. 同一门课重修只算一次，以通过的那次为准。
4. 通识选修只看总学分（另提示美学与艺术模块要求），不计入每学期选课学分。
"""

from __future__ import annotations

from collections import defaultdict

from .models import (
    CATEGORIES,
    AuditResult,
    CategoryAudit,
    CourseRef,
    FailedCourse,
    PlanCourse,
    Program,
    Record,
    StudentProfile,
)
from .program import load_program, norm, semester_label
from .transcript import passed

SPORT_SLOT = "体育"


def _key(r: Record) -> str:
    return r.code or norm(r.name)


def collapse_attempts(records: list[Record]) -> dict[str, list[Record]]:
    """同一门课的多次考试（补考、重修）归到一起。"""
    groups: dict[str, list[Record]] = defaultdict(list)
    for r in records:
        groups[_key(r)].append(r)
    for g in groups.values():
        g.sort(key=lambda r: r.semester_index)
    return groups


def best_attempt(attempts: list[Record]) -> Record:
    ok = [r for r in attempts if passed(r)]
    if ok:
        return max(ok, key=lambda r: (r.score or 0))
    return attempts[-1]


def match_plan_courses(program: Program, passed_records: list[Record]) -> dict[str, Record]:
    """把培养方案里的课和成绩单里通过的课对上。返回 {培养方案课名: 成绩记录}。"""
    by_name = {norm(r.name): r for r in passed_records}
    matched: dict[str, Record] = {}
    used: set[str] = set()
    for c in program.courses:
        if c.slot:
            continue
        for n in [c.name, *c.aliases]:
            r = by_name.get(norm(n))
            if r and _key(r) not in used:
                matched[c.name] = r
                used.add(_key(r))
                break
    # 体育：成绩单按具体项目记（五人制足球(1)、乒乓球(1)…），按学期顺序填进体育与健康（一）～（四）
    slots = sorted([c for c in program.courses if c.slot == SPORT_SLOT], key=lambda c: c.semester or 0)
    sports = sorted(
        [r for r in passed_records if _key(r) not in used and (r.code.upper().startswith("TY") or "体育" in r.name)],
        key=lambda r: r.semester_index,
    )
    for c, r in zip(slots, sports):
        matched[c.name] = r
        used.add(_key(r))
    return matched


def compute_gpa(groups: dict[str, list[Record]]) -> float | None:
    """平均学分绩点：每门课取最好的一次，Σ(学分×绩点)/Σ学分。

    「课程性质」为空的课（如社区劳动实践）不计入。按这个口径，本人数据算出 3.424，
    与教务页面一致；不排除时是 3.429。该口径是从数据反推的，待学生手册确认。
    """
    num = den = 0.0
    for attempts in groups.values():
        r = best_attempt(attempts)
        if r.gpa_point is None or r.credits <= 0 or r.void or not r.nature:
            continue
        num += r.credits * r.gpa_point
        den += r.credits
    return round(num / den, 3) if den else None


def audit(profile: StudentProfile, program: Program | None = None) -> AuditResult:
    program = program or load_program(profile.program, profile.grade)
    groups = collapse_attempts(profile.records)
    best = {k: best_attempt(v) for k, v in groups.items()}
    passed_recs = [r for r in best.values() if passed(r)]
    failed_recs = [r for r in best.values() if not passed(r)]
    matched = match_plan_courses(program, passed_recs)
    in_prog = {norm(n) for n in profile.in_progress}

    earned: dict[str, float] = defaultdict(float)
    for r in passed_recs:
        earned[r.category] += r.credits

    failed_names = {norm(r.name) for r in failed_recs}
    cats: list[CategoryAudit] = []
    notes: list[str] = []
    for cat in CATEGORIES:
        req = program.requirement(cat)
        got = round(earned.get(cat, 0.0), 2)
        missing_courses: list[CourseRef] = []
        note = None
        if cat not in ("专业选修", "通识选修"):
            for c in program.courses:
                if c.category == cat and c.required and c.name not in matched:
                    missing_courses.append(_ref(c, in_prog, failed_names))
            for b in program.buckets:
                if b.category != cat:
                    continue
                b_got = sum(r.credits for r in passed_recs if norm(r.name) in {norm(m) for m in b.members})
                if b_got < b.credits:
                    done = [m for m in b.members if norm(m) in {norm(r.name) for r in passed_recs}]
                    todo = [m for m in b.members if m not in done]
                    missing_courses.append(
                        CourseRef(
                            name=b.name,
                            category=cat,
                            credits=round(b.credits - b_got, 2),
                            status="在读" if any(norm(t) in in_prog for t in todo) else "未修",
                            page=b.page,
                            note=f"已拿到 {b_got:g}/{b.credits:g}（{('、'.join(done)) or '无'}），还差的一般是：{'、'.join(todo)}",
                        )
                    )
        course_gap = round(sum(m.credits for m in missing_courses), 2)
        missing = round(max(req - got, course_gap, 0.0), 2)
        in_progress = sum(m.credits for m in missing_courses if m.status == "在读")
        # 个人记录里本学期加选的课（选修、外专业课等，不在上面的缺课清单里）
        listed = {norm(m.name) for m in missing_courses}
        in_progress += sum(p.credits for p in profile.planned
                           if p.semester <= profile.current_semester and p.category == cat
                           and norm(p.name) not in listed)
        in_progress = round(min(in_progress, missing), 2)
        if cat == "专业选修" and missing > 0:
            note = f"还差 {missing:g} 学分，从本专业的专业选修课里任选"
        if cat == "通识选修":
            note = program.general_elective.rule + "；成绩单看不出模块，美学与艺术那门请自己核对"
            if got > req:
                note = f"多修了 {got - req:g} 学分，不能抵其他类别。" + note
        elif got > req:
            note = f"多修了 {got - req:g} 学分，不能抵其他类别"
        cats.append(
            CategoryAudit(
                category=cat,
                required=req,
                earned=got,
                counted=round(req - missing, 2),
                in_progress=in_progress,
                missing=missing,
                missing_courses=missing_courses,
                note=note,
            )
        )

    failed = [
        FailedCourse(
            code=r.code, name=r.name, category=r.category, credits=r.credits, score=r.score,
            semester_index=r.semester_index,
        )
        for r in failed_recs
    ]
    retaken = [v for v in groups.values() if len(v) > 1 and passed(best_attempt(v))]
    for v in retaken:
        first = v[0]
        notes.append(
            f"{first.name}：第 {first.semester_index} 学期 {first.score_text} 分没过，后来重修通过，只算一次学分"
        )

    notes += [f"按变更记录：{x}" for x in program.changes_applied]

    sem_rows = defaultdict(lambda: {"credits": 0.0, "general_elective": 0.0})
    for r in passed_recs:
        key = "general_elective" if r.category == "通识选修" else "credits"
        sem_rows[r.semester_index][key] += r.credits
    semester_credits = [
        {"semester": s, "label": semester_label(s), "credits": round(v["credits"], 2),
         "general_elective": round(v["general_elective"], 2)}
        for s, v in sorted(sem_rows.items())
        if s > 0
    ]

    total_missing = round(sum(c.missing for c in cats), 2)
    return AuditResult(
        program=program.program,
        total_required=program.total_required,
        total_earned=round(sum(r.credits for r in passed_recs), 2),
        total_counted=round(program.total_required - total_missing, 2),
        total_missing=total_missing,
        total_in_progress=round(sum(c.in_progress for c in cats), 2),
        gpa=compute_gpa(groups),
        categories=cats,
        failed=failed,
        semester_credits=semester_credits,
        notes=notes,
    )


def _ref(c: PlanCourse, in_prog: set[str], failed_names: set[str]) -> CourseRef:
    names = {norm(n) for n in [c.name, *c.aliases]}
    status = "在读" if names & in_prog else ("未通过" if names & failed_names else "未修")
    return CourseRef(name=c.name, category=c.category, credits=c.credits, semester=c.semester,
                     status=status, page=c.page, note=c.note)
