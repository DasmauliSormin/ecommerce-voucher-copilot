import json
import re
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

SIMILARITY_THRESHOLD = 0.35

_IN_DOMAIN_KEYWORDS = {
    "voucher",
    "kupon",
    "promo",
    "diskon",
    "cashback",
    "ongkir",
    "gratis",
    "belanja",
    "keranjang",
    "checkout",
    "bayar",
    "pembayaran",
    "saldo",
    "retur",
    "refund",
    "refunds",
    "fraud",
    "kecurangan",
    "stacking",
    "gabung",
    "penggabungan",
    "sop",
    "kebijakan",
    "syarat",
    "ketentuan",
    "minimal",
    "minimum",
    "maksimal",
    "maksimum",
    "toko",
    "platform",
    "akun",
    "transaksi",
    "pengiriman",
    "kurir",
    "pesanan",
    "barang",
    "produk",
    "katalog",
}

_OOD_KEYWORDS = {
    "resep",
    "masak",
    "memasak",
    "kue",
    "bolu",
    "pandan",
    "rendang",
    "daging",
    "sapi",
    "ayam",
    "goreng",
    "rebus",
    "panggang",
    "bumbu",
    "saham",
    "cuaca",
    "politik",
    "film",
    "lagu",
    "bola",
}


def _is_out_of_domain(query: str) -> bool:
    tokens = set(re.findall(r"[a-z0-9_]+", query.lower()))
    has_in_domain = bool(tokens & _IN_DOMAIN_KEYWORDS)
    has_ood = bool(tokens & _OOD_KEYWORDS)
    return has_ood and not has_in_domain


def _resolve_source_label(metadata: Dict[str, Any], chunk_id: str) -> str:
    """Memastikan label sumber dokumen selalu presisi untuk sitasi (mengatasi fallback DOC_UNKNOWN)."""
    for key in ("file_sumber", "source", "doc_id", "judul"):
        val = str(metadata.get(key, "")).strip()
        if val and val != "DOC_UNKNOWN":
            return val
    if "::" in chunk_id and not chunk_id.startswith("DOC_UNKNOWN"):
        return chunk_id.split("::")[0]
    return "SOP_Kebijakan_Voucher_BelanjaHemat.txt"


def search_sop_knowledge_base(query: str, top_k: int = 3) -> str:
    """Mencari aturan kebijakan voucher, cashback, ongkir, retur, dan fraud pada korpus SOP internal."""
    if not query or not query.strip():
        return json.dumps({
            "status": "NO_RELEVANT_DOCUMENT",
            "message": "Kueri pencarian kosong.",
            "contexts": [],
        })

    if _is_out_of_domain(query):
        return json.dumps(
            {
                "status": "NO_RELEVANT_DOCUMENT",
                "message": (
                    "Pertanyaan berada di luar domain kebijakan voucher dan e-commerce BelanjaHemat. "
                    "Agen WAJIB menolak menjawab di luar domain dan dilarang mengarang fakta."
                ),
                "contexts": [],
            },
            ensure_ascii=False,
        )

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
            n_results=min(top_k, col.count()),
            include=["documents", "metadatas", "distances"],
        )

        docs = results.get("documents", [[]])[0]
        metas = results.get("metadatas", [[]])[0]
        dists = results.get("distances", [[]])[0]
        ids = results.get("ids", [[]])[0]

        accepted_chunks: List[Dict[str, Any]] = []
        for doc_text, meta, dist, cid in zip(docs, metas, dists, ids):
            similarity = round(1.0 - float(dist), 4)
            if similarity >= SIMILARITY_THRESHOLD:
                sumber = _resolve_source_label(meta or {}, cid)
                section = (meta or {}).get("section_path", "Umum")
                kode_batasan = (meta or {}).get("kode_batasan_terkait", "-")
                accepted_chunks.append({
                    "sitasi": f"[{sumber} | {section}]",
                    "sumber_dokumen": sumber,
                    "bagian": section,
                    "kode_batasan": kode_batasan,
                    "skor_similarity": similarity,
                    "isi_kebijakan": doc_text.strip(),
                })

        if not accepted_chunks:
            return json.dumps(
                {
                    "status": "NO_RELEVANT_DOCUMENT",
                    "message": (
                        "Tidak ditemukan dokumen SOP internal dengan tingkat"
                        f" kemiripan >= {SIMILARITY_THRESHOLD}. Agen WAJIB menolak"
                        " menjawab di luar domain dan dilarang mengarang fakta."
                    ),
                    "contexts": [],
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