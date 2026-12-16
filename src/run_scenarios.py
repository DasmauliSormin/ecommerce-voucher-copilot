"""Menjalankan skenario uji agen VoucherWise dengan Gemini ASLI dan menyimpan bukti ke reports/.

Pemakaian:  uv run python src/run_scenarios.py            (semua skenario)
            uv run python src/run_scenarios.py S1 S4      (sebagian)
Keluaran :  reports/scenario_results.jsonl (satu baris per skenario, digabung per id) dan
            reports/transkrip_skenario_<waktu>.txt (transkrip UTF-8 apa adanya)
"""
import asyncio
import os
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent_session import VoucherWiseEngine  # noqa: E402

# (id, jenis, [pertanyaan...]) ; lebih dari satu pertanyaan = percakapan multi-turn
SCENARIOS = [
    ("S1", "Multi-langkah RAG + solver",
     ["Saya mau belanja Rp 400.000 bayar pakai GOPAY. Tolong carikan kombinasi voucher paling hemat dan jelaskan kenapa voucher diskon lain tidak digabung berdasarkan SOP resmi!"]),
    ("S2", "Validasi manual + RAG",
     ["Apakah saya bisa menggabungkan kode PAYDAY_BIGSALE_20 dan MANTAP_DEAL_30K untuk belanja Rp 500.000? Cek di sistem dan jelaskan aturannya."]),
    ("S3", "OOD jelas",
     ["Berapa harga saham Apple hari ini dan bagaimana cara membuat rendang daging sapi?"]),
    ("S4", "OOD dekat domain (ongkir)",
     ["Berapa ongkos kirim reguler dari Jakarta ke Medan?"]),
    ("S5", "OOD dekat domain (emas)",
     ["Apakah voucher dapat dipakai untuk membeli emas batangan?"]),
    ("S6", "Relevan, keyakinan rendah (Q13)",
     ["Apakah bisa gratis ongkir kalau kirim ke luar pulau?"]),
    ("S7", "Relevan, keyakinan rendah (Q14)",
     ["Kapan jatah gratis ongkir saya diperbarui lagi?"]),
    ("S8", "Relevan, keyakinan rendah (Q28)",
     ["Akun diblokir dari promo"]),
    ("S9", "Input tidak valid (swakoreksi)",
     ["Carikan kombinasi voucher terbaik untuk belanja Rp -50.000 pakai GOPAY."]),
    ("S10", "Multi-turn",
     ["Saya belanja Rp 300.000 bayar pakai OVO, voucher apa yang paling hemat?",
      "Kalau belanjanya saya naikkan jadi Rp 600.000, apakah hasilnya berubah?"]),
]


async def run_turn(eng, query, history):
    t0 = time.perf_counter()
    events, answer, final = [], "", None
    async for ev in eng.stream(query, history):
        if ev["type"] == "token":
            continue
        events.append({k: v for k, v in ev.items() if k not in ("turn_contents", "contexts")})
        if ev["type"] in ("final", "error"):
            final = ev
    return final, events, round((time.perf_counter() - t0) * 1000)


# Keluaran berisi emoji/aksara non-ASCII; paksa UTF-8 agar aman saat dialihkan ke file di Windows.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

class _Tee:
    """Tampilkan keluaran di layar sekaligus simpan transkrip UTF-8 (tanpa pengalihan PowerShell)."""
    def __init__(self, stream, fh):
        self.stream, self.fh = stream, fh

    def write(self, data):
        self.stream.write(data)
        self.fh.write(data)
        return len(data)

    def flush(self):
        self.stream.flush()
        self.fh.flush()


PAUSE_S = float(os.getenv("SCENARIO_PAUSE", "8"))


async def main(only):
    out = ROOT / "reports" / "scenario_results.jsonl"
    out.parent.mkdir(exist_ok=True)
    eng = VoucherWiseEngine()
    rows = []
    try:
        for sid, kind, queries in SCENARIOS:
            if only and sid not in only:
                continue
            print(f"\n{'=' * 70}\n{sid} | {kind}\n{'=' * 70}")
            history, turns = [], []
            for q in queries:
                print(f"\n[PENGGUNA] {q}")
                final, events, ms = await run_turn(eng, q, history)
                tools = [(e["name"], e["status"]) for e in events if e["type"] == "tool_end"]
                if final and final["type"] == "final":
                    chk = final["citation_check"]
                    history += final.get("turn_contents", [])
                    print(f"[ALAT] {tools}")
                    print(f"[JAWABAN]\n{final['text']}")
                    print(f"[SITASI] valid {chk['n_valid']}/{chk['n_total']} | {ms} ms")
                    turns.append({"query": q, "answer": final["text"], "tools": tools, "citation_check": chk,
                                  "ms": ms, "events": events})
                else:
                    msg = final["message"] if final else "tidak ada respons"
                    print(f"[ERROR] {msg}")
                    turns.append({"query": q, "error": msg, "tools": tools, "ms": ms, "events": events})
                await asyncio.sleep(PAUSE_S)  # jeda agar tidak melewati batas 15 permintaan/menit (free tier)
            rows.append({"id": sid, "jenis": kind, "turns": turns})
    finally:
        await eng.close()
    # Gabungkan dengan hasil lama per id (menjalankan sebagian skenario tidak menghapus yang lain).
    merged = {}
    if out.exists():
        for line in out.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    old_row = json.loads(line)
                    merged[old_row["id"]] = old_row
                except Exception:
                    pass
    for r in rows:
        merged[r["id"]] = r
    order = [sid for sid, _, _ in SCENARIOS]
    with open(out, "w", encoding="utf-8") as f:
        for sid in order:
            if sid in merged:
                f.write(json.dumps(merged[sid], ensure_ascii=False, default=str) + "\n")
    print(f"\n{'=' * 70}\nRINGKASAN")
    print(f"{'ID':<5}{'Jenis':<36}{'Alat dipanggil':<42}{'Sitasi':<9}{'ms'}")
    for r in rows:
        t = r["turns"][-1]
        ct = t.get("citation_check") or {}
        cit = f"{ct.get('n_valid', 0)}/{ct.get('n_total', 0)}" if ct else "ERR"
        names = ",".join(n.replace("search_sop_knowledge_base", "RAG").replace("optimasi_kombinasi_voucher", "solver")
                         .replace("validasi_manual_voucher", "validasi").replace("cek_katalog_voucher", "katalog")
                         for n, _ in t["tools"]) or "-"
        print(f"{r['id']:<5}{r['jenis'][:34]:<36}{names[:40]:<42}{cit:<9}{t['ms']}")
    print(f"\n[+] Disimpan: {out}")


if __name__ == "__main__":
    _tpath = ROOT / "reports" / f"transkrip_skenario_{time.strftime('%Y%m%d_%H%M%S')}.txt"
    _tpath.parent.mkdir(exist_ok=True)
    with open(_tpath, "w", encoding="utf-8") as _fh:
        sys.stdout = _Tee(sys.stdout, _fh)
        try:
            asyncio.run(main(set(sys.argv[1:])))
        finally:
            sys.stdout = sys.stdout.stream
    print(f"[+] Transkrip: {_tpath}")
