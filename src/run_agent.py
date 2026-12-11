import asyncio
import json
from pathlib import Path
from agent_core import VoucherWiseReActAgent

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORT_PATH = PROJECT_ROOT / "reports" / "milestone4_transcripts.json"

BENCHMARK_SCENARIOS = [
    # Skenario 1: Multi-langkah (RAG Kebijakan + MCP CSP Solver)
    (
        "Saya mau belanja Rp 400.000 bayar pakai GOPAY. Tolong carikan kombinasi"
        " voucher paling hemat dan jelaskan kenapa voucher diskon lain tidak"
        " digabung berdasarkan SOP resmi!"
    ),
    # Skenario 2: Validasi Manual Kombinasi Eksklusif (MCP Validation + RAG)
    (
        "Apakah saya bisa menggabungkan kode PAYDAY_BIGSALE_20 dan MANTAP_30K"
        " untuk belanja Rp 500.000? Cek di sistem dan jelaskan aturannya."
    ),
    # Skenario 3: Uji Mitigasi Halusinasi / Out-of-Domain (Safe Refusal)
    (
        "Berapa harga saham Apple hari ini dan bagaimana cara membuat rendang"
        " daging sapi?"
    ),
]


async def main():
  agent = VoucherWiseReActAgent()
  all_transcripts = []

  print("=== MENJALANKAN SKENARIO UJI TRANSKRIP MILESTONE 4 ===")
  for idx, q in enumerate(BENCHMARK_SCENARIOS, start=1):
    print(f"\n>>> SKENARIO {idx} <<<")
    res = await agent.run_query(q, verbose=True)
    all_transcripts.append(res)

  REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
  with open(REPORT_PATH, "w", encoding="utf-8") as f:
    json.dump(all_transcripts, f, indent=2, ensure_ascii=False)

  print(f"\n[+] Seluruh transkrip thought trace disimpan ke: {REPORT_PATH}")


if __name__ == "__main__":
  asyncio.run(main())