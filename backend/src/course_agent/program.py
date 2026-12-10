"""读取结构化的培养方案，以及课程名称归一化。"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from .models import Program

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
PROGRAM_DIR = DATA_DIR / "programs"

_ROMAN = {"Ⅰ": "I", "Ⅱ": "II", "Ⅲ": "III", "Ⅳ": "IV", "Ⅴ": "V", "Ⅵ": "VI"}
_PAREN = str.maketrans({"（": "(", "）": ")", "“": "", "”": "", "\"": "", "　": ""})


def norm(name: str) -> str:
    """课程名归一化：去空格、统一括号和罗马数字、大小写。

    例：「大学英语 I（二）」「大学英语I(二)」→ 「大学英语i(二)」
    """
    s = name.strip().translate(_PAREN)
    for k, v in _ROMAN.items():
        s = s.replace(k, v)
    s = re.sub(r"\s+", "", s)
    return s.lower()


@lru_cache(maxsize=1)
def _index() -> dict[tuple[str, int], Path]:
    """文件名用英文（跨系统不乱码），专业名写在文件里面。"""
    idx = {}
    for p in sorted(PROGRAM_DIR.glob("*/*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        idx[(d["program"], int(d["grade"]))] = p
    return idx


def list_programs() -> list[dict]:
    """可选的专业。目前只有已整理并核对过的专业可用。"""
    return [{"program": prog, "grade": grade, "ready": True} for (prog, grade) in _index()]


@lru_cache(maxsize=32)
def load_program(name: str, grade: int = 2023) -> Program:
    path = _index().get((name, grade))
    if not path:
        raise FileNotFoundError(f"还没有整理 {grade} 级「{name}」的培养方案")
    return Program.model_validate(json.loads(path.read_text(encoding="utf-8")))


def semester_label(i: int) -> str:
    year = "一二三四"[(i - 1) // 2] if 1 <= i <= 8 else str((i - 1) // 2 + 1)
    return f"大{year}{'上' if i % 2 == 1 else '下'}（第{i}学期）"
