"""Evaluasi retrieval apa adanya (tanpa aturan kata kunci) + uji ambang threshold.

Jalankan dari akar proyek:
    uv run python src/eval_retrieval.py
Hasil: tabel di terminal dan reports/eval_retrieval.json
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from ecommerce_voucher_copilot.knowledge_base import config  # noqa: E402
from hybrid import BM25Index, rrf_fuse  # noqa: E402
from ecommerce_voucher_copilot.knowledge_base.embedder import HashingEmbedder, get_embedder  # noqa: E402
from ecommerce_voucher_copilot.knowledge_base.vector_store import get_client, get_collection  # noqa: E402

TOP_N = 5


def group_of(qtype: str) -> str:
    t = qtype.upper()
    if "OOD" in t:
        return "OOD"
    return {"LITERAL": "Literal", "SINONIM": "Sinonim", "AMBIGU": "Ambigu"}.get(t, qtype)


def evaluate(emb, col, queries, mode="dense"):
    """Hitung metrik per kueri. mode='dense' (vektor saja) atau 'hybrid' (vektor + BM25, digabung RRF).

    Gerbang penolakan (threshold) SELALU memakai cosine similarity vektor terbaik, apa pun modenya.
    """
    index = None
    if mode == "hybrid":
        data = col.get(include=["documents", "metadatas"])
        index = BM25Index(data["ids"], data["documents"], data["metadatas"])
    rows = []
    for q in queries:
        vec = emb.embed_queries([q["query"]])[0]
        n = col.count() if mode == "hybrid" else min(TOP_N, col.count())
        r = col.query(query_embeddings=[list(map(float, vec))], n_results=n, include=["metadatas", "distances"])
        d_ids, d_meta = r["ids"][0], r["metadatas"][0]
        d_sim = [round(1.0 - d, 4) for d in r["distances"][0]]
        gate_sim = d_sim[0]
        if mode == "hybrid":
            sim_of = dict(zip(d_ids, d_sim))
            meta_of = dict(zip(index.ids, index.metadatas))
            top = rrf_fuse(d_ids, index, q["query"], TOP_N)
            docs = [meta_of[c]["file_sumber"] for c in top]
            sims = [sim_of[c] for c in top]
        else:
            docs = [m["file_sumber"] for m in d_meta[:TOP_N]]
            sims = d_sim[:TOP_N]
        exp = q["expected_source"]
        is_ood = group_of(q["type"]) == "OOD"
        rel = [(d == exp) for d in docs] if not is_ood else [False] * len(docs)
        first = next((i + 1 for i, f in enumerate(rel) if f), None)
        rows.append({
            "id": q["id"], "type": q["type"], "group": group_of(q["type"]), "query": q["query"],
            "expected": exp, "top_docs": docs, "top_sims": sims, "top1_sim": gate_sim,
            "hit1": float(any(rel[:1])), "hit3": float(any(rel[:3])), "p3": sum(rel[:3]) / 3.0,
            "recall5": float(any(rel[:5])), "mrr": (1.0 / first) if first else 0.0,
        })
    return rows


def sweep_thresholds(rows):
    rel_q = [r for r in rows if r["group"] != "OOD"]
    ood = [r for r in rows if r["group"] == "OOD"]
    out, t = [], 0.20
    while t <= 0.801:
        acc = sum(r["top1_sim"] >= t for r in rel_q) / max(1, len(rel_q))
        rej = sum(r["top1_sim"] < t for r in ood) / max(1, len(ood))
        out.append({"threshold": round(t, 2), "relevan_diterima": acc, "ood_ditolak": rej, "seimbang": (acc + rej) / 2})
        t += 0.05
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", default=str(ROOT / "Data" / "queries.json"))
    ap.add_argument("--embedder", default=getattr(config, "DEFAULT_MODEL_KEY", "minilm"))
    ap.add_argument("--chroma-dir", default=str(config.CHROMA_DIR))
    ap.add_argument("--collection", default="vouchers")
    ap.add_argument("--mode", choices=["dense", "hybrid"], default="dense")
    ap.add_argument("--out", default=str(ROOT / "reports" / "eval_retrieval.json"))
    args = ap.parse_args()

    emb = HashingEmbedder() if args.embedder == "hashing" else get_embedder(args.embedder)
    col = get_collection(get_client(args.chroma_dir), args.collection)
    queries = json.load(open(args.queries, encoding="utf-8"))

    rows = evaluate(emb, col, queries, args.mode)

    print("=" * 78)
    print(f"EVALUASI RETRIEVAL  | {len(rows)} kueri | embedder={args.embedder} | mode={args.mode} | tanpa aturan kata kunci")
    print("=" * 78)
    by = defaultdict(list)
    for r in rows:
        by[r["group"]].append(r)
    print(f"{'Kategori':10s} {'n':>3s} {'Hit@1':>6s} {'Hit@3':>6s} {'P@3':>6s} {'R@5':>6s} {'MRR':>6s} {'sim top-1 (min-maks)':>24s}")
    summary = {}
    for g in ("Literal", "Sinonim", "Ambigu"):
        v = by.get(g, [])
        if not v:
            continue
        m = lambda k: sum(x[k] for x in v) / len(v)
        sims = [x["top1_sim"] for x in v]
        summary[g] = {"n": len(v), "hit1": m("hit1"), "hit3": m("hit3"), "p3": m("p3"), "recall5": m("recall5"), "mrr": m("mrr"),
                      "sim_min": min(sims), "sim_max": max(sims)}
        s = summary[g]
        print(f"{g:10s} {s['n']:3d} {s['hit1']:6.2f} {s['hit3']:6.2f} {s['p3']:6.2f} {s['recall5']:6.2f} {s['mrr']:6.2f} {s['sim_min']:12.4f} - {s['sim_max']:.4f}")
    ood = by.get("OOD", [])
    if ood:
        sims = [x["top1_sim"] for x in ood]
        summary["OOD"] = {"n": len(ood), "sim_min": min(sims), "sim_max": max(sims)}
        print(f"{'OOD':10s} {len(ood):3d} {'-':>6s} {'-':>6s} {'-':>6s} {'-':>6s} {'-':>6s} {min(sims):12.4f} - {max(sims):.4f}")

    sweep = sweep_thresholds(rows)
    print("-" * 78)
    print(f"{'Threshold':>9s} {'Relevan diterima':>18s} {'OOD ditolak':>13s} {'Seimbang':>10s}")
    for s in sweep:
        print(f"{s['threshold']:9.2f} {s['relevan_diterima']*100:17.1f}% {s['ood_ditolak']*100:12.1f}% {s['seimbang']*100:9.1f}%")
    best = max(s["seimbang"] for s in sweep)
    cands = [s["threshold"] for s in sweep if abs(s["seimbang"] - best) < 1e-9]
    print("-" * 78)
    print(f"Threshold dengan nilai seimbang tertinggi ({best*100:.1f}%): {cands}")

    floor = getattr(config, "SIMILARITY_FLOOR", 0.40)
    high = getattr(config, "SIMILARITY_THRESHOLD", 0.55)
    print("-" * 78)
    print(f"RINGKASAN 3 TINGKAT (batas bawah {floor:.2f}, keyakinan tinggi >= {high:.2f})")
    print(f"{'Kelompok':10s} {'n':>3s} {'Ditolak':>9s} {'Rendah':>8s} {'Tinggi':>8s}")
    for label, grp in (("Relevan", rel_rows := [r for r in rows if r["group"] != "OOD"]), ("OOD", ood)):
        if not grp:
            continue
        lo = sum(r["top1_sim"] < floor for r in grp)
        mid = sum(floor <= r["top1_sim"] < high for r in grp)
        hi = sum(r["top1_sim"] >= high for r in grp)
        print(f"{label:10s} {len(grp):3d} {lo:9d} {mid:8d} {hi:8d}")
    print("  Ditolak = NO_RELEVANT_DOCUMENT | Rendah = LOW_CONFIDENCE_CONTEXT (agen menilai sendiri) | Tinggi = GROUNDED")

    print("\nKueri yang perlu diperiksa:")
    for r in rows:
        if r["group"] != "OOD" and r["hit1"] == 0:
            print(f"  [{r['id']}] {r['type']:8s} harapan={r['expected']} | top-1={r['top_docs'][0]} ({r['top1_sim']})")
    for r in ood:
        print(f"  [{r['id']}] {r['type']:5s} OOD sim top-1={r['top1_sim']:.4f} -> {r['top_docs'][0]}  | {r['query'][:50]}")

    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    json.dump({"n_queries": len(rows), "summary": summary, "sweep": sweep, "per_query": rows},
              open(args.out, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    print(f"\n[+] Disimpan: {args.out}")


if __name__ == "__main__":
    main()
