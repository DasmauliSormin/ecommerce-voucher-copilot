# E-Commerce Voucher Optimization Copilot (VoucherWise)

Enterprise AI Copilot untuk optimasi kombinasi voucher dan insentif belanja pada platform e-commerce **BelanjaHemat** (10S3001 Kecerdasan Buatan, Kelompok 16 — Institut Teknologi Del).

## Ringkasan Milestone
- **Milestone 1 (Baseline State-Space Search):** Formulasi ruang keadaan (`(index, taken)`), *Uniform Cost Search* (UCS), dan *A\* Search* dengan heuristik admissible serta verifikasi *order-invariance*.
- **Milestone 2 (CSP & Business Constraint Solver):** Pemodelan *Constraint Optimization Problem* (COP) berbasis slot variabel (`X_PLATFORM`, `X_CASHBACK`, `X_ONGKIR`, `X_TOKO[t]`, `X_BAYAR`), batasan *unary* (`U1–U6`), *biner* (`B1–B4`), dan *global* (`G1–G3`), AC-3, MRV, *Forward Checking*, *Branch & Bound*, serta `explain()`.
- **Milestone 3 (Knowledge Base & Vector Semantic Search):** Basis pengetahuan kebijakan promo (`Data/knowledge_base/` + `catalog.csv`), pembersihan teks, *recursive word-aware chunking*, *embedding* Sentence-Transformers, penyimpanan vektor persisten **ChromaDB** (`cosine`), pencarian semantik/BM25/hybrid dengan filter metadata, serta kalibrasi threshold *Out-of-Distribution* (OOD). Detail lengkap tersedia di [`readme_m3.md`](readme_m3.md).

## Struktur Direktori
```text
ecommerce-voucher-copilot/
├── Data/
│   ├── knowledge_base/                  # Korpus kebijakan promo (.md/.txt/.pdf) + catalog.csv
│   └── benchmark/
│       └── queries.json                 # Dataset kueri uji temu balik & OOD
├── src/
│   ├── ecommerce_voucher_copilot/
│   │   └── knowledge_base/
│   │       ├── config.py                # Konfigurasi terpusat (path, model, chunk, threshold)
│   │       ├── loader.py                # Pembaca dokumen (.md/.txt/.pdf) + catalog.csv
│   │       ├── cleaner.py               # Normalisasi unicode, header/footer & nomor halaman PDF, hyphenation
│   │       ├── chunker.py               # Recursive word-aware chunking (heading > paragraf > kalimat > kata)
│   │       ├── embedder.py              # Sentence-Transformers (normalisasi L2, prefix E5, hitung token)
│   │       ├── vector_store.py          # ChromaDB persisten (cosine), metadata lengkap, upsert idempoten
│   │       ├── retriever.py             # Pencarian semantik / BM25 / hybrid + filter & deteksi OOD
│   │       └── benchmark.py             # Metrik evaluasi (Hit@k, Precision@k, Recall@k, MRR, nDCG@5) & kalibrasi threshold OOD
│   ├── ucs_voucher_solver.py            # Milestone 1: Solver baseline UCS & A*
│   ├── draw_graph.py                    # Milestone 1: Visualisasi graf ruang keadaan
│   ├── csp_solver.py                    # Milestone 2: Mesin inferensi CSP/COP
│   ├── run_solver.py                    # Milestone 2: CLI simulasi, uji regresi & performa
│   ├── build_index.py                   # Milestone 3: CLI bangun indeks semua kombinasi model x chunk
│   ├── run_benchmark.py                 # Milestone 3: CLI benchmark & kalibrasi threshold
│   └── search_kb.py                     # Milestone 3: CLI pencarian basis pengetahuan
├── tests/                               # Unit test otomatis (pytest)
├── reports/                             # Hasil benchmark (*.csv, *.png, thresholds.json, best_config.json)
├── graph_ucs_voucher.png                # Visualisasi graf ruang keadaan Milestone 1
├── .gitignore
├── .python-version
├── LICENSE
├── README.md
├── readme_m3.md                         # Dokumentasi teknis rinci Milestone 3
├── pyproject.toml
└── uv.lock

uv sync
uv run python src/ucs_voucher_solver.py
uv run python src/draw_graph.py
uv run python src/run_solver.py
uv run python src/build_index.py
uv run python src/run_benchmark.py
uv run python src/search_kb.py "kenapa voucher ongkir tidak bisa dipakai bersama diskon toko?"
uv run pytest -q
uv run ruff format src tests