"""变更记录：培养方案原件不动，变化另记一本账，计算时叠加。

    实际生效的规则 = 培养方案原件 + 专业变更记录（按时间顺序叠加）
    实际的学生情况 = 成绩单 + 个人记录（重修、加课、退课、免修、课程替代）

两本账：
- 专业变更（大家共用）：backend/data/changes/<年级>/<专业id>.yaml，跟着项目走、可以进 git；
- 个人记录（只影响自己）：项目根目录 mydata/ledger.yaml（可用 LEDGER_PATH 改位置），不进 git。

记录只增不删：撤销是把状态改成「已撤销」，留痕可追溯。
大模型只能「提出变更」（preview），写入要经过校验和用户点确认（commit）。
"""

from __future__ import annotations

import datetime as dt
import difflib
import os
from pathlib import Path

import yaml

from .audit import audit
from .models import CATEGORIES, Change, PlanCourse, PlannedItem, Program, Record, StudentProfile
from .program import DATA_DIR, load_program, norm
from .transcript import passed

CHANGES_DIR = DATA_DIR / "changes"
REPO_DIR = DATA_DIR.parents[1]

PROGRAM_OPS = {
    "add": "新增课程", "remove": "取消课程", "replace": "替换课程", "modify": "修改课程",
    "requirement": "修改学分要求", "limit": "学期学分上下限",
}
PERSONAL_OPS = {"retake": "重修", "add": "加课", "drop": "退课", "exempt": "免修", "substitute": "课程替代"}
ACTIVE_PROGRAM = "有效"
REVOKED = "已撤销"
PLANNED = "计划中"
DONE = "已完成"

_HEADER = {
    "program": (
        "# {grade} 级「{program}」培养方案变更记录（专业变更，大家共用）\n"
        "# 培养方案原件不动；这里记课程取消、替换、改学分、新开课、学分要求、学期学分上下限。\n"
        "# 可以手动改；改完刷新网页即生效。撤销请把 status 改成「已撤销」，不要删行。\n"
    ),
    "personal": (
        "# 我的选课记录（个人记录，只影响自己，不进 git）\n"
        "# 记重修、加课、退课、免修、课程替代。导入新成绩单时会自动对账。\n"
        "# 可以手动改；撤销请把 status 改成「已撤销」，不要删行。\n"
    ),
}


# ------------------------------------------------------------------ 存取
def ledger_path() -> Path:
    return Path(os.getenv("LEDGER_PATH") or REPO_DIR / "mydata" / "ledger.yaml")


def program_changes_path(program: Program) -> Path:
    return CHANGES_DIR / str(program.grade) / f"{program.id}.yaml"


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return data if isinstance(data, dict) else {}


def load_entries(scope: str, program: Program) -> list[Change]:
    if scope == "program":
        data = _read(program_changes_path(program))
    else:
        data = _read(ledger_path())
        # 个人记录只对应一个专业年级；换了专业就不套用
        if data.get("program") and (data.get("program"), int(data.get("grade", 0))) != (program.program, program.grade):
            return []
    out = []
    for e in data.get("entries") or []:
        e = dict(e)
        e.setdefault("scope", scope)
        out.append(Change.model_validate(e))
    return out


def _dump(entry: Change) -> dict:
    return {k: v for k, v in entry.model_dump().items() if v not in (None, "") and k != "scope"}


def save_entries(scope: str, program: Program, entries: list[Change]) -> Path:
    path = program_changes_path(program) if scope == "program" else ledger_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    body: dict = {"program": program.program, "grade": program.grade, "entries": [_dump(e) for e in entries]}
    text = _HEADER[scope].format(grade=program.grade, program=program.program)
    text += yaml.safe_dump(body, allow_unicode=True, sort_keys=False, width=120)
    if path.exists():  # 留一份上一版，改坏了可以找回
        path.with_suffix(path.suffix + ".bak").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
    return path


def _next_id(entries: list[Change], scope: str) -> str:
    prefix = "prog" if scope == "program" else "me"
    n = 1 + max([int(e.id.split("-")[-1]) for e in entries if e.id.split("-")[-1].isdigit()] or [0])
    return f"{prefix}-{n:03d}"


# ------------------------------------------------------------------ 查找
def find_course(courses: list[PlanCourse], name: str | None) -> int | None:
    if not name:
        return None
    n = norm(name)
    for i, c in enumerate(courses):
        if n in {norm(x) for x in [c.name, *c.aliases]}:
            return i
    return None


def suggest(names: list[str], name: str | None, k: int = 3) -> list[str]:
    if not name:
        return []
    by_norm = {norm(x): x for x in names}
    hits = difflib.get_close_matches(norm(name), list(by_norm), n=k, cutoff=0.4)
    sub = [x for x in names if norm(name) in norm(x) or norm(x) in norm(name)]
    return list(dict.fromkeys(sub + [by_norm[h] for h in hits]))[:k]


# ------------------------------------------------------------------ 叠加：专业变更
def apply_program_changes(base: Program, entries: list[Change]) -> Program:
    p = base.model_copy(deep=True)
    applied: list[str] = []
    for ch in entries:
        if ch.status == REVOKED:
            continue
        tag = f"〔{ch.id}〕{describe(ch)}"
        if ch.op == "add":
            p.courses.append(PlanCourse(
                name=ch.new_name or ch.course, category=ch.category, credits=ch.credits, semester=ch.semester,
                required=ch.required if ch.required is not None else ch.category not in ("专业选修", "通识选修"),
                note=_basis_note(ch),
            ))
        elif ch.op in ("remove", "replace", "modify"):
            i = find_course(p.courses, ch.course)
            if i is None:
                applied.append(tag + "（培养方案里找不到这门课，没有生效）")
                continue
            c = p.courses[i]
            if ch.from_semester and c.semester and c.semester < ch.from_semester:
                applied.append(tag + f"（这门课第 {c.semester} 学期开，早于生效学期，本年级不受影响）")
                continue
            if ch.op == "remove":
                del p.courses[i]
            else:
                if ch.op == "replace":
                    c.aliases = list(dict.fromkeys([*c.aliases, c.name]))  # 已经修过旧课的照样算
                    c.name = ch.new_name or c.name
                for f in ("category", "credits", "semester", "required"):
                    v = getattr(ch, f)
                    if v is not None:
                        setattr(c, f, v)
                c.note = "；".join(x for x in [c.note, _basis_note(ch)] if x)
        elif ch.op == "requirement":
            for r in p.categories:
                if r.key == ch.category:
                    r.required = ch.credits
            p.total_required = round(sum(r.required for r in p.categories), 2)
        elif ch.op == "limit":
            p.semester_limits[ch.semester or 0] = {"max": ch.max_credits, "min": ch.min_credits}
        applied.append(tag)
    p.changes_applied = applied
    return p


def _basis_note(ch: Change) -> str:
    return f"变更 {ch.id}" + (f"：{ch.basis}" if ch.basis else "") if ch.id else ""


def effective_program(name: str, grade: int) -> Program:
    base = load_program(name, grade)
    return apply_program_changes(base, load_entries("program", base))


# ------------------------------------------------------------------ 叠加：个人记录
def apply_ledger(profile: StudentProfile, program: Program, entries: list[Change]) -> tuple[StudentProfile, Program]:
    prof = profile.model_copy(deep=True)
    prog = program.model_copy(deep=True)
    cur = prof.current_semester
    planned = list(prof.planned)
    dropped = list(prof.dropped)
    for ch in entries:
        if ch.status == REVOKED:
            continue
        i = find_course(prog.courses, ch.course)
        pc = prog.courses[i] if i is not None else None
        name = pc.name if pc else ch.course
        if ch.op == "exempt":  # 免修：当作已通过，不计 GPA
            prof.records.append(Record(
                year="", term=0, semester_index=0, code=f"MX-{ch.id}", name=name,
                category=pc.category if pc else (ch.category or ""), credits=pc.credits if pc else (ch.credits or 0),
                score=None, score_text="免修", exam_type="免修",
            ))
        elif ch.op == "substitute":  # 课程替代：已修的 A 算作培养方案里的 B
            for r in prof.records:
                if norm(r.name) == norm(ch.substitute_with or "") and pc:
                    r.category = pc.category
            if pc and ch.substitute_with:
                pc.aliases = list(dict.fromkeys([*pc.aliases, ch.substitute_with]))
        elif ch.status != PLANNED:
            continue
        elif ch.op in ("retake", "add"):
            failed = next((r for r in prof.records if norm(r.name) == norm(name or "")), None)
            cat = (pc.category if pc else None) or ch.category or (failed.category if failed else "")
            credits = (pc.credits if pc else None) or ch.credits or (failed.credits if failed else 0)
            sem = ch.semester or cur + 1
            if sem <= cur and pc and norm(pc.name) not in {norm(x) for x in prof.in_progress}:
                prof.in_progress.append(pc.name)
            planned.append(PlannedItem(name=name, category=cat, credits=credits, semester=sem,
                                       kind="重修" if ch.op == "retake" else "加课", source=ch.id))
        elif ch.op == "drop":
            dropped.append(name)
            if (ch.semester or cur) <= cur:
                prof.in_progress = [x for x in prof.in_progress if norm(x) not in {norm(name), norm(ch.course or "")}]
    prof.planned = planned
    prof.dropped = dropped
    return prof, prog


def resolve(profile: StudentProfile | None, program_name: str, grade: int) -> tuple[StudentProfile | None, Program]:
    """所有计算的入口：拿到叠加了两本账之后的学生情况和培养方案。"""
    prog = effective_program(program_name, grade)
    if profile is None:
        return None, prog
    return apply_ledger(profile, prog, load_entries("personal", prog))


# ------------------------------------------------------------------ 说明
def describe(ch: Change) -> str:
    sem = f"第 {ch.semester} 学期" if ch.semester else ""
    since = f"，从第 {ch.from_semester} 学期起" if ch.from_semester else ""
    cr = f"{ch.credits:g} 学分" if ch.credits is not None else ""
    if ch.scope == "program":
        if ch.op == "add":
            return f"新增{ch.category or ''}「{ch.new_name or ch.course}」{cr}，{sem}开"
        if ch.op == "remove":
            return f"取消「{ch.course}」{since}"
        if ch.op == "replace":
            extra = "、".join(x for x in [ch.category, cr, sem and sem + "开"] if x)
            return f"「{ch.course}」换成「{ch.new_name}」" + (f"（{extra}）" if extra else "") + since
        if ch.op == "modify":
            extra = "、".join(x for x in [ch.category and "类别改为" + ch.category, cr and "学分改为" + cr,
                                          sem and "改到" + sem + "开",
                                          ch.required is not None and ("改为必修" if ch.required else "改为选修")] if x)
            return f"「{ch.course}」{extra}{since}"
        if ch.op == "requirement":
            return f"{ch.category} 学分要求改为 {ch.credits:g}"
        if ch.op == "limit":
            rng = "、".join(x for x in [ch.min_credits is not None and f"下限 {ch.min_credits:g}",
                                        ch.max_credits is not None and f"上限 {ch.max_credits:g}"] if x)
            return f"{sem or '每学期'}选课学分{rng}（不含通识选修）"
    else:
        if ch.op == "retake":
            return f"{sem or '下学期'}重修「{ch.course}」"
        if ch.op == "add":
            return f"{sem or '下学期'}加选「{ch.course}」" + (f"（{ch.category} {cr}）" if ch.category else "")
        if ch.op == "drop":
            return f"{sem}退掉「{ch.course}」".lstrip()
        if ch.op == "exempt":
            return f"「{ch.course}」免修"
        if ch.op == "substitute":
            return f"用已修的「{ch.substitute_with}」替代「{ch.course}」"
    return f"{ch.op} {ch.course or ''}"


# ------------------------------------------------------------------ 校验
def validate(ch: Change, profile: StudentProfile | None, program_name: str, grade: int) -> tuple[Change, list, list]:
    """返回（规范化后的变更, 错误, 提醒）。有错误就不能写入。"""
    ch = ch.model_copy()
    errors: list[str] = []
    warns: list[str] = []
    prog = effective_program(program_name, grade)
    names = [c.name for c in prog.courses]
    ops = PROGRAM_OPS if ch.scope == "program" else PERSONAL_OPS if ch.scope == "personal" else {}
    if not ops:
        return ch, ["scope 只能是 program（专业变更）或 personal（个人记录）"], []
    if ch.op not in ops:
        return ch, [f"不支持的操作「{ch.op}」，可选：{'、'.join(f'{k}={v}' for k, v in ops.items())}"], []
    if ch.category and ch.category not in CATEGORIES:
        errors.append(f"类别「{ch.category}」不对，只能是：{'、'.join(CATEGORIES)}")
    if ch.credits is not None and not (0 < ch.credits <= 20) and ch.op != "requirement":
        errors.append(f"学分 {ch.credits:g} 不合理")
    for f in ("semester", "from_semester"):
        v = getattr(ch, f)
        if v is not None and not 1 <= v <= 8:
            errors.append(f"学期要在 1～8 之间（现在是 {v}）")

    def need_course() -> int | None:
        i = find_course(prog.courses, ch.course)
        if i is None:
            s = suggest(names, ch.course)
            errors.append(f"培养方案里没有「{ch.course}」" + (f"，你是说：{'、'.join(s)}？" if s else ""))
        else:
            ch.course = prog.courses[i].name
        return i

    cur = profile.current_semester if profile else None
    if ch.scope == "program":
        if ch.op in ("remove", "replace", "modify"):
            i = need_course()
            if ch.op == "replace" and not ch.new_name:
                errors.append("替换课程要写新课名")
            if ch.op == "modify" and all(getattr(ch, f) is None for f in ("category", "credits", "semester", "required")):
                errors.append("修改课程要说明改什么（类别、学分、开课学期或必修/选修）")
            if i is not None and ch.op == "replace" and ch.new_name and find_course(prog.courses, ch.new_name) is not None:
                warns.append(f"培养方案里已经有「{ch.new_name}」，确认是替换而不是取消旧课？")
            if i is not None and ch.from_semester and (prog.courses[i].semester or 9) < ch.from_semester:
                warns.append(f"「{ch.course}」第 {prog.courses[i].semester} 学期开，早于生效学期，"
                             f"这条变更对 {grade} 级不起作用")
        elif ch.op == "add":
            if not (ch.new_name or ch.course):
                errors.append("新增课程要写课名")
            ch.new_name = ch.new_name or ch.course
            ch.course = None
            if find_course(prog.courses, ch.new_name) is not None:
                errors.append(f"培养方案里已经有「{ch.new_name}」")
            if not ch.category or ch.credits is None or not ch.semester:
                errors.append("新增课程要写类别、学分和开课学期")
        elif ch.op == "requirement":
            if not ch.category or ch.credits is None:
                errors.append("修改学分要求要写类别和新的学分数")
        elif ch.op == "limit":
            if ch.max_credits is None and ch.min_credits is None:
                errors.append("学分上下限至少写一个")
            if ch.max_credits is not None and ch.min_credits is not None and ch.min_credits > ch.max_credits:
                errors.append("下限不能大于上限")
        ch.status = ch.status or ACTIVE_PROGRAM
        if not errors:
            after = apply_program_changes(prog, [ch])
            warns += _sum_warnings(after)
    else:
        if profile is None:
            errors.append("个人记录要先导入成绩单")
            return ch, errors, warns
        best = {norm(r.name): r for r in profile.records}
        passed_names = {norm(r.name) for r in profile.records if passed(r)}
        if ch.op in ("retake", "add"):
            i = find_course(prog.courses, ch.course)
            if i is not None:
                ch.course = prog.courses[i].name
            elif ch.op == "retake" and norm(ch.course or "") in best:
                ch.course = best[norm(ch.course or "")].name
            elif not (ch.category and ch.credits):
                s = suggest(names + [r.name for r in profile.records], ch.course)
                errors.append(f"培养方案里没有「{ch.course}」" + (f"，你是说：{'、'.join(s)}？" if s else
                                                                  "；如果是外专业或通识选修课，请写类别和学分"))
            pc = prog.courses[i] if i is not None else None
            if ch.op == "retake" and not any(norm(r.name) == norm(ch.course or "") and not passed(r)
                                             for r in profile.records):
                warns.append(f"成绩单上没有「{ch.course}」没通过的记录，确认要重修？")
            if pc and {norm(x) for x in [pc.name, *pc.aliases]} & passed_names and ch.op == "add":
                errors.append(f"「{pc.name}」已经修过了")
            ch.semester = ch.semester or (cur + 1 if cur else None)
            if ch.semester and cur and ch.semester < cur:
                errors.append(f"第 {ch.semester} 学期已经过去了（现在是第 {cur} 学期）")
            if pc and ch.op == "add" and pc.semester and ch.semester and pc.semester != ch.semester:
                warns.append(f"培养方案写「{pc.name}」第 {pc.semester} 学期开，第 {ch.semester} 学期不一定开，选课时确认")
            if ch.semester and ch.semester > 8:
                errors.append("已经没有下一个学期了")
        elif ch.op == "drop":
            ch.semester = ch.semester or cur
            i = find_course(prog.courses, ch.course)
            if i is not None:
                ch.course = prog.courses[i].name
                if prog.courses[i].required:
                    warns.append(f"「{ch.course}」是必修课，退了以后还得找时间修，规划里会继续把它排上")
            elif not ch.course:
                errors.append("要写退哪门课")
        elif ch.op == "exempt":
            need_course()
            warns.append("免修要教务审批通过，确认已经批了再记")
        elif ch.op == "substitute":
            need_course()
            if norm(ch.substitute_with or "") not in passed_names:
                s = suggest([r.name for r in profile.records if passed(r)], ch.substitute_with)
                errors.append(f"成绩单上没有通过的「{ch.substitute_with}」" + (f"，你是说：{'、'.join(s)}？" if s else ""))
            warns.append("课程替代要教务认定，确认已经认定了再记")
        ch.status = ch.status or PLANNED
    return ch, errors, warns


def _sum_warnings(prog: Program) -> list[str]:
    w = []
    for cat in ("通识必修", "学科基础", "专业必修"):
        s = round(sum(c.credits for c in prog.courses if c.category == cat and c.required), 2)
        req = prog.requirement(cat)
        if abs(s - req) > 1e-6:
            w.append(f"改完后「{cat}」必修课合计 {s:g} 学分，学分要求是 {req:g}；"
                     f"如果学校同时改了要求，请再记一条「修改学分要求」")
    elec = round(sum(c.credits for c in prog.courses if c.category == "专业选修"), 2)
    if elec < prog.requirement("专业选修"):
        w.append(f"改完后专业选修课一共只有 {elec:g} 学分，不够要求的 {prog.requirement('专业选修'):g}")
    return w


# ------------------------------------------------------------------ 预览、写入、撤销
def _impact(profile: StudentProfile | None, program_name: str, grade: int, extra: Change | None) -> list[str]:
    if profile is None:
        return []
    p0, g0 = resolve(profile, program_name, grade)
    a0 = audit(p0, g0)
    prog = effective_program(program_name, grade)
    if extra is not None and extra.scope == "program":
        prog = apply_program_changes(prog, [extra])
    personal = load_entries("personal", prog) + ([extra] if extra is not None and extra.scope == "personal" else [])
    p1, g1 = apply_ledger(profile, prog, personal)
    a1 = audit(p1, g1)
    out = []
    for c0, c1 in zip(a0.categories, a1.categories, strict=True):
        if (c0.required, c0.missing, c0.in_progress) != (c1.required, c1.missing, c1.in_progress):
            parts = []
            if c0.required != c1.required:
                parts.append(f"要求 {c0.required:g} → {c1.required:g}")
            if c0.missing != c1.missing:
                parts.append(f"还缺 {c0.missing:g} → {c1.missing:g}")
            if c0.in_progress != c1.in_progress:
                parts.append(f"在读 {c0.in_progress:g} → {c1.in_progress:g}")
            out.append(f"{c0.category}：" + "，".join(parts))
    if a0.total_missing != a1.total_missing:
        out.append(f"离毕业还差：{a0.total_missing:g} → {a1.total_missing:g} 学分")
    if not out:
        out.append("你的学分统计不变" + ("（会影响之后的规划）" if extra and extra.op in ("retake", "add", "drop", "limit") else ""))
    return out


def preview(ch: Change, profile: StudentProfile | None, program_name: str, grade: int) -> dict:
    ch, errors, warns = validate(ch, profile, program_name, grade)
    impact = [] if errors else _impact(profile, program_name, grade, ch)
    scope_label = "专业变更（这个专业这个年级的所有人）" if ch.scope == "program" else "个人记录（只影响你自己）"
    return {
        "type": "change_proposal", "change": ch.model_dump(), "summary": describe(ch), "scope_label": scope_label,
        "op_label": (PROGRAM_OPS if ch.scope == "program" else PERSONAL_OPS).get(ch.op, ch.op),
        "errors": errors, "warnings": warns, "impact": impact,
    }


def commit(ch: Change, profile: StudentProfile | None, program_name: str, grade: int, by: str = "网页") -> dict:
    ch, errors, warns = validate(ch, profile, program_name, grade)
    if errors:
        raise ValueError("；".join(errors))
    base = load_program(program_name, grade)
    entries = load_entries(ch.scope, base)
    ch.id = _next_id(entries, ch.scope)
    ch.recorded_at = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    ch.recorded_by = by
    entries.append(ch)
    path = save_entries(ch.scope, base, entries)
    return {"entry": ch.model_dump(), "summary": describe(ch), "path": str(path), "warnings": warns}


def revoke(scope: str, entry_id: str, program_name: str, grade: int) -> dict:
    base = load_program(program_name, grade)
    entries = load_entries(scope, base)
    hit = next((e for e in entries if e.id == entry_id), None)
    if hit is None:
        raise ValueError(f"没有编号为 {entry_id} 的记录")
    hit.status = REVOKED
    hit.note = "；".join(x for x in [hit.note, dt.datetime.now().strftime("%Y-%m-%d %H:%M") + " 撤销"] if x)
    save_entries(scope, base, entries)
    return {"entry": hit.model_dump(), "summary": describe(hit)}


def listing(program_name: str, grade: int) -> dict:
    base = load_program(program_name, grade)
    rows = {}
    for scope in ("program", "personal"):
        ops = PROGRAM_OPS if scope == "program" else PERSONAL_OPS
        rows[scope] = [
            {**e.model_dump(), "summary": describe(e), "op_label": ops.get(e.op, e.op)}
            for e in load_entries(scope, base)
        ]
    return {
        "program_changes": rows["program"], "ledger": rows["personal"],
        "program_path": str(program_changes_path(base)), "ledger_path": str(ledger_path()),
    }


# ------------------------------------------------------------------ 导入成绩单时对账
def reconcile(profile: StudentProfile, program_name: str, grade: int) -> dict:
    """新成绩单和个人记录对一遍：计划的课出了及格成绩→已完成；退了的课成绩单上还有→问；类别对不上→问。"""
    base = load_program(program_name, grade)
    prog = effective_program(program_name, grade)
    entries = load_entries("personal", base)
    updates, questions = [], []
    changed = False
    for e in entries:
        if e.status != PLANNED:
            continue
        i = find_course(prog.courses, e.course)
        names = {norm(x) for x in ([prog.courses[i].name, *prog.courses[i].aliases] if i is not None else [])}
        names.add(norm(e.course or ""))
        recs = [r for r in profile.records if norm(r.name) in names]
        if e.op in ("retake", "add"):
            ok = [r for r in recs if passed(r) and r.semester_index >= (e.semester or 0)]
            if ok:
                r = ok[-1]
                e.status = DONE
                e.note = "；".join(x for x in [e.note, f"成绩单第 {r.semester_index} 学期 {r.score_text or r.score} 分，自动标为已完成"] if x)
                updates.append(f"「{e.course}」{PERSONAL_OPS[e.op]}已通过（{r.score_text or r.score}），记录标为已完成")
                changed = True
            elif e.semester and e.semester < profile.current_semester:
                questions.append(f"计划第 {e.semester} 学期{PERSONAL_OPS[e.op]}的「{e.course}」，成绩单上没有通过记录，修了吗？"
                                 "没修的话可以撤销这条记录或改到以后的学期")
        elif e.op == "drop" and any(r.semester_index == e.semester for r in recs):
            questions.append(f"你记过第 {e.semester} 学期退掉「{e.course}」，但成绩单上这学期还有这门课，退课成功了吗？")
    if changed:
        save_entries("personal", base, entries)
    odd = sorted({r.name for r in profile.records if r.category not in CATEGORIES})
    for n in odd:
        questions.append(f"成绩单上的「{n}」类别不在培养方案的六类里，算哪一类？可以记一条「课程替代」")
    return {"updates": updates, "questions": questions}
