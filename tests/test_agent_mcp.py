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
  """Rubrik 3 (Skor 100): Kueri OOD ditolak dengan status NO_RELEVANT_DOCUMENT."""
  res = json.loads(
      search_sop_knowledge_base("Bagaimana resep memasak rendang daging sapi?")
  )
  assert res["status"] == "NO_RELEVANT_DOCUMENT"
  assert res["contexts"] == []
  