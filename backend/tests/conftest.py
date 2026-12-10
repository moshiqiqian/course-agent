"""测试不碰真实的变更记录：专业变更和个人记录都写到临时目录。"""

import pytest

from course_agent import changes


@pytest.fixture(autouse=True)
def isolated_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(changes, "CHANGES_DIR", tmp_path / "changes")
    monkeypatch.setenv("LEDGER_PATH", str(tmp_path / "mydata" / "ledger.yaml"))
    return tmp_path
