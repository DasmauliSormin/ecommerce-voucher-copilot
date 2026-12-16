# VoucherWise — Enterprise AI Copilot Optimasi Voucher (BelanjaHemat)

Proyek mata kuliah 10S3001 Kecerdasan Buatan (+P), Institut Teknologi Del, Kelompok 16.
VoucherWise adalah asisten AI untuk platform e-commerce **BelanjaHemat** yang menyarankan kombinasi voucher
terbaik bagi pembeli, menjelaskan alasannya, dan mengutip kebijakan (SOP) yang menjadi dasarnya.

## Fitur utama
- **Agen ReAct** (Thought → Action → Observation) berbasis Gemini (`gemini-3.5-flash-lite`).
- **Alat MCP** (FastMCP, stdio): `search_sop_knowledge_base`, `cek_katalog_voucher`,
  `optimasi_kombinasi_voucher`, `validasi_manual_voucher`.
- **RAG**: ChromaDB + Sentence-Transformers (`paraphrase-multilingual-MiniLM-L12-v2`), pencarian hibrida
  (dense cosine + BM25, digabung dengan RRF), tiga tingkat keyakinan, dan penolakan pertanyaan di luar topik.
- **Solver CSP**: pencarian backtracking dengan syarat minimum belanja, aturan saling eksklusif,
  filter metode pembayaran, dan plafon subsidi platform Rp100.000 (SOP_08).
- **Jawaban tergrounding**: sitasi `[nama_dokumen | bagian]` diverifikasi terhadap hasil retrieval.
- **Dashboard Gradio** dengan jawaban streaming, jejak penalaran ReAct, panel sumber, status MCP, dan sesi multi-giliran.

## Prasyarat
- Python 3.11 atau lebih baru
- [uv](https://docs.astral.sh/uv/) (pengelola paket)
- Kunci API Gemini dari https://aistudio.google.com/apikey

## Instalasi
```powershell
git clone https://github.com/DasmauliSormin/ecommerce-voucher-copilot.git
cd ecommerce-voucher-copilot
uv sync
```

## Menyiapkan kunci API
1. Salin `.env.example` menjadi `.env`:
   ```powershell
   Copy-Item .env.example .env
   ```
2. Buka `.env` dan isi `GEMINI_API_KEY=` dengan kunci milikmu sendiri.

> **Jangan pernah** meng-commit berkas `.env` atau membagikan kunci API. Berkas `.env` sudah diabaikan oleh `.gitignore`.

## Membangun indeks pengetahuan (sekali saja)
Folder `chroma_db/` tidak ikut disimpan di GitHub, jadi indeks dibuat dari SOP di `Data/knowledge_base/`:
```powershell
uv run python src/build_index.py
```
Proses pertama dapat memakan waktu karena model embedding diunduh.

## Menjalankan aplikasi
```powershell
uv run python app.py
```
Buka alamat yang tampil di terminal (biasanya http://127.0.0.1:7860).

## Menjalankan tes
```powershell
uv run pytest
```
Catatan: di Windows, tes yang membuka server MCP lewat subprocess dapat gagal dengan
`PermissionError [WinError 5]` bila dijalankan setelah tes ChromaDB dalam satu proses. `tests/conftest.py`
menjalankannya lebih dulu sebagai penanganan; penyebab akarnya belum diketahui.

## Menjalankan skenario evaluasi (S1–S10)
```powershell
uv run python src/run_scenarios.py          # semua skenario
uv run python src/run_scenarios.py S1 S9    # sebagian
```
Hasil disimpan di `reports/scenario_results.jsonl`. Layanan Gemini gratis memiliki batas kuota
(15 permintaan per menit, 500 per hari untuk model yang dipakai), sehingga skenario diberi jeda antarpertanyaan.

## Struktur proyek
```text
app.py                       # Dashboard Gradio (Milestone 5)
src/
  agent_core.py              # Instruksi sistem dan loop ReAct
  agent_session.py           # Sesi multi-giliran, streaming, penanganan galat
  citations.py               # Validasi sitasi
  csp_solver.py              # Solver kombinasi voucher
  mcp_server.py              # Server MCP (alat agen)
  rag_tool.py                # Alat pencarian SOP
  hybrid.py                  # Pencarian hibrida dense + BM25 (RRF)
  build_index.py             # Pembangun indeks ChromaDB
  run_scenarios.py           # Skenario uji end-to-end
  eval_retrieval.py          # Evaluasi retrieval
  ecommerce_voucher_copilot/knowledge_base/   # Loader, chunker, embedder, vector store, retriever
Data/
  knowledge_base/            # SOP kebijakan promo
  vouchers_real.json         # Katalog voucher
  queries.json, queries_heldout.json          # Kueri uji retrieval
tests/                       # Tes pytest
reports/                     # Hasil evaluasi dan skenario
docs/RENCANA_M5.md           # Rencana dan skrip demo Milestone 5
```

## Batasan yang diketahui
- Kuota dan latensi layanan Gemini gratis dapat berubah-ubah (kadang lonjakan puluhan detik).
- Jawaban model dapat bervariasi antarproses; contohnya batas jarak 500 km pada SOP_02 tidak selalu disebut.
- Set evaluasi retrieval berukuran kecil dan label kueri disusun semi-manual; angka bersifat indikatif.
- Interpretasi voucher mitra pembayaran (GOPAY_CASHBACK_15) terhadap batas "1 cashback platform" adalah
  asumsi tim, bukan bunyi SOP.

## Anggota kelompok
| Nama | NIM |
|---|---|
| Silvia Eklesiana Sitorus | 12S24004 |
| Dasmauli Sormin | 12S24007 |
| Ingrate Joy Sihombing | 12S24022 |

Dosen pengampu: Samuel Indra Gunawan Situmeang.
