"""首次使用前下载并检查检索模型：uv run python -m course_agent.rag.warmup"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[3] / ".env")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
os.environ.setdefault("RAG_BACKEND", "bge")

from .retriever import BgeRetriever, load_chunks

log = logging.getLogger("course_agent.warmup")


def main():
    t = time.time()
    r = BgeRetriever(load_chunks("计算机科学与技术", 2023), rerank=os.getenv("RAG_RERANK", "0") == "1")
    log.info("模型就绪，用时 %.0f 秒", time.time() - t)
    for q in ["通识选修课有什么要求", "第二课堂学分怎么获得", "修读年限是几年"]:
        hits = r.search(q, 3)
        log.info("Q %s → %s", q, [(c.page, round(s, 3), c.text[:30]) for c, s in hits])
    print("WARMUP_OK")


if __name__ == "__main__":
    main()
