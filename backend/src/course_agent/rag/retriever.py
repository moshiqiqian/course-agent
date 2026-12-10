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
    """bge-m3 稠密 + 稀疏混合召回；rerank=True 时再用 bge-reranker-v2-m3 重排。

    实测（本人笔记本 CPU）：混合召回一次约 0.2 秒；加重排一次约 15 秒，对话里等不起，
    所以默认不重排，RAG_RERANK=1 时打开（做检索对比实验用）。
    """

    def __init__(self, chunks: list[Chunk], rerank: bool = False):
        from FlagEmbedding import BGEM3FlagModel

        self.chunks = chunks
        self.name = "bge-m3+reranker" if rerank else "bge-m3"
        self.model = BGEM3FlagModel(local_model("BAAI/bge-m3"), use_fp16=False)
        self.reranker = None
        if rerank:
            from FlagEmbedding import FlagReranker

            self.reranker = FlagReranker(local_model("BAAI/bge-reranker-v2-m3"), use_fp16=False)
        self.dense, self.sparse = self._encode_chunks(chunks)

    def _encode_chunks(self, chunks: list[Chunk]):
        """片段向量算一次就存到 data/index/，原文不变下次直接读（CPU 上现算要一分多钟）。"""
        import hashlib
        import pickle

        texts = [c.text for c in chunks]
        key = hashlib.sha1("\x00".join(texts).encode("utf-8")).hexdigest()[:16]
        cache = DATA_DIR / "index" / f"bge-m3-{key}.pkl"
        if cache.exists():
            with cache.open("rb") as f:
                d = pickle.load(f)  # 自己生成的本地文件
            return d["dense"], d["sparse"]
        enc = self.model.encode(texts, batch_size=16, max_length=512, return_dense=True, return_sparse=True)
        dense = enc["dense_vecs"]
        sparse = [{k: float(v) for k, v in w.items()} for w in enc["lexical_weights"]]
        cache.parent.mkdir(parents=True, exist_ok=True)
        with cache.open("wb") as f:
            pickle.dump({"dense": dense, "sparse": sparse}, f)
        return dense, sparse

    def search(self, query: str, k: int = 4) -> list[tuple[Chunk, float]]:
        q = self.model.encode([query], max_length=512, return_dense=True, return_sparse=True)
        dense = self.dense @ q["dense_vecs"][0]
        sparse = [self.model.compute_lexical_matching_score(q["lexical_weights"][0], s) for s in self.sparse]
        hybrid = [0.7 * d + 0.3 * s for d, s in zip(dense, sparse)]
        if self.reranker is None:
            top = sorted(range(len(hybrid)), key=lambda i: -hybrid[i])[:k]
            return [(self.chunks[i], float(hybrid[i])) for i in top]
        top = sorted(range(len(hybrid)), key=lambda i: -hybrid[i])[:20]
        scores = self.reranker.compute_score([[query, self.chunks[i].text] for i in top], normalize=True)
        ranked = sorted(zip(top, scores), key=lambda t: -t[1])[:k]
        return [(self.chunks[i], float(s)) for i, s in ranked]


_LOCK = __import__("threading").Lock()


def get_retriever(program: str = "计算机科学与技术", grade: int = 2023):
    """加锁：启动时后台在加载，这时来的提问等它加载完，不再重复加载一份。"""
    with _LOCK:
        return _get_retriever(program, grade)


@lru_cache(maxsize=4)
def _get_retriever(program: str, grade: int):
    chunks = load_chunks(program, grade)
    if os.getenv("RAG_BACKEND", "bge").lower() == "bge":
        try:
            r = BgeRetriever(chunks, rerank=os.getenv("RAG_RERANK", "0") == "1")
            log.info("检索：%s", r.name)
            return r
        except Exception as e:  # noqa: BLE001
            log.warning("向量检索不可用（%s），改用 BM25", e)
    return BM25Retriever(chunks)
