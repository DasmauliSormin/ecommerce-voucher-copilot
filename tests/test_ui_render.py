"""Tes fungsi tampilan app.py: format rupiah dan kartu ringkasan solver."""
import os
import sys

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(CURRENT_DIR, "..")
SRC_DIR = os.path.join(ROOT, "src")
for d in (ROOT, SRC_DIR):
    if d not in sys.path:
        sys.path.append(d)

from app import _rp, render_sources, render_summary

HASIL_SOLVER = {
    "status": "success",
    "subtotal_awal_rp": 400000,
    "metode_pembayaran": "GOPAY",
    "voucher_terpilih": [
        {"kode": "PAYDAY_BIGSALE_20", "penghematan_rp": 50000},
        {"kode": "BEBAS_ONGKIR_SUPER", "penghematan_rp": 20000},
    ],
    "voucher_khusus_metode_tidak_diikutkan": [{"kode": "GOPAY_CASHBACK_15", "hanya_untuk_metode": "GOPAY"}],
    "total_penghematan_rp": 100000,
    "nilai_voucher_sebelum_plafon_rp": 105000,
    "plafon_subsidi_g1_rp": 100000,
    "terkena_plafon": True,
    "total_bayar_akhir_rp": 300000,
}


def test_format_rupiah():
    assert _rp(300000) == "Rp300.000"
    assert _rp(0) == "Rp0"
    assert _rp(1234567.0) == "Rp1.234.567"
    assert _rp(None) == "-"


def test_ringkasan_memuat_angka_dari_solver():
    html = render_summary(HASIL_SOLVER)
    assert "Rp400.000" in html and "Rp100.000" in html and "Rp300.000" in html
    assert "PAYDAY_BIGSALE_20" in html and "Rp50.000" in html
    assert "plafon" in html          # catatan plafon subsidi muncul
    assert "GOPAY_CASHBACK_15" in html  # voucher khusus metode dijelaskan


def test_ringkasan_kosong_bila_solver_gagal_atau_tidak_ada():
    assert render_summary(None) == ""
    assert render_summary({"status": "error"}) == ""


def test_sumber_menampilkan_ringkasan_tanpa_dokumen():
    html = render_sources([], None, HASIL_SOLVER)
    assert "Ringkasan hemat" in html
    assert "Belum ada dokumen" not in html


def test_sumber_kosong_tanpa_solver():
    assert "Belum ada dokumen" in render_sources([], None)


def test_render_timeline_dan_keandalan():
    import app as A
    tl = [{"name": "optimasi_kombinasi_voucher", "state": "ok", "ms": 800}]
    check = {"n_total": 1, "n_valid": 1, "cited": [{"valid": True, "sitasi_konteks": "X", "tag": "X"}]}
    html = A.render_timeline(tl, True, check)
    assert "Menghitung kombinasi dengan solver CSP" in html and "1 dari 1 cocok" in html
    assert A.render_timeline([]) == ""
    ctx = [{"sitasi": "X", "skor_similarity": 0.71, "isi_kebijakan": "isi"}]
    rel = A.render_reliability(ctx, check, {"status": "success"})
    assert "1/1" in rel and "0.71" in rel and "Solver CSP" in rel
    assert A.render_reliability(ctx, None, None) == ""
    out = A.render_sources(ctx, check, None, html)
    assert "Cara jawaban dibuat" in out and "dikutip" in out
