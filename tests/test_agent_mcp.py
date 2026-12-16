import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from mcp_server import optimasi_kombinasi_voucher, validasi_manual_voucher
from rag_tool import search_sop_knowledge_base


def test_mcp_rejects_negative_subtotal():
  """Rubrik 2 (Skor 100): Validasi argumen ketat menolak subtotal <= 0 tanpa crash."""
  res = json.loads(optimasi_kombinasi_voucher(subtotal_belanja=-50000))
  assert res["status"] == "error"
  assert res["error_type"] == "VALIDATION_ERROR"


def test_mcp_optimasi_valid_cart():
  """Rubrik 2: Server MCP berhasil mengeksekusi CSPSolver pada keranjang valid."""
  res = json.loads(optimasi_kombinasi_voucher(subtotal_belanja=400000))
  assert res["status"] == "success"
  assert res["total_penghematan_rp"] > 0
  assert res["total_bayar_akhir_rp"] < 400000


def test_mcp_validasi_kombinasi_tidak_ditemukan():
  """Rubrik 2: Penanganan kode voucher tidak terdaftar berjalan aman."""
  res = json.loads(
      validasi_manual_voucher(
          subtotal_belanja=300000, kode_voucher=["VOUCHER_PALSU_999"]
      )
  )
  assert res["status"] == "error"


def test_rag_ood_safe_refusal():
  """Rubrik 3: kueri di luar domain ditolak oleh ambang kemiripan (bukan daftar kata kunci)."""
  import pytest

  res = json.loads(
      search_sop_knowledge_base("Bagaimana resep memasak rendang daging sapi?")
  )
  if res["status"] == "ERROR":
    pytest.skip("Indeks ChromaDB belum dibangun (jalankan src/build_index.py).")
  assert res["status"] == "NO_RELEVANT_DOCUMENT"
  assert res["contexts"] == []
  assert "skor_tertinggi" in res


def test_rag_three_tier_status(monkeypatch):
  """Status RAG: <0,40 ditolak, 0,40-0,55 keyakinan rendah, >=0,55 keyakinan tinggi."""
  import numpy as np
  import rag_tool

  class FakeEmb:
    def embed_queries(self, texts):
      return [np.zeros(3, dtype="float32")]

  def fake_collection(sim):
    class C:
      def count(self):
        return 1

      def query(self, **kw):
        return {
            "documents": [["isi"]],
            "metadatas": [[{"file_sumber": "SOP_02_Subsidi_Gratis_Ongkir.txt", "section_path": "BAB I"}]],
            "distances": [[1.0 - sim]],
            "ids": [["SOP_02::0001::abc"]],
        }

    return C()

  monkeypatch.setattr(rag_tool, "get_embedder", lambda k: FakeEmb())
  monkeypatch.setattr(rag_tool, "get_client", lambda d: None)
  monkeypatch.setattr(rag_tool, "RETRIEVAL_MODE", "dense")
  for sim, expected in ((0.20, "NO_RELEVANT_DOCUMENT"), (0.45, "LOW_CONFIDENCE_CONTEXT"), (0.70, "GROUNDED_CONTEXT_FOUND")):
    monkeypatch.setattr(rag_tool, "get_collection", lambda c, n, s=sim: fake_collection(s))
    res = json.loads(rag_tool.search_sop_knowledge_base("pertanyaan uji"))
    assert res["status"] == expected, (sim, res)
  assert res["contexts"][0]["keyakinan"] == "tinggi"


def test_rag_hybrid_promotes_keyword_match(monkeypatch):
  """Mode hybrid: chunk dengan kata kunci yang cocok naik peringkat walau peringkat vektornya rendah."""
  import numpy as np
  import rag_tool

  texts = {
      "A::0001::a": ("Aturan umum voucher platform dan minimum belanja.", "SOP_01_A.txt", 0.70),
      "B::0001::b": ("Ketentuan metode pembayaran e-wallet.", "SOP_04_B.txt", 0.65),
      "C::0001::c": ("Akun yang masuk blacklist selama 30 hari.", "SOP_07_C.txt", 0.60),
  }
  ids = list(texts)

  class FakeEmb:
    def embed_queries(self, t):
      return [np.zeros(3, dtype="float32")]

  class C:
    name = "fake_hybrid"

    def count(self):
      return 3

    def query(self, **kw):
      return {
          "ids": [ids],
          "documents": [[texts[i][0] for i in ids]],
          "metadatas": [[{"file_sumber": texts[i][1], "section_path": "BAB"} for i in ids]],
          "distances": [[1.0 - texts[i][2] for i in ids]],
      }

    def get(self, where=None, include=None):
      sel = [i for i in ids if not where or texts[i][1] == where["file_sumber"]]
      return {
          "ids": sel,
          "documents": [texts[i][0] for i in sel],
          "metadatas": [{"file_sumber": texts[i][1], "chunk_index": k} for k, i in enumerate(sel)],
      }

  monkeypatch.setattr(rag_tool, "get_embedder", lambda k: FakeEmb())
  monkeypatch.setattr(rag_tool, "get_client", lambda d: None)
  monkeypatch.setattr(rag_tool, "get_collection", lambda c, n: C())
  rag_tool._BM25_CACHE.clear()
  monkeypatch.setattr(rag_tool, "RETRIEVAL_MODE", "dense")
  dense = json.loads(rag_tool.search_sop_knowledge_base("berapa hari blacklist", top_k=2))
  assert dense["contexts"][0]["sumber_dokumen"] == "SOP_01_A.txt"
  monkeypatch.setattr(rag_tool, "RETRIEVAL_MODE", "hybrid")
  hyb = json.loads(rag_tool.search_sop_knowledge_base("berapa hari blacklist", top_k=2))
  assert hyb["contexts"][0]["sumber_dokumen"] == "SOP_07_C.txt"


def test_rag_expands_parent_document(monkeypatch):
  """Potongan lain dari dokumen teratas ikut sebagai konteks pendukung (mis. batas 500 km di Bab I)."""
  import numpy as np
  import rag_tool

  rows = {
      "S2::0::a": ("BAB I: Cakupan dibatasi 500 km dari gudang.", "SOP_02.txt", 0.30, 0),
      "S2::1::b": ("BAB II: Subsidi ongkir antar-pulau maksimal Rp20.000.", "SOP_02.txt", 0.70, 1),
      "S9::0::c": ("Segmen pengguna baru.", "SOP_09.txt", 0.20, 0),
  }
  ids = list(rows)

  class FakeEmb:
    def embed_queries(self, t):
      return [np.zeros(3, dtype="float32")]

  class C:
    name = "fake_parent"

    def count(self):
      return 3

    def query(self, **kw):
      o = sorted(ids, key=lambda i: -rows[i][2])  # Chroma mengurutkan dari yang terdekat
      return {"ids": [o], "documents": [[rows[i][0] for i in o]],
              "metadatas": [[{"file_sumber": rows[i][1], "section_path": "B", "chunk_index": rows[i][3]} for i in o]],
              "distances": [[1.0 - rows[i][2] for i in o]]}

    def get(self, where=None, include=None):
      sel = [i for i in ids if not where or rows[i][1] == where["file_sumber"]]
      return {"ids": sel, "documents": [rows[i][0] for i in sel],
              "metadatas": [{"file_sumber": rows[i][1], "section_path": "B", "chunk_index": rows[i][3]} for i in sel]}

  monkeypatch.setattr(rag_tool, "get_embedder", lambda k: FakeEmb())
  monkeypatch.setattr(rag_tool, "get_client", lambda d: None)
  monkeypatch.setattr(rag_tool, "get_collection", lambda c, n: C())
  monkeypatch.setattr(rag_tool, "RETRIEVAL_MODE", "dense")
  res = json.loads(rag_tool.search_sop_knowledge_base("ongkir luar pulau", top_k=1))
  assert res["status"] == "GROUNDED_CONTEXT_FOUND"
  labels = [c["keyakinan"] for c in res["contexts"]]
  assert labels == ["tinggi", "pendukung"]
  assert "500 km" in res["contexts"][1]["isi_kebijakan"]


def test_payment_filter_excludes_gopay_voucher_for_ovo():
  import mcp_server

  ovo = json.loads(mcp_server.optimasi_kombinasi_voucher(400000, "OVO"))
  gopay = json.loads(mcp_server.optimasi_kombinasi_voucher(400000, "GOPAY"))
  assert "GOPAY_CASHBACK_15" not in [v["kode"] for v in ovo["voucher_terpilih"]]
  assert "GOPAY_CASHBACK_15" in [v["kode"] for v in gopay["voucher_terpilih"]]


def test_payment_all_excludes_method_specific_vouchers():
  """Metode belum diketahui (ALL): voucher khusus GoPay tidak ikut, tetapi dilaporkan agar bisa dijelaskan."""
  import mcp_server

  r = json.loads(mcp_server.optimasi_kombinasi_voucher(250000, "ALL"))
  assert "GOPAY_CASHBACK_15" not in [v["kode"] for v in r["voucher_terpilih"]]
  assert any(x["kode"] == "GOPAY_CASHBACK_15" and x["hanya_untuk_metode"] == "GOPAY"
             for x in r["voucher_khusus_metode_tidak_diikutkan"])


def test_validation_reason_is_specific():
    """Alasan penolakan harus spesifik: saling eksklusif vs minimum belanja (bukan 'A atau B')."""
    import mcp_server

    r = json.loads(mcp_server.validasi_manual_voucher(500000, ["PAYDAY_BIGSALE_20", "MANTAP_DEAL_30K"]))
    assert r["status"] == "invalid_combination"
    assert r["jenis_pelanggaran"] == "SALING_EKSKLUSIF" and r["voucher_bentrok"] == "PAYDAY_BIGSALE_20"

    r2 = json.loads(mcp_server.validasi_manual_voucher(100000, ["PAYDAY_BIGSALE_20"]))
    assert r2["jenis_pelanggaran"] == "MINIMUM_BELANJA"
