"""Pencarian hibrida: peringkat vektor (cosine) digabung peringkat kata kunci BM25 lewat RRF.

Dipakai bersama oleh rag_tool.py (produksi) dan eval_retrieval.py (evaluasi) agar logikanya identik.
Gerbang penolakan (threshold) tetap memakai cosine similarity vektor, bukan skor BM25.
"""
import re
from typing import Dict, List

RRF_K = 60
_STOP = set(
    "yang dan di ke dari untuk dengan atau apakah berapa bagaimana apa adalah pada itu ini saya "
    "akan dapat bisa jika kalau maka tidak ada oleh agar serta dalam".split()
)


def tokenize(text: str) -> List[str]:
    return [w for w in re.findall(r"\w+", text.lower()) if w not in _STOP]


class BM25Index:
    def __init__(self, ids: List[str], documents: List[str], metadatas: List[dict]):
        from rank_bm25 import BM25Okapi

        self.ids, self.metadatas, self.documents = ids, metadatas, documents
        self._bm25 = BM25Okapi([tokenize(d) for d in documents])

    def scores(self, query: str) -> List[float]:
        return list(self._bm25.get_scores(tokenize(query)))


def rrf_fuse(dense_ids: List[str], index: BM25Index, query: str, top_n: int) -> List[str]:
    """Gabungkan peringkat vektor dan BM25; kembalikan id chunk teratas."""
    scores = index.scores(query)
    bm_rank = sorted(range(len(index.ids)), key=lambda i: -scores[i])
    fused: Dict[str, float] = {}
    for rank, cid in enumerate(dense_ids):
        fused[cid] = fused.get(cid, 0.0) + 1.0 / (RRF_K + rank + 1)
    for rank, i in enumerate(bm_rank):
        if scores[i] > 0:
            fused[index.ids[i]] = fused.get(index.ids[i], 0.0) + 1.0 / (RRF_K + rank + 1)
    return sorted(fused, key=lambda c: -fused[c])[:top_n]
