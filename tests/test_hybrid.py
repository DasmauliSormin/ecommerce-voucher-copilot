"""Tes pencarian hibrida (src/hybrid.py): tokenize, BM25Index.scores, dan rrf_fuse."""
import os
import sys

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(CURRENT_DIR, "..", "src")
if SRC_DIR not in sys.path:
    sys.path.append(SRC_DIR)

from hybrid import BM25Index, rrf_fuse, tokenize


def _indeks_kecil():
    ids = ["d1", "d2", "d3"]
    dokumen = [
        "voucher gratis ongkir berlaku untuk pengiriman reguler",
        "cashback gopay hanya berlaku untuk pembayaran gopay",
        "batas maksimum subsidi promo per transaksi",
    ]
    metadatas = [{}, {}, {}]
    return BM25Index(ids, dokumen, metadatas)


def test_tokenize_huruf_kecil_dan_buang_kata_umum():
    hasil = tokenize("Berapa Minimum Belanja untuk Voucher")
    assert hasil == ["minimum", "belanja", "voucher"]


def test_tokenize_teks_kosong():
    assert tokenize("") == []


def test_bm25_dokumen_relevan_punya_skor_tertinggi():
    indeks = _indeks_kecil()
    skor = indeks.scores("gratis ongkir")
    assert len(skor) == 3
    assert skor[0] == max(skor)
    assert skor[0] > 0


def test_bm25_kata_tidak_dikenal_skor_nol():
    indeks = _indeks_kecil()
    skor = indeks.scores("kata yang tidak ada sama sekali xyz")
    assert all(s == 0 for s in skor)


def test_rrf_fuse_paling_banyak_top_n():
    indeks = _indeks_kecil()
    hasil = rrf_fuse(["d2", "d1", "d3"], indeks, "gratis ongkir", top_n=2)
    assert len(hasil) <= 2


def test_rrf_fuse_id_berasal_dari_indeks():
    indeks = _indeks_kecil()
    hasil = rrf_fuse(["d3", "d1"], indeks, "subsidi promo", top_n=3)
    assert set(hasil).issubset(set(indeks.ids))


def test_rrf_fuse_kecocokan_kata_kunci_menaikkan_peringkat():
    # Peringkat vektor menaruh d2 paling atas, tetapi kata kunci "gratis ongkir"
    # hanya cocok dengan d1, sehingga d1 harus naik ke posisi pertama.
    indeks = _indeks_kecil()
    hasil = rrf_fuse(["d2", "d1", "d3"], indeks, "gratis ongkir", top_n=3)
    assert hasil[0] == "d1"
