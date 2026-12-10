"""数据模型：培养方案、成绩记录、审核结果、规划结果。"""

from __future__ import annotations

from pydantic import BaseModel, Field

CATEGORIES = ["通识必修", "通识选修", "学科基础", "专业必修", "专业选修", "实践必修"]


# ---------- 培养方案 ----------
class PlanCourse(BaseModel):
    name: str
    category: str
    credits: float
    semester: int | None = None  # 开课学期 1～8
    weeks: str | None = None
    page: int | None = None  # 培养方案 PDF 页码
    required: bool = False
    default_selected: bool = False  # 大类统一排课的选修，默认算已选
    aliases: list[str] = Field(default_factory=list)
    slot: str | None = None  # 如「体育」：成绩单里按具体项目记
    note: str | None = None
    hours: dict | None = None


class Bucket(BaseModel):
    """按学分记的组合项，如第二课堂 4 学分 = 社会实践 + 劳动教育 + …"""

    name: str
    category: str
    credits: float
    members: list[str]
    page: int | None = None
    note: str | None = None


class CategoryReq(BaseModel):
    key: str
    required: float


class GeneralElective(BaseModel):
    credits: float
    rule: str
    page: int | None = None
    counts_toward_semester_limit: bool = False
    plan_items: list[dict] = Field(default_factory=list)


class Program(BaseModel):
    id: str
    rules_file: str
    program: str
    group: str | None = None
    grade: int
    degree: str | None = None
    source: str
    pages: list[int]
    total_required: float
    categories: list[CategoryReq]
    buckets: list[Bucket] = Field(default_factory=list)
    general_elective: GeneralElective
    courses: list[PlanCourse]

    def requirement(self, cat: str) -> float:
        return next(c.required for c in self.categories if c.key == cat)


# ---------- 成绩单 ----------
class Record(BaseModel):
    """成绩单的一行（已去掉姓名、学号）。"""

    year: str  # 学年，如 2023-2024
    term: int  # 学期 1/2
    semester_index: int  # 换算成第几学期（1～8）
    code: str
    name: str
    category: str  # 课程类别，去掉末尾的「课」
    nature: str = ""  # 课程性质（个别课为空，如社区劳动实践）
    credits: float
    score: float | None = None
    score_text: str = ""
    gpa_point: float | None = None
    exam_type: str = ""  # 正常考试 / 重修 / 补考
    module: str = ""  # 课程归属：网课、社科模块 …
    void: bool = False


class StudentProfile(BaseModel):
    program: str
    grade: int
    records: list[Record]
    current_semester: int  # 当前是第几学期
    in_progress: list[str] = Field(default_factory=list)  # 本学期在读、还没出成绩的课
    retake_plan: list[str] = Field(default_factory=list)  # 同意加入下学期的重修课


# ---------- 审核结果 ----------
class CourseRef(BaseModel):
    name: str
    category: str
    credits: float
    semester: int | None = None
    status: str = "未修"  # 未修 / 在读 / 未通过 / 待补考
    page: int | None = None
    note: str | None = None


class CategoryAudit(BaseModel):
    category: str
    required: float
    earned: float  # 实际拿到的（可能超出）
    counted: float  # 计入毕业的（不超过要求）
    in_progress: float
    missing: float  # 还缺
    missing_courses: list[CourseRef] = Field(default_factory=list)
    note: str | None = None


class FailedCourse(BaseModel):
    code: str
    name: str
    category: str
    credits: float
    score: float | None
    semester_index: int


class AuditResult(BaseModel):
    program: str
    total_required: float
    total_earned: float  # 页面上的「获得学分」
    total_counted: float  # 计入毕业的
    total_missing: float
    total_in_progress: float
    gpa: float | None
    categories: list[CategoryAudit]
    failed: list[FailedCourse]
    semester_credits: list[dict]  # [{semester, label, credits, general_elective}]
    notes: list[str] = Field(default_factory=list)


# ---------- 规划 ----------
class PlanPreference(BaseModel):
    mode: str = "balanced"  # light_senior（大四尽量少课）/ balanced（每学期平均）/ none
    max_credits: float | None = None  # 每学期上限（不含通识选修）
    min_credits: float | None = None
    include: list[str] = Field(default_factory=list)  # 一定要选的选修
    exclude: list[str] = Field(default_factory=list)  # 不想选的
    from_scratch: bool = False  # 模拟新生：从第 1 学期排


class PlannedCourse(BaseModel):
    name: str
    category: str
    credits: float
    kind: str  # 已修 / 在读 / 必修 / 选修 / 重修 / 实践
    locked: bool = False
    page: int | None = None


class SemesterPlan(BaseModel):
    semester: int
    label: str
    done: bool  # 已经修完的学期
    current: bool = False  # 本学期
    courses: list[PlannedCourse]
    credits: float  # 不含通识选修
    required_credits: float
    elective_credits: float
    general_elective: float = 0.0  # 建议放这学期的通识选修学分（单独算）
    over_limit: bool = False


class PlanResult(BaseModel):
    preference: PlanPreference
    semesters: list[SemesterPlan]
    elective_total: float
    elective_required: float
    general_elective_remaining: float
    explanation: list[str]
    feasible: bool = True
