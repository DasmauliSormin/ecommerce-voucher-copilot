# Rencana Milestone 5 – Kelompok 16 (VoucherWise)

Modul: *Purwarupa Antarmuka Web Interaktif Berbasis Gradio & Integrasi Sistem* (bobot 6,0% proyek).
Serahan: `app.py` (jalan dengan `python app.py`), laporan `Grup16-Tugas05.pdf`, tautan GitHub, **video demo ≤ 3 menit** (Google Drive / YouTube unlisted).

## 1. Pemetaan rubrik → bukti yang harus ada

| Rubrik (bobot) | Skor 100 menuntut | Yang sudah ada di paket ini | Yang masih harus dikerjakan tim |
|---|---|---|---|
| Desain Interaksi Human-AI & UX (30%) | Elegan, responsif, intuitif, *human-agency* | Tata letak 2 kolom, contoh pertanyaan, tombol **Hentikan** dan **Percakapan baru**, catatan "keputusan akhir pada Anda" | Uji di layar laptop & HP, perbaiki teks/label, tangkapan layar untuk laporan |
| Kelengkapan Fitur Cerdas & Transparansi (40%) | Chat, **streaming**, sitasi interaktif, accordion thought trace, status alat MCP, multi-turn | Semuanya ada di `app.py` + `src/agent_session.py` (diuji dengan Gemini palsu + server MCP asli) | **Uji dengan Gemini asli**, pastikan sitasi benar (lihat §2), isi Tabel uji |
| Stabilitas Integrasi Ujung-ke-Ujung (30%) | Tanpa lag, tanpa *unhandled exception* | Sesi MCP dipakai ulang + sambung ulang otomatis, batas waktu alat, retry Gemini, pemblokir panggilan identik, semua galat jadi pesan ramah + `reports/app_errors.log` | Uji beban kecil (10–20 pertanyaan beruntun), input aneh (kosong, sangat panjang, emoji), putus koneksi |

## 2. Masalah dari Milestone 4 yang HARUS selesai dulu (blocker)

1. **Sitasi bernama file fiktif.** Indeks ChromaDB masih rusak (`doc_id` = `DOC_UNKNOWN`, hanya 3 dari 40 chunk tersimpan). Akibatnya `_resolve_source_label()` jatuh ke nama tetap `SOP_Kebijakan_Voucher_BelanjaHemat.txt`, file yang **tidak ada** di korpus. Itu yang muncul di `reports/milestone4_transcripts.json`. Panel sumber M5 akan menampilkan ini dengan jelas, jadi wajib diperbaiki. Perbaikan ada di `perbaikan_blocker_M4.patch`. Setelah itu jalankan `uv run python src/build_index.py` dan pastikan jumlah chunk di DB = 40.
2. **Hasil M3 dan M4 harus dihitung ulang** setelah indeks diperbaiki (`run_benchmark.py`, lalu skenario agen). Jangan memakai angka lama.
3. **Ambang RAG tidak konsisten:** laporan M4 menulis 0,40, kode memakai 0,35; deteksi di luar domain sebagian memakai daftar kata tetap (`rendang`, `saham`, …) yang hanya cocok untuk contoh uji. Tetapkan ambang dari benchmark ≥ 40 kueri, bukan dari 5 kueri.
4. **Solver:** `csp_solver.py` hanya backtracking sederhana, sedangkan laporan M2 menyebut AC-3/MRV/FC/B&B. Dua voucher cashback juga terpilih bersamaan (data `mutually_exclusive_with` kosong). Putuskan: implementasikan, atau revisi klaim laporan.
5. Sisa kebersihan repo: hapus `reports/audit_lengkap.txt` (salinan kode), pastikan riwayat Git tidak memuat API key (`git log -p -S "AIza"`), dan **rotate** kunci yang pernah terekspos.

## 3. Pembagian kerja usulan (3 orang, commit bergantian)

| Orang | Tanggung jawab M5 | Berkas utama |
|---|---|---|
| **Dasmauli** (pemilik repo) | Pasang & uji `app.py`, poles UI/UX, merge PR, tag `v0.5-milestone5`, README | `app.py`, `README.md` |
| **Silvia** | Perbaikan indeks (blocker 1–3), benchmark ≥ 40 kueri, panel sumber/sitasi | `vector_store.py`, `rag_tool.py`, `Data/queries.json` |
| **Ingrate** | Stabilitas & pengujian: uji Gemini asli, skenario S1–S6, log, tes otomatis, video demo | `agent_session.py`, `tests/`, `reports/` |

Keputusan solver (blocker 4) dibahas bertiga. Pembagian ini boleh diubah; yang penting setiap orang punya commit nyata (Tabel Kontribusi di laporan).

## 4. Aturan commit bergantian

- Dasmauli menambahkan dua anggota lain sebagai *collaborator* (Settings → Collaborators), atau gunakan fork + Pull Request.
- Satu cabang per tugas: `feat/m5-ui`, `fix/index-doc-id`, `test/m5-stability`. Jangan commit langsung ke `main`.
- Sebelum mulai dan sebelum push: `git pull --rebase origin main`.
- Setiap orang memakai akun sendiri: `git config user.name "..."` dan `git config user.email "..."` (email yang sama dengan akun GitHub-nya) agar commit tercatat atas namanya.
- Pesan commit jelas, awali dengan jenis: `fix: isi doc_id dari nama file saat indexing`, `feat: panel sumber rujukan`, `test: uji sambung ulang MCP`, `docs: petunjuk menjalankan app.py`.
- Commit kecil dan sering. Jangan pernah commit `.env`; yang boleh hanya `.env.example`.
- Urutan merge: (1) `fix/index-doc-id` → (2) `feat/m5-ui` → (3) `test/m5-stability`.

## 5. Uji wajib sebelum demo

1. `uv sync` lalu `uv run python src/build_index.py` (jumlah chunk = 40).
2. `uv run pytest -q` dan `uv run ruff check src tests`.
3. `uv run python app.py`, uji 6 skenario: (a) pertanyaan SOP murni, (b) optimasi voucher, (c) gabungan SOP + solver, (d) pertanyaan lanjutan multi-turn ("bagaimana kalau Rp250.000?"), (e) subtotal negatif (koreksi diri), (f) di luar domain (harus menolak).
4. Cek tiap jawaban: sitasi pada jawaban = ✓ di panel sumber, tidak ada nama dokumen yang tidak ada di `Data/knowledge_base/`.
5. Uji gagal dengan sengaja: kunci API salah, matikan internet, pertanyaan kosong. UI harus tetap hidup dan menampilkan pesan ramah.
6. Siapkan cadangan: kunci API aktif, kuota cukup, model bekerja. Jalankan sekali penuh sebelum merekam.

## 6. Skrip video demo (≤ 3 menit)

| Waktu | Isi |
|---|---|
| 0:00–0:20 | Masalah bisnis dan peluncuran `python app.py` |
| 0:20–1:10 | Skenario gabungan: keranjang Rp400.000 + GOPAY; tunjukkan streaming, accordion jejak penalaran, status alat MCP, panel sumber dengan sitasi ✓ |
| 1:10–1:45 | Pertanyaan lanjutan multi-turn tanpa mengulang konteks |
| 1:45–2:15 | Subtotal negatif → galat → koreksi diri |
| 2:15–2:40 | Pertanyaan di luar domain → penolakan aman |
| 2:40–3:00 | Ringkasan arsitektur dan tautan repo |

## 7. Kerangka laporan `Grup16-Tugas05.pdf` (disusun setelah fitur berjalan)

Bab Milestone 5: tujuan dan keterhubungan M1–M4 → desain antarmuka dan alur interaksi (tangkapan layar) → fitur transparansi (streaming, accordion, sitasi, status MCP, multi-turn) → pengujian ujung-ke-ujung (tabel skenario, latensi dari `reports/app_logs.jsonl`, penanganan galat) → pemetaan rubrik → tautan video dan repositori. Semua angka berasal dari log nyata; hal yang belum diuji ditulis apa adanya.
