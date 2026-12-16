"""Bandingkan model embedding x ukuran chunk pada 40 kueri (tanpa aturan kata kunci).

Jalankan dari akar proyek:
    uv run python src/compare_models.py
    uv run python src/compare_models.py --models minilm pml12      # pilih model tertentu
Catatan: model baru diunduh dari internet saat pertama kali dipakai (ratusan MB).
Koleksi percobaan bernama cmp_<model>_<ukuran> dan tidak mengganggu koleksi 'vouchers'.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "src" / "ecommerce_voucher_copilot" / "knowledge_base"))

from eval_retrieval import evaluate, sweep_thresholds  # noqa: E402
from ecommerce_voucher_copilot.knowledge_base import config  # noqa: E402
from ecommerce_voucher_copilot.knowledge_base.config import ModelSpec  # noqa: E402
from ecommerce_voucher_copilot.knowledge_base.embedder import (  # noqa: E402
    HashingEmbedder,
    SentenceTransformerEmbedder,
)
from ecommerce_voucher_copilot.knowledge_base.loader import load_corpus  # noqa: E402
from ecommerce_voucher_copilot.knowledge_base.vector_store import get_client, get_collection, index_corpus  # noqa: E402

SPECS = {
    "minilm": ModelSpec("minilm", "sentence-transformers/all-MiniLM-L6-v2", 384),
    "pml12": ModelSpec("pml12", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2", 384),
    "e5s": ModelSpec("e5s", "intfloat/multilingual-e5-small", 384, "passage: ", "query: "),
}
CHUNK_SIZES = [(200, 20), (80, 10), (50, 8)]  # (kata per chunk, overlap)


def make_embedder(key):
    if key == "hashing":
        return HashingEmbedder()
    return SentenceTransformerEmbedder(SPECS[key])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["minilm", "pml12", "e5s"])
    ap.add_argument("--queries", default=str(ROOT / "Data" / "queries.json"))
    ap.add_argument("--chroma-dir", default=str(config.CHROMA_DIR))
    ap.add_argument("--out", default=str(ROOT / "reports" / "compare_models.json"))
    args = ap.parse_args()

    queries = json.load(open(args.queries, encoding="utf-8"))
    docs = load_corpus(str(ROOT / "Data" / "knowledge_base"))
    client = get_client(args.chroma_dir)
    results = []
    for key in args.models:
        try:
            emb = make_embedder(key)
        except Exception as exc:
            print(f"[!] Model {key} dilewati: {exc}")
            continue
        for size, overlap in CHUNK_SIZES:
            name = f"cmp_{key}_{size}"
            try:
                client.delete_collection(name)
            except Exception:
                pass
            col = get_collection(client, name)
            rep = index_corpus(docs, emb, size=size, overlap=overlap, collection=col)
            rows = evaluate(emb, col, queries)
            rel = [r for r in rows if r["group"] != "OOD"]
            ood = [r for r in rows if r["group"] == "OOD"]
            sweep = sweep_thresholds(rows)
            best = max(sweep, key=lambda s: (s["seimbang"], -abs(s["threshold"] - 0.5)))
            results.append({
                "model": key, "chunk_kata": size, "n_chunk": rep.n_chunks, "terpotong": rep.n_truncated,
                "hit1": sum(r["hit1"] for r in rel) / len(rel), "hit3": sum(r["hit3"] for r in rel) / len(rel),
                "mrr": sum(r["mrr"] for r in rel) / len(rel),
                "sim_relevan_median": sorted(r["top1_sim"] for r in rel)[len(rel) // 2],
                "sim_ood_maks": max(r["top1_sim"] for r in ood),
                "ambang_terbaik": best["threshold"], "akurasi_seimbang": best["seimbang"],
                "relevan_diterima": best["relevan_diterima"], "ood_ditolak": best["ood_ditolak"],
            })
            r = results[-1]
            print(f"[{key:6s} chunk={size:3d}] chunk={r['n_chunk']:3d} terpotong={r['terpotong']:3d} "
                  f"Hit@1={r['hit1']:.2f} MRR={r['mrr']:.2f} ambang={r['ambang_terbaik']:.2f} seimbang={r['akurasi_seimbang']*100:.1f}%")

    print("\n" + "=" * 100)
    print(f"{'Model':8s}{'Chunk':>6s}{'#Chunk':>8s}{'Terpotong':>10s}{'Hit@1':>8s}{'Hit@3':>8s}{'MRR':>7s}"
          f"{'OOD maks':>10s}{'Ambang':>8s}{'Rel.diterima':>14s}{'OOD ditolak':>13s}")
    for r in sorted(results, key=lambda x: (-x["mrr"], -x["akurasi_seimbang"])):
        print(f"{r['model']:8s}{r['chunk_kata']:6d}{r['n_chunk']:8d}{r['terpotong']:10d}{r['hit1']:8.2f}{r['hit3']:8.2f}{r['mrr']:7.2f}"
              f"{r['sim_ood_maks']:10.4f}{r['ambang_terbaik']:8.2f}{r['relevan_diterima']*100:13.1f}%{r['ood_ditolak']*100:12.1f}%")
    print("(urut dari MRR tertinggi; 'Terpotong' = jumlah chunk yang melebihi batas token model)")
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    json.dump(results, open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"[+] Disimpan: {args.out}")


if __name__ == "__main__":
    main()
