"""解析教务系统导出的成绩单 Excel。

只读取需要的列，姓名、学号等个人信息一律丢弃，不进入后续任何环节。
"""

from __future__ import annotations

import datetime as dt
import io
import re
import warnings

from openpyxl import load_workbook

from .models import Record

warnings.filterwarnings("ignore", message="Workbook contains no default style")

PASS_TEXT = {"合格", "通过", "及格", "中等", "良好", "优秀", "免修"}
DROP_COLUMNS = {"学号", "姓名"}  # 个人信息，读到也不保留

_COLS = {
    "学年": "year",
    "学期": "term",
    "课程代码": "code",
    "课程名称": "name",
    "课程类别": "category",
    "课程性质": "nature",
    "学分": "credits",
    "成绩": "score",
    "绩点": "gpa_point",
    "成绩性质": "exam_type",
    "课程归属": "module",
    "是否成绩作废": "void",
}


class TranscriptError(ValueError):
    pass


def _clean_cat(s: str | None) -> str:
    s = (s or "").strip()
    return s.removesuffix("课")


def _num(v) -> float | None:
    if v is None or v == "":
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def guess_grade(records: list[dict]) -> int:
    years = [int(r["year"][:4]) for r in records if re.match(r"\d{4}-\d{4}", r["year"])]
    if not years:
        raise TranscriptError("成绩单里没有找到学年信息")
    return min(years)


def current_semester_index(grade: int, today: dt.date | None = None) -> int:
    """按日期推算现在是第几学期：9 月～次年 1 月为第 1 学期，2～8 月为第 2 学期。"""
    today = today or dt.date.today()
    if today.month >= 9:
        start, term = today.year, 1
    elif today.month == 1:
        start, term = today.year - 1, 1
    else:
        start, term = today.year - 1, 2
    return (start - grade) * 2 + term


def parse_transcript(data: bytes, grade: int | None = None) -> tuple[list[Record], int]:
    try:
        wb = load_workbook(io.BytesIO(data), data_only=True)  # 教务导出的文件尺寸信息不对，不能用 read_only
    except Exception as e:
        raise TranscriptError("读不了这个文件，请上传教务系统导出的成绩单 .xlsx") from e
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        raise TranscriptError("成绩单是空的")
    header = [str(h).strip() if h is not None else "" for h in rows[0]]
    missing = [k for k in ("学年", "学期", "课程名称", "学分", "成绩") if k not in header]
    if missing:
        raise TranscriptError(f"成绩单缺少这些列：{'、'.join(missing)}")
    idx = {_COLS[h]: i for i, h in enumerate(header) if h in _COLS}

    raw = []
    for r in rows[1:]:
        if not r or all(v in (None, "") for v in r):
            continue
        d = {k: (r[i] if i < len(r) else None) for k, i in idx.items()}
        d = {k: ("" if v is None else str(v).strip()) for k, v in d.items()}
        raw.append(d)
    if grade is None:
        grade = guess_grade(raw)

    records: list[Record] = []
    for d in raw:
        year = d.get("year", "")
        term = int(_num(d.get("term")) or 1)
        sem = (int(year[:4]) - grade) * 2 + term if re.match(r"\d{4}", year) else 0
        score = _num(d.get("score"))
        records.append(
            Record(
                year=year,
                term=term,
                semester_index=sem,
                code=d.get("code", ""),
                name=d.get("name", ""),
                category=_clean_cat(d.get("category") or d.get("nature")),
                nature=_clean_cat(d.get("nature")),
                credits=_num(d.get("credits")) or 0.0,
                score=score,
                score_text=d.get("score", ""),
                gpa_point=_num(d.get("gpa_point")),
                exam_type=d.get("exam_type", ""),
                module=d.get("module", ""),
                void=d.get("void", "") == "是",
            )
        )
    return records, grade


def passed(r: Record) -> bool:
    if r.void:
        return False
    if r.score is not None:
        return r.score >= 60
    return r.score_text in PASS_TEXT
