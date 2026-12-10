"""培养方案条文检索。

- 默认：bge-m3（语义 + 关键词混合）召回 20 段，bge-reranker-v2-m3 重排取前 k 段。
- 没装向量依赖（pip 可选组 vector）或模型下载不到时，自动退回 BM25 关键词检索。
每段都带培养方案 PDF 页码，回答时用来注明出处。
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass
from functools import lru_cache

from ..program import DATA_DIR, load_program

log = logging.getLogger(__name__)
RULES_DIR = DATA_DIR / "rules"


@dataclass
class Chunk:
    text: str
    page: int
    source: str


def load_chunks(program: str = "计算机科学与技术", grade: int = 2023) -> list[Chunk]:
    path = RULES_DIR / load_program(program, grade).rules_file
    text = path.read_text(encoding="utf-8")
    chunks: list[Chunk] = []
    pieces = re.split(r"===== PDF第(\d+)页 =====", text)
    for i in range(1, len(pieces), 2):
        page = int(pieces[i])
        body = [ln.strip() for ln in pieces[i + 1].splitlines()]
        body = [ln for ln in body if ln and not re.fullmatch(r"\d{3}", ln)]
        # 按约 12 行一段切，前后重叠 3 行，避免表格行被切断后找不到
        step, size = 9, 12
        for j in range(0, max(1, len(body)), step):
            seg = " ".join(body[j : j + size])
            if len(seg) > 20:
                chunks.append(Chunk(text=seg, page=page, source=f"{program}培养方案"))
        # 再按句子切一遍：备注、规定类的句子单独成段，避免被表格数字淹没
        joined = "".join(body)
        for sent in re.split(r"(?<=[。；])|(?=备注：)|(?=\d\.[^\d])", joined):
            sent = sent.strip()
            if 15 <= len(sent) <= 200 and not re.search(r"(\d+\s+){4}", sent):
                chunks.append(Chunk(text=sent, page=page, source=f"{program}培养方案"))
    return chunks


class BM25Retriever:
    name = "bm25"

    def __init__(self, chunks: list[Chunk]):
        import jieba
        from rank_bm25 import BM25Okapi

        jieba.setLogLevel(logging.WARNING)
        self._cut = lambda s: [w for w in jieba.lcut_for_search(s) if w.strip()]
        self.chunks = chunks
        self.bm25 = BM25Okapi([self._cut(c.text) for c in chunks])

    def search(self, query: str, k: int = 4) -> list[tuple[Chunk, float]]:
        scores = self.bm25.get_scores(self._cut(query))
        idx = sorted(range(len(scores)), key=lambda i: -scores[i])[:k]
        return [(self.chunks[i], float(scores[i])) for i in idx if scores[i] > 0]


MODEL_FILES = ["*.json", "*.bin", "*.safetensors", "*.pt", "*.model", "*.txt"]
SKIP_FILES = ["imgs/*", "onnx/*"]


def local_model(repo: str) -> str:
    """只下载模型需要的文件（权重、分词器、配置），已下载过就直接用本地缓存。

    先从魔搭 ModelScope 下（国内快、不限流），失败再试 Hugging Face（可用 HF_ENDPOINT 指向镜像）。
    """
    errors = []
    try:
        from modelscope import snapshot_download as ms_download

        cache = os.getenv("MODELSCOPE_CACHE")
        return ms_download(repo, allow_patterns=MODEL_FILES, ignore_patterns=SKIP_FILES, cache_dir=cache)
    except Exception as e:  # noqa: BLE001
        errors.append(f"ModelScope: {e}")
    try:
        from huggingface_hub import snapshot_download

        return snapshot_download(repo, allow_patterns=MODEL_FILES, ignore_patterns=SKIP_FILES)
    except Exception as e:  # noqa: BLE001
        errors.append(f"HuggingFace: {e}")
    raise RuntimeError("模型下载失败：" + "；".join(errors))


class BgeRetriever:
    name = "bge-m3+reranker"

    def __init__(self, chunks: list[Chunk]):
        from FlagEmbedding import BGEM3FlagModel, FlagReranker

        self.chunks = chunks
        self.model = BGEM3FlagModel(local_model("BAAI/bge-m3"), use_fp16=False)
        self.reranker = FlagReranker(local_model("BAAI/bge-reranker-v2-m3"), use_fp16=False)
        enc = self.model.encode([c.text for c in chunks], return_dense=True, return_sparse=True)
        self.dense = enc["dense_vecs"]
        self.sparse = enc["lexical_weights"]

    def search(self, query: str, k: int = 4) -> list[tuple[Chunk, float]]:
        q = self.model.encode([query], return_dense=True, return_sparse=True)
        dense = self.dense @ q["dense_vecs"][0]
        sparse = [self.model.compute_lexical_matching_score(q["lexical_weights"][0], s) for s in self.sparse]
        hybrid = [0.7 * d + 0.3 * s for d, s in zip(dense, sparse)]
        top = sorted(range(len(hybrid)), key=lambda i: -hybrid[i])[:20]
        scores = self.reranker.compute_score([[query, self.chunks[i].text] for i in top], normalize=True)
        ranked = sorted(zip(top, scores), key=lambda t: -t[1])[:k]
        return [(self.chunks[i], float(s)) for i, s in ranked]


@lru_cache(maxsize=4)
def get_retriever(program: str = "计算机科学与技术", grade: int = 2023):
    chunks = load_chunks(program, grade)
    if os.getenv("RAG_BACKEND", "bge").lower() == "bge":
        try:
            r = BgeRetriever(chunks)
            log.info("检索：bge-m3 + 重排")
            return r
        except Exception as e:  # noqa: BLE001
            log.warning("向量检索不可用（%s），改用 BM25", e)
    return BM25Retriever(chunks)
