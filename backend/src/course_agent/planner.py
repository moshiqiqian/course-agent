"""四年课程规划：用约束求解器（OR-Tools CP-SAT）排课。

大模型不直接排课（会算错学分、排到不开课的学期），只负责把用户的话转成 PlanPreference，
排课由这里完成，保证：
- 每门课只放在培养方案写的开课学期；
- 专业选修学分刚好补齐要求（尽量不多选）；
- 每学期学分尽量在上下限之内（通识选修不计入，单独安排）；
- 再按偏好（大四尽量少课 / 每学期平均）找最合适的排法。
"""

from __future__ import annotations

from ortools.sat.python import cp_model

from .audit import audit as run_audit
from .audit import best_attempt, collapse_attempts, match_plan_courses
from .models import (
    AuditResult,
    PlannedCourse,
    PlanPreference,
    PlanResult,
    Program,
    SemesterPlan,
    StudentProfile,
)
from .program import load_program, norm, semester_label
from .transcript import passed

SCALE = 10  # 学分 ×10 变整数（0.3 学分 → 3）
LAST = 8
DEFAULT_MAX = 30.0


def _s(x: float) -> int:
    return round(x * SCALE)


def plan(
    program: Program | None = None,
    profile: StudentProfile | None = None,
    pref: PlanPreference | None = None,
) -> PlanResult:
    pref = pref or PlanPreference()
    if profile is None or pref.from_scratch:
        return _plan_from_scratch(program or load_program(profile.program if profile else "计算机科学与技术"), pref)
    program = program or load_program(profile.program, profile.grade)
    return _plan_for_student(program, profile, pref)


# ---------------------------------------------------------------- 学生模式
def _plan_for_student(program: Program, profile: StudentProfile, pref: PlanPreference) -> PlanResult:
    aud: AuditResult = run_audit(profile, program)
    groups = collapse_attempts(profile.records)
    best = [best_attempt(v) for v in groups.values()]
    passed_recs = [r for r in best if passed(r)]
    matched = match_plan_courses(program, passed_recs)
    in_prog = {norm(n) for n in profile.in_progress}
    cur = max(1, min(profile.current_semester, LAST))
    start = cur + 1  # 从下学期开始排
    notes: list[str] = []

    semesters: dict[int, list[PlannedCourse]] = {s: [] for s in range(1, LAST + 1)}
    # 已经修过的
    for r in passed_recs:
        if 1 <= r.semester_index <= LAST:
            semesters[r.semester_index].append(
                PlannedCourse(name=r.name, category=r.category, credits=r.credits, kind="已修", locked=True)
            )
    # 本学期在读
    for c in program.courses:
        if norm(c.name) in in_prog and c.name not in matched:
            semesters[cur].append(PlannedCourse(name=c.name, category=c.category, credits=c.credits,
                                                kind="在读", locked=True, page=c.page))
    shown = {norm(p.name) for p in semesters[cur]}
    for it in profile.planned:  # 个人记录里本学期加选的其他课
        if it.semester <= cur and norm(it.name) not in shown:
            semesters[cur].append(PlannedCourse(name=it.name, category=it.category, credits=it.credits,
                                                kind="在读", locked=True))

    fixed: dict[int, list[PlannedCourse]] = {s: [] for s in range(start, LAST + 1)}
    if start > LAST:
        notes.append("已经是最后一个学期，没有可以再排的学期了。")
    # 个人记录：打算以后修的课（重修、加课）
    planned_names: set[str] = set()
    planned_elective = planned_ge = 0.0
    for it in profile.planned:
        if it.semester <= cur:
            continue
        s = min(it.semester, LAST)
        planned_names.add(norm(it.name))
        if it.category == "专业选修":
            planned_elective += it.credits
        if it.category == "通识选修":
            planned_ge += it.credits
        fixed[s].append(PlannedCourse(name=it.name, category=it.category, credits=it.credits, kind=it.kind,
                                      locked=True))
        notes.append(f"「{it.name}」{it.kind}，按你的记录排在第 {s} 学期。")
    dropped = {norm(n) for n in profile.dropped}
    # 还没修的必修课
    for c in program.courses:
        names_c = {norm(n) for n in [c.name, *c.aliases]}
        if not c.required or c.name in matched or norm(c.name) in in_prog or names_c & planned_names:
            continue
        s = c.semester or start
        if s < start:
            s = min(start, LAST)
            notes.append(f"「{c.name}」原定第 {c.semester} 学期开，已经错过；先排在第 {s} 学期，补修安排要找教务确认。")
        if s in fixed:
            fixed[s].append(PlannedCourse(name=c.name, category=c.category, credits=c.credits,
                                          kind="实践" if c.category == "实践必修" else "必修", locked=True, page=c.page))
    # 同意重修的课
    for name in profile.retake_plan:
        r = next((x for x in best if norm(x.name) == norm(name)), None)
        if r and start <= LAST and norm(r.name) not in planned_names:
            fixed[start].append(PlannedCourse(name=r.name, category=r.category, credits=r.credits, kind="重修",
                                              locked=True))
            notes.append(f"「{r.name}」重修，排在第 {start} 学期（下学期），具体上课时间选课时才知道。")

    elec = next(c for c in aud.categories if c.category == "专业选修")
    elective_gap = max(0.0, elec.missing - elec.in_progress - planned_elective)
    taken_names = {norm(r.name) for r in passed_recs} | in_prog | planned_names
    candidates = [
        c for c in program.courses
        if c.category == "专业选修" and c.semester and c.semester >= start
        and not ({norm(n) for n in [c.name, *c.aliases]} & taken_names)
    ]
    if dropped:
        pref = pref.model_copy(update={"exclude": [*pref.exclude, *profile.dropped]})
    ge = next(c for c in aud.categories if c.category == "通识选修")
    ge_remaining = max(0.0, program.general_elective.credits - ge.earned - ge.in_progress - planned_ge)
    return _solve(program, pref, semesters, fixed, candidates, elective_gap, start, cur, ge_remaining, notes,
                  bucket_todo=[m for c in aud.categories for m in c.missing_courses if m.semester is None
                               and m.status != "在读"])


# ---------------------------------------------------------------- 新生模式
def _plan_from_scratch(program: Program, pref: PlanPreference) -> PlanResult:
    semesters: dict[int, list[PlannedCourse]] = {s: [] for s in range(1, LAST + 1)}
    fixed: dict[int, list[PlannedCourse]] = {s: [] for s in range(1, LAST + 1)}
    for c in program.courses:
        if c.required and c.semester:
            fixed[c.semester].append(PlannedCourse(name=c.name, category=c.category, credits=c.credits,
                                                   kind="实践" if c.category == "实践必修" else "必修",
                                                   locked=True, page=c.page))
    candidates = [c for c in program.courses if c.category == "专业选修" and c.semester]
    notes = ["模拟新生：从第 1 学期开始，按培养方案排满四年。"]
    bucket_todo = [
        type("B", (), {"name": b.name, "credits": b.credits, "note": b.note})() for b in program.buckets
    ]
    return _solve(program, pref, semesters, fixed, candidates, program.requirement("专业选修"), 1, 0,
                  program.general_elective.credits, notes, bucket_todo=bucket_todo)


# ---------------------------------------------------------------- 求解
def limits_for(program: Program, pref: PlanPreference, s: int) -> tuple[float | None, float | None]:
    """某学期的学分上下限：你在页面上填的优先，其次是专业变更里记的（该学期的，或「每学期」的）。"""
    lim = program.semester_limits.get(s) or program.semester_limits.get(0) or {}
    return (pref.max_credits or lim.get("max"), pref.min_credits or lim.get("min"))


def _solve(program, pref, semesters, fixed, candidates, elective_gap, start, cur, ge_remaining, notes,
           bucket_todo) -> PlanResult:
    plan_sems = list(range(start, LAST + 1))
    m = cp_model.CpModel()
    excl = {norm(n) for n in pref.exclude}
    incl = {norm(n) for n in pref.include}
    x = {}
    for i, c in enumerate(candidates):
        v = m.NewBoolVar(f"x{i}")
        names = {norm(n) for n in [c.name, *c.aliases]}
        if names & excl:
            m.Add(v == 0)
        if names & incl:
            m.Add(v == 1)
        if c.default_selected and start == 1:
            m.Add(v == 1)
        x[i] = v

    for n in incl:
        if not any(norm(c.name) == n or n in {norm(a) for a in c.aliases} for c in candidates):
            notes.append(f"想选的「{n}」不在还能选的课里（可能已经修过、开课学期已过或名称不对）。")

    gap = _s(max(0.0, elective_gap))
    elec_sum = sum(_s(c.credits) * x[i] for i, c in enumerate(candidates))
    if gap > 0:
        offered = sum(_s(c.credits) for c in candidates if not ({norm(n) for n in [c.name, *c.aliases]} & excl))
        if offered < gap:
            notes.append(f"剩下能选的专业选修只有 {offered / SCALE:g} 学分，不够补齐 {gap / SCALE:g} 学分。")
            m.Add(elec_sum == sum(x[i] * _s(c.credits) for i, c in enumerate(candidates)))
        else:
            m.Add(elec_sum >= gap)
    extra = m.NewIntVar(0, 1000, "extra")
    m.Add(extra >= elec_sum - gap)

    loads, over, under = {}, [], []
    for s in plan_sems:
        lim_max, lim_min = limits_for(program, pref, s)
        max_c = _s(lim_max) if lim_max else None
        min_c = _s(lim_min) if lim_min else None
        fixed_s = sum(_s(p.credits) for p in fixed.get(s, []) if p.category != "通识选修")
        load = m.NewIntVar(0, 2000, f"load{s}")
        m.Add(load == fixed_s + sum(_s(c.credits) * x[i] for i, c in enumerate(candidates) if c.semester == s))
        loads[s] = load
        if max_c is not None:
            o = m.NewIntVar(0, 2000, f"over{s}")
            m.Add(o >= load - max_c)
            over.append(o)
        if min_c is not None and s < LAST:  # 毕业学期只有论文和实习，不要求下限
            u = m.NewIntVar(0, 2000, f"under{s}")
            m.Add(u >= min_c - load)
            under.append(u)

    peak = m.NewIntVar(0, 2000, "peak")
    for s in plan_sems:
        m.Add(peak >= loads[s])
    # 平方和越小，各学期越接近平均（只看第 1～7 学期，第 8 学期只有论文和实习）
    squares = []
    for s in plan_sems:
        if s < LAST:
            sq = m.NewIntVar(0, 2000 * 2000, f"sq{s}")
            m.AddMultiplicationEquality(sq, [loads[s], loads[s]])
            squares.append(sq)
    spread = sum(squares) if squares else 0
    penalty = 100000 * (sum(over) + sum(under)) if (over or under) else 0
    senior = sum(loads[s] for s in plan_sems if s >= 7)
    if pref.mode == "light_senior":
        obj = penalty + 5000 * senior + 500 * extra + spread
    elif pref.mode == "balanced":
        obj = penalty + 20 * spread + 500 * extra
    else:
        obj = penalty + 500 * extra + peak
    m.Minimize(obj)

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = 5.0
    status = solver.Solve(m)
    feasible = status in (cp_model.OPTIMAL, cp_model.FEASIBLE)
    chosen = [c for i, c in enumerate(candidates) if feasible and solver.Value(x[i])]

    for s in plan_sems:
        semesters[s].extend(fixed.get(s, []))
        for c in chosen:
            if c.semester == s:
                semesters[s].append(PlannedCourse(name=c.name, category=c.category, credits=c.credits,
                                                  kind="选修", page=c.page))

    out: list[SemesterPlan] = []
    for s in range(1, LAST + 1):
        cs = semesters[s]
        main = [p for p in cs if p.category != "通识选修"]
        credits = round(sum(p.credits for p in main), 2)
        req = round(sum(p.credits for p in main if p.kind in ("必修", "实践", "重修")
                        or (p.kind in ("已修", "在读") and p.category != "专业选修")), 2)
        out.append(SemesterPlan(
            semester=s, label=semester_label(s), done=s < start, current=(s == cur),
            courses=cs, credits=credits, required_credits=req, elective_credits=round(credits - req, 2),
            general_elective=round(sum(p.credits for p in cs if p.category == "通识选修"), 2),
            over_limit=bool(limits_for(program, pref, s)[0] and s >= start
                            and credits > limits_for(program, pref, s)[0]),
        ))

    # 通识选修单独安排：放到负担最轻的学期（不计入每学期选课学分）
    # 每学期最多放一门（2 学分），优先放课少的学期；学期不够时再叠加
    ge_left = round(ge_remaining, 2)
    if ge_left > 0:
        pool = [sp for sp in out if (not sp.done or sp.current) and sp.semester < LAST]
        pool = pool or [sp for sp in out if not sp.done]
        chunk = 2.0
        while ge_left > 0 and pool:
            sp = min(pool, key=lambda p: (p.general_elective, p.credits, p.semester))
            add = min(chunk, ge_left)
            sp.general_elective = round(sp.general_elective + add, 2)
            ge_left = round(ge_left - add, 2)

    elec_total = round(sum(c.credits for c in chosen), 2)
    expl = _explain(pref, out, start, elec_total, elective_gap, ge_remaining, program, bucket_todo, feasible)
    return PlanResult(
        preference=pref, semesters=out, elective_total=elec_total,
        elective_required=round(max(0.0, elective_gap), 2),
        general_elective_remaining=round(ge_remaining, 2), explanation=notes + expl, feasible=feasible,
    )


def _explain(pref, out, start, elec_total, gap, ge_remaining, program, bucket_todo, feasible) -> list[str]:
    e: list[str] = []
    if not feasible:
        return ["没有找到能满足所有条件的排法，请放宽学分上下限或减少「一定要选」的课。"]
    mode = {"light_senior": "大四尽量少课", "balanced": "每学期尽量平均", "none": "不限"}.get(pref.mode, pref.mode)
    todo = [sp for sp in out if not sp.done]
    if todo:
        loads = "、".join(f"第{sp.semester}学期 {sp.credits:g}" for sp in todo)
        e.append(f"按「{mode}」排，各学期学分（不含通识选修）：{loads}。")
    if gap > 0:
        e.append(f"专业选修还缺 {gap:g} 学分，这次选了 {elec_total:g} 学分。")
    elif start > 1:
        e.append("专业选修学分已经修满，不再安排专业选修。")
    if pref.mode == "light_senior":
        senior = sum(sp.credits for sp in out if sp.semester >= 7 and not sp.done)
        e.append(f"大四（第7、8学期）合计 {senior:g} 学分，主要是创新创业实践、毕业实习和毕业论文这些必须在大四做的。")
    has_limit = pref.max_credits or any(v.get("max") for v in program.semester_limits.values())
    if has_limit:
        bad = [sp for sp in todo if sp.over_limit]
        src = "你填的" if pref.max_credits else "变更记录里的"
        if bad:
            e.append(f"这些学期超过{src}学分上限，主要是必修课，挪不走："
                     + "、".join(f"第{sp.semester}学期 {sp.credits:g}" for sp in bad) + "。")
        else:
            e.append(f"每学期都没超过{src}学分上限。")
    if ge_remaining > 0:
        where = "、".join(f"第{sp.semester}学期 {sp.general_elective:g}" for sp in out
                          if sp.general_elective and (not sp.done or sp.current))
        e.append(f"通识选修还要 {ge_remaining:g} 学分，单独算、不占每学期选课学分，建议放在：{where}。"
                 f"{program.general_elective.rule}。")
    for b in bucket_todo:
        e.append(f"「{b.name}」还要 {b.credits:g} 学分，是课外活动，不排进课表，按学校通知完成。")
    return e
