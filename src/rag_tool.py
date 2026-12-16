import json
import sys
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ecommerce_voucher_copilot.knowledge_base import config
from ecommerce_voucher_copilot.knowledge_base.embedder import get_embedder
from ecommerce_voucher_copilot.knowledge_base.vector_store import get_client, get_collection
from hybrid import BM25Index, rrf_fuse

SIMILARITY_THRESHOLD = getattr(config, "SIMILARITY_THRESHOLD", 0.55)  # keyakinan tinggi
SIMILARITY_FLOOR = getattr(config, "SIMILARITY_FLOOR", 0.40)  # batas bawah penerimaan
RETRIEVAL_MODE = getattr(config, "RETRIEVAL_MODE", "dense")  # "dense" atau "hybrid" (vektor + BM25)
EXPAND_PARENT_DOCUMENT = getattr(config, "EXPAND_PARENT_DOCUMENT", True)
_BM25_CACHE: Dict[Any, BM25Index] = {}


def _supporting_chunks(col, source_file: str, used_ids: set, all_ids: List[str], all_sims: List[float]) -> List[Dict[str, Any]]:
    """Ambil potongan lain dari dokumen yang sama (parent-document retrieval).

    Syarat dan pembatasan (jarak, kuota, minimum) sering berada di bab lain pada SOP yang sama
    dan tidak mirip dengan kueri. Potongan ini hanya PENDUKUNG: tidak memengaruhi status/gerbang.
    """
    try:
        data = col.get(where={"file_sumber": source_file}, include=["documents", "metadatas"])
    except Exception:
        return []
    pos = {cid: k for k, cid in enumerate(all_ids)}
    rows = sorted(
        zip(data["ids"], data["documents"], data["metadatas"]),
        key=lambda r: (r[2] or {}).get("chunk_index", 0),
    )
    extra = []
    for cid, text, meta in rows:
        if cid in used_ids:
            continue
        meta = meta or {}
        section = meta.get("section_path", "Umum")
        extra.append({
            "sitasi": f"[{source_file} | {section}]",
            "sumber_dokumen": source_file,
            "bagian": section,
            "kode_batasan": meta.get("kode_batasan_terkait", "-"),
            "skor_similarity": all_sims[pos[cid]] if cid in pos else None,
            "keyakinan": "pendukung",
            "isi_kebijakan": text.strip(),
        })
    return extra


def _get_bm25(col) -> BM25Index:
    key = (getattr(col, "name", "col"), col.count())
    if key not in _BM25_CACHE:
        data = col.get(include=["documents", "metadatas"])
        _BM25_CACHE[key] = BM25Index(data["ids"], data["documents"], data["metadatas"])
    return _BM25_CACHE[key]


def _resolve_source_label(metadata: Dict[str, Any], chunk_id: str) -> str:
    """Memastikan label sumber dokumen selalu presisi untuk sitasi (mengatasi fallback DOC_UNKNOWN)."""
    for key in ("file_sumber", "source", "doc_id", "judul"):
        val = str(metadata.get(key, "")).strip()
        if val and val != "DOC_UNKNOWN":
            return val
    if "::" in chunk_id and not chunk_id.startswith("DOC_UNKNOWN"):
        return chunk_id.split("::")[0]
    return "SUMBER_TIDAK_DIKETAHUI"


def search_sop_knowledge_base(query: str, top_k: int = 3) -> str:
    """Mencari aturan kebijakan voucher, cashback, ongkir, retur, dan fraud pada korpus SOP internal."""
    if not query or not query.strip():
        return json.dumps({
            "status": "NO_RELEVANT_DOCUMENT",
            "message": "Kueri pencarian kosong.",
            "contexts": [],
        })

    try:
        embedder_key = getattr(config, "DEFAULT_MODEL_KEY", "minilm")
        embedder = get_embedder(embedder_key)
        client = get_client(getattr(config, "CHROMA_DIR", None))
        col = get_collection(
            client, getattr(config, "COLLECTION_NAME", "vouchers")
        )

        if col.count() == 0:
            return json.dumps({
                "status": "ERROR",
                "message": (
                    "Indeks ChromaDB kosong. Jalankan `uv run python "
                    "src/build_index.py` terlebih dahulu."
                ),
            })

        query_embedding = embedder.embed_queries([query.strip()])[0]
        results = col.query(
            query_embeddings=[query_embedding],
            n_results=col.count(),
            include=["documents", "metadatas", "distances"],
        )

        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]
        ids = results.get("ids", [[]])[0]
        sims = [round(1.0 - float(d), 4) for d in dists]
        best_similarity = max(sims) if sims else 0.0

        order = list(range(min(top_k, len(ids))))
        if RETRIEVAL_MODE == "hybrid" and best_similarity >= SIMILARITY_FLOOR:
            fused = rrf_fuse(ids, _get_bm25(col), query.strip(), top_k)
            pos = {cid: i for i, cid in enumerate(ids)}
            order = [pos[c] for c in fused if c in pos]

        accepted_chunks: List[Dict[str, Any]] = []
        used_ids = set()
        for i in order:
            similarity = sims[i]
            if similarity >= SIMILARITY_FLOOR:
                meta, cid = metas[i] or {}, ids[i]
                used_ids.add(cid)
                sumber = _resolve_source_label(meta, cid)
                section = meta.get("section_path", "Umum")
                accepted_chunks.append({
                    "sitasi": f"[{sumber} | {section}]",
                    "sumber_dokumen": sumber,
                    "bagian": section,
                    "kode_batasan": meta.get("kode_batasan_terkait", "-"),
                    "skor_similarity": similarity,
                    "keyakinan": "tinggi" if similarity >= SIMILARITY_THRESHOLD else "rendah",
                    "isi_kebijakan": docs[i].strip(),
                })

        primary_confident = any(c["keyakinan"] == "tinggi" for c in accepted_chunks)
        if accepted_chunks and EXPAND_PARENT_DOCUMENT:
            accepted_chunks += _supporting_chunks(col, accepted_chunks[0]["sumber_dokumen"], used_ids, ids, sims)

        if not accepted_chunks:
            return json.dumps(
                {
                    "status": "NO_RELEVANT_DOCUMENT",
                    "message": (
                        "Tidak ditemukan dokumen SOP internal dengan tingkat"
                        f" kemiripan >= {SIMILARITY_FLOOR}. Agen WAJIB menolak"
                        " menjawab di luar domain dan dilarang mengarang fakta."
                    ),
                    "skor_tertinggi": best_similarity,
                    "contexts": [],
                },
                ensure_ascii=False,
            )

        if not primary_confident:
            return json.dumps(
                {
                    "status": "LOW_CONFIDENCE_CONTEXT",
                    "peringatan": (
                        "Kecocokan dokumen RENDAH. Gunakan hanya jika isinya benar-benar menjawab"
                        " pertanyaan, sebutkan bahwa kecocokannya rendah; jika tidak, nyatakan"
                        " informasi tidak tercantum pada SOP."
                    ),
                    "contexts": accepted_chunks,
                },
                ensure_ascii=False,
            )

        return json.dumps(
            {
                "status": "GROUNDED_CONTEXT_FOUND",
                "instruksi_sitasi": (
                    "Gunakan HANYA fakta dari daftar `contexts` di bawah ini dan"
                    " cantumkan tag `sitasi` persis seperti tertulis di setiap"
                    " klaim."
                ),
                "contexts": accepted_chunks,
            },
            ensure_ascii=False,
        )
    except Exception as exc:
        return json.dumps({
            "status": "ERROR",
            "message": f"Gagal melakukan retrieval RAG: {exc}",
        })