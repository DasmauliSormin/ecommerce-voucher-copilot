"""Tes validasi sitasi (src/citations.py): extract_citations dan verify_citations."""
import os
import sys

CURRENT_DIR = os.path.dirname(os.path.abspath(__file__))
SRC_DIR = os.path.join(CURRENT_DIR, "..", "src")
if SRC_DIR not in sys.path:
    sys.path.append(SRC_DIR)

from citations import extract_citations, verify_citations

KONTEKS = [
    {
        "sumber_dokumen": "SOP_01_Syarat_Voucher_Platform.txt",
        "bagian": "BAB II: SKEMA MINIMUM BELANJA",
        "sitasi": "[SOP_01_Syarat_Voucher_Platform.txt | BAB II: SKEMA MINIMUM BELANJA]",
    }
]

TAG_VALID = "[SOP_01_Syarat_Voucher_Platform.txt | BAB II: SKEMA MINIMUM BELANJA]"


def test_extract_mengambil_tag_sitasi():
    hasil = extract_citations(f"Minimum belanja berlaku {TAG_VALID}.")
    assert len(hasil) == 1
    assert hasil[0]["dokumen"] == "SOP_01_Syarat_Voucher_Platform.txt"
    assert hasil[0]["bagian"] == "BAB II: SKEMA MINIMUM BELANJA"


def test_extract_teks_kosong():
    assert extract_citations("") == []
    assert extract_citations(None) == []


def test_sitasi_valid_diterima():
    hasil = verify_citations(f"Jawaban {TAG_VALID}.", KONTEKS)
    assert hasil["n_total"] == 1
    assert hasil["n_valid"] == 1
    assert hasil["all_valid"] is True


def test_sitasi_karangan_ditolak():
    jawaban = "Jawaban [SOP_99_Tidak_Ada.txt | BAB IX: KARANGAN]."
    hasil = verify_citations(jawaban, KONTEKS)
    assert hasil["n_total"] == 1
    assert hasil["n_valid"] == 0
    assert hasil["all_valid"] is False


def test_tanpa_sitasi_menghasilkan_nol():
    hasil = verify_citations("Jawaban tanpa sitasi apa pun.", KONTEKS)
    assert hasil["n_total"] == 0
    assert hasil["n_valid"] == 0
    assert hasil["all_valid"] is False


def test_sitasi_sama_tidak_dihitung_dua_kali():
    jawaban = f"Pertama {TAG_VALID}. Kedua {TAG_VALID}."
    hasil = verify_citations(jawaban, KONTEKS)
    assert hasil["n_total"] == 1


def test_campuran_valid_dan_karangan():
    jawaban = f"A {TAG_VALID}. B [SOP_99_Tidak_Ada.txt | BAB IX: KARANGAN]."
    hasil = verify_citations(jawaban, KONTEKS)
    assert hasil["n_total"] == 2
    assert hasil["n_valid"] == 1
    assert hasil["all_valid"] is False