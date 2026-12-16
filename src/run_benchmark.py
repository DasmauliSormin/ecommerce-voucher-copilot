import json
import os
import sys

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.dirname(CURRENT_DIR)
KB_DIR = os.path.join(CURRENT_DIR, "ecommerce_voucher_copilot", "knowledge_base")

for p in [CURRENT_DIR, KB_DIR, PROJECT_ROOT]:
  if p not in sys.path:
    sys.path.insert(0, p)

try:
  from retriever import retrieve_context
except ImportError:
  try:
    from ecommerce_voucher_copilot.knowledge_base.retriever import (
        retrieve_context,
    )
  except ImportError:
    from src.ecommerce_voucher_copilot.knowledge_base.retriever import (
        retrieve_context,
    )

try:
  from ecommerce_voucher_copilot.knowledge_base import config as _cfg
except ImportError:
  import config as _cfg
THRESHOLD = getattr(_cfg, "SIMILARITY_THRESHOLD", 0.55)


def _extract_source(res: dict | None) -> str:
  if not res:
    return ""
  meta = res.get("metadata") or {}
  for key in (
      "filename",
      "file_sumber",
      "source_file",
      "source",
      "judul",
      "doc_id",
  ):
    val = meta.get(key)
    if val is not None and str(val).strip() != "":
      return str(val).strip()
  if res.get("id"):
    return str(res["id"]).strip()
  return ""


def _is_relevant(doc_name: str, expected_source: str) -> bool:
  if not expected_source or expected_source.strip().upper() == "NONE":
    return False
  exp = expected_source.strip().lower()
  got = (doc_name or "").strip().lower()
  if not got or got == "doc_unknown":
    return False
  exp_stem = os.path.splitext(exp)[0]
  return got == exp or exp in got or got in exp or exp_stem in got


def _mean(vals: list[float]) -> float:
  return sum(vals) / len(vals) if vals else 0.0


def _save_sweep_plot(sweep_rows: list[dict], out_path: str) -> bool:
  try:
    import matplotlib.pyplot as plt
  except Exception:
    return False

  xs = [r["threshold"] for r in sweep_rows]
  pos_rates = [r["relevant_accepted_rate"] * 100.0 for r in sweep_rows]
  ood_rej_rates = [r["ood_rejection_rate"] * 100.0 for r in sweep_rows]

  plt.figure(figsize=(7.5, 4.2))
  plt.plot(xs, pos_rates, marker="o", label="Penerimaan Kueri Relevan (%)")
  plt.plot(xs, ood_rej_rates, marker="s", label="Penolakan Kueri OOD (%)")
  plt.axvline(
      THRESHOLD,
      color="red",
      linestyle="--",
      label=f"Threshold Terpilih ({THRESHOLD:.2f})",
  )
  plt.title("Pengaruh Threshold Cosine Similarity (0,20-0,60)")
  plt.xlabel("Threshold Cosine Similarity")
  plt.ylabel("Persentase (%)")
  plt.ylim(-5, 105)
  plt.grid(True, linestyle=":", alpha=0.6)
  plt.legend()
  plt.tight_layout()
  plt.savefig(out_path, dpi=180)
  plt.close()
  return True


def run_benchmark():
  queries_path = os.path.join(PROJECT_ROOT, "Data", "queries.json")
  report_dir = os.path.join(PROJECT_ROOT, "reports")
  os.makedirs(report_dir, exist_ok=True)

  if not os.path.exists(queries_path):
    print(f"[!] File queries.json tidak ditemukan di: {queries_path}")
    return

  with open(queries_path, "r", encoding="utf-8") as f:
    queries = json.load(f)

  results_summary = []
  per_query_details = []

  print("=" * 75)
  print("   BENCHMARK EVALUATOR (GRUP 16 - RETRIEVAL ACCURACY & OOD REJECTION)")
  print("=" * 75)

  for item in queries:
    qid = item["id"]
    qtype = item["type"]
    qtext = item["query"]
    expected = item.get("expected_source", "")

    retrieved = retrieve_context(qtext, top_k=5) or []
    top_res = retrieved[0] if retrieved else None

    sim_score = float(top_res.get("cosine_similarity", 0.0)) if top_res else 0.0
    accepted = sim_score >= THRESHOLD
    matched_source = _extract_source(top_res) or "DOC_UNKNOWN"

    is_ood = "OOD" in qtype.upper()
    if is_ood:
      status = "PASSED" if not accepted else "FAILED"
    else:
      status = "PASSED" if accepted else "FAILED"

    ranked_docs = [_extract_source(r) or "DOC_UNKNOWN" for r in retrieved]
    rel_flags = [_is_relevant(d, expected) for d in ranked_docs]

    first_rank = next((idx + 1 for idx, flag in enumerate(rel_flags) if flag), None)
    hit_at_1 = 1.0 if any(rel_flags[:1]) else 0.0
    hit_at_3 = 1.0 if any(rel_flags[:3]) else 0.0
    precision_at_3 = sum(rel_flags[:3]) / 3.0
    recall_at_5 = (1.0 if any(rel_flags[:5]) else 0.0) if not is_ood else 0.0
    mrr = (1.0 / first_rank) if first_rank else 0.0

    print(
        f"[{qid}] Tipe: {qtype:15s} | Sim: {sim_score:.4f} | Top-1:"
        f" {matched_source} | Status: {status}"
    )

    results_summary.append({
        "id": qid,
        "type": qtype,
        "query": qtext,
        "similarity_score": sim_score,
        "is_accepted": accepted,
        "status": status,
        "matched_source": matched_source,
    })

    per_query_details.append({
        "id": qid,
        "type": qtype,
        "expected_source": expected,
        "top_1": matched_source,
        "top_5": ranked_docs[:5],
        "similarity_score": sim_score,
        "accepted_at_threshold": accepted,
        "status": status,
        "hit_at_1": hit_at_1,
        "hit_at_3": hit_at_3,
        "precision_at_3": precision_at_3,
        "recall_at_5": recall_at_5,
        "mrr": mrr,
    })

  category_groups = {
      "Literal": [d for d in per_query_details if d["type"].upper() == "LITERAL"],
      "Sinonim/parafrase": [
          d
          for d in per_query_details
          if "SINONIM" in d["type"].upper() or "PARAFRASE" in d["type"].upper()
      ],
      "Ambigu": [d for d in per_query_details if "AMBIGU" in d["type"].upper()],
      "Out-of-domain": [
          d for d in per_query_details if "OOD" in d["type"].upper()
      ],
  }

  table_17_rows = []
  for cat_name, items in category_groups.items():
    if cat_name == "Out-of-domain":
      rejected_count = sum(1 for d in items if not d["accepted_at_threshold"])
      rej_rate = (rejected_count / len(items)) if items else 0.0
      table_17_rows.append({
          "kategori": cat_name,
          "n_queries": len(items),
          "hit_at_1": None,
          "hit_at_3": None,
          "precision_at_3": None,
          "recall_at_5": None,
          "mrr": None,
          "tingkat_penolakan": rej_rate,
      })
    else:
      table_17_rows.append({
          "kategori": cat_name,
          "n_queries": len(items),
          "hit_at_1": _mean([d["hit_at_1"] for d in items]),
          "hit_at_3": _mean([d["hit_at_3"] for d in items]),
          "precision_at_3": _mean([d["precision_at_3"] for d in items]),
          "recall_at_5": _mean([d["recall_at_5"] for d in items]),
          "mrr": _mean([d["mrr"] for d in items]),
          "tingkat_penolakan": None,
      })

  relevant_items = [
      d for d in per_query_details if "OOD" not in d["type"].upper()
  ]
  ood_items = [d for d in per_query_details if "OOD" in d["type"].upper()]

  sweep_rows = []
  step = 0.20
  while step <= 0.600001:
    th = round(step, 2)
    rel_acc = (
        sum(1 for d in relevant_items if d["similarity_score"] >= th)
        / len(relevant_items)
        if relevant_items
        else 0.0
    )
    ood_rej = (
        sum(1 for d in ood_items if d["similarity_score"] < th)
        / len(ood_items)
        if ood_items
        else 0.0
    )
    sweep_rows.append({
        "threshold": th,
        "relevant_accepted_rate": rel_acc,
        "ood_rejection_rate": ood_rej,
    })
    step += 0.05

  plot_path = os.path.join(report_dir, "threshold_sweep.png")
  plot_saved = _save_sweep_plot(sweep_rows, plot_path)

  output_file = os.path.join(report_dir, "benchmark_results.json")
  with open(output_file, "w", encoding="utf-8") as f:
    json.dump(results_summary, f, indent=2, ensure_ascii=False)

  metrics_file = os.path.join(report_dir, "benchmark_metrics.json")
  with open(metrics_file, "w", encoding="utf-8") as f:
    json.dump(
        {
            "threshold": THRESHOLD,
            "per_query": per_query_details,
            "table_17": table_17_rows,
            "sweep_0_20_0_60": sweep_rows,
            "plot_saved": plot_path if plot_saved else None,
        },
        f,
        indent=2,
        ensure_ascii=False,
    )

  print("-" * 75)
  print("RINGKASAN TABEL 17:")
  for r in table_17_rows:
    print(r)
  print("-" * 75)
  print(f"[+] Laporan utama: {output_file}")
  print(f"[+] Ringkasan metrik & sweep: {metrics_file}")
  if plot_saved:
    print(f"[+] Grafik sweep tersimpan di: {plot_path}")
  else:
    print(
        "[!] matplotlib tidak terpasang; grafik tidak dibuat (data sweep tetap"
        " ada di JSON)."
    )


if __name__ == "__main__":
  run_benchmark()