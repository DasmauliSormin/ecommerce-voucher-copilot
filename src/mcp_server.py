import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from fastmcp import FastMCP
from pydantic import BaseModel, Field, ValidationError

# Pastikan folder src dapat diimpor saat dijalankan via stdio MCP
PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
  sys.path.insert(0, str(SRC_DIR))

from csp_solver import VoucherCSPSolver

# Constraint G1 (SOP_08_Ketentuan_Subsidi_Platform, Bab II Pasal 2): total manfaat per checkout maks. Rp100.000.
SUBSIDY_CAP_G1 = 100000.0

mcp = FastMCP("VoucherWise-Business-Tools")
DATA_PATH = PROJECT_ROOT / "Data" / "vouchers_real.json"


def _load_vouchers() -> List[Dict[str, Any]]:
  if not DATA_PATH.exists():
    return []
  with open(DATA_PATH, "r", encoding="utf-8") as f:
    data = json.load(f)
  return data if isinstance(data, list) else data.get("vouchers", [])


class OptimizeInput(BaseModel):
  subtotal_belanja: float = Field(
      ..., gt=0, description="Total belanja dalam Rupiah (wajib > 0)"
  )
  metode_pembayaran: str = Field(
      default="ALL",
      min_length=2,
      description="Metode pembayaran, misal: GOPAY, OVO, TRANSFER, ALL",
  )


class ValidateComboInput(BaseModel):
  subtotal_belanja: float = Field(..., gt=0)
  kode_voucher: List[str] = Field(
      ..., min_length=1, description="Daftar kode/nama voucher yang diuji"
  )


@mcp.tool()
def cek_katalog_voucher(kategori: str = "ALL") -> str:
  """Melihat daftar voucher aktif beserta syarat minimum belanja, plafon diskon, dan aturan eksklusivitas."""
  try:
    vouchers = _load_vouchers()
    if not vouchers:
      return json.dumps({
          "status": "error",
          "message": "Database vouchers_real.json kosong atau tidak ditemukan.",
      })

    kat_upper = kategori.strip().upper()
    if kat_upper != "ALL":
      vouchers = [
          v
          for v in vouchers
          if str(v.get("category", "")).upper() == kat_upper
      ]

    return json.dumps(
        {
            "status": "success",
            "jumlah_voucher": len(vouchers),
            "katalog": vouchers,
        },
        ensure_ascii=False,
    )
  except Exception as exc:
    return json.dumps(
        {"status": "error", "message": f"Gagal membaca katalog: {exc}"}
    )


@mcp.tool()
def optimasi_kombinasi_voucher(
    subtotal_belanja: float, metode_pembayaran: str = "ALL"
) -> str:
  """Menjalankan CSP Solver (Milestone 2) untuk mencari kombinasi voucher paling hemat dan sah sesuai aturan stacking."""
  try:
    validated = OptimizeInput(
        subtotal_belanja=subtotal_belanja, metode_pembayaran=metode_pembayaran
    )
  except ValidationError as ve:
    return json.dumps({
        "status": "error",
        "error_type": "VALIDATION_ERROR",
        "message": (
            f"Parameter tidak valid: {ve.errors()[0]['msg']}. Pastikan"
            " subtotal_belanja > 0."
        ),
    })

  try:
    vouchers = _load_vouchers()
    metode = validated.metode_pembayaran.strip().upper()

    # SOP_04 Bab II: voucher mitra pembayaran HANYA sah bila pengguna memilih metode yang sesuai.
    # Metode "ALL" (belum diketahui) -> hanya voucher universal; voucher khusus metode dicatat terpisah.
    filtered_vouchers, khusus_tidak_diikutkan = [], []
    for v in vouchers:
      req_pay = str(v.get("payment_method", "ALL")).upper()
      if req_pay in ("ALL", "") or req_pay == metode:
        filtered_vouchers.append(v)
      else:
        khusus_tidak_diikutkan.append({"kode": v.get("code") or v.get("name"), "hanya_untuk_metode": req_pay})

    solver = VoucherCSPSolver(filtered_vouchers, validated.subtotal_belanja, subsidy_cap=SUBSIDY_CAP_G1)
    selected_vouchers, max_benefit, exec_time = solver.solve_backtracking()

    terpilih = []
    for v in selected_vouchers:
      potongan = solver.calculate_single_benefit(v)
      terpilih.append({
          "kode": v.get("code") or v.get("name"),
          "kategori": v.get("category"),
          "penghematan_rp": potongan,
          "min_purchase_rp": v.get("min_purchase", 0),
      })

    total_bayar = max(0.0, validated.subtotal_belanja - max_benefit)
    return json.dumps(
        {
            "status": "success",
            "subtotal_awal_rp": validated.subtotal_belanja,
            "metode_pembayaran": metode,
            "voucher_terpilih": terpilih,
            "voucher_khusus_metode_tidak_diikutkan": khusus_tidak_diikutkan,
            "total_penghematan_rp": max_benefit,
            "nilai_voucher_sebelum_plafon_rp": solver.last_raw_benefit,
            "plafon_subsidi_g1_rp": SUBSIDY_CAP_G1,
            "terkena_plafon": solver.last_raw_benefit > SUBSIDY_CAP_G1,
            "total_bayar_akhir_rp": total_bayar,
            "statistik_csp": {
                "node_dieksplorasi": getattr(solver, "nodes_explored", None),
                "cabang_dipangkas": getattr(solver, "pruned_count", None),
                "waktu_komputasi_detik": round(exec_time, 6),
            },
        },
        ensure_ascii=False,
    )
  except Exception as exc:
    return json.dumps(
        {"status": "error", "message": f"Kesalahan eksekusi CSP Solver: {exc}"}
    )


@mcp.tool()
def validasi_manual_voucher(
    subtotal_belanja: float, kode_voucher: List[str]
) -> str:
  """Memvalidasi apakah kombinasi voucher tertentu pilihan pelanggan sah (tidak melanggar min_purchase dan mutual exclusivity)."""
  try:
    validated = ValidateComboInput(
        subtotal_belanja=subtotal_belanja, kode_voucher=kode_voucher
    )
  except ValidationError as ve:
    return json.dumps({
        "status": "error",
        "error_type": "VALIDATION_ERROR",
        "message": f"Input validasi salah: {ve.errors()[0]['msg']}",
    })

  vouchers = _load_vouchers()
  code_map = {
      str(v.get("code") or v.get("name")).upper(): (i, v)
      for i, v in enumerate(vouchers)
  }

  selected_indices = []
  not_found = []
  for c in validated.kode_voucher:
    key = c.strip().upper()
    if key in code_map:
      selected_indices.append(code_map[key][0])
    else:
      not_found.append(c)

  if not_found:
    return json.dumps({
        "status": "error",
        "message": f"Kode voucher tidak ditemukan di sistem: {not_found}",
    })

  solver = VoucherCSPSolver(vouchers, validated.subtotal_belanja)
  assignment: Dict[int, int] = {}
  total_benefit = 0.0

  for idx in selected_indices:
    v = vouchers[idx]
    v_name = v.get("code") or v.get("name")
    if not solver.is_consistent(idx, assignment):
      # Tentukan penyebab spesifik agar jawaban agen tidak menebak ("A atau B").
      min_p = float(v.get("min_purchase", 0) or 0)
      if validated.subtotal_belanja < min_p:
        jenis = "MINIMUM_BELANJA"
        bentrok = None
        alasan = (f"Voucher '{v_name}' mensyaratkan minimum belanja Rp{min_p:,.0f}, sedangkan subtotal "
                  f"Rp{validated.subtotal_belanja:,.0f} belum memenuhinya.")
      else:
        jenis = "SALING_EKSKLUSIF"
        bentrok = None
        for prev_idx, st in assignment.items():
          pv = vouchers[prev_idx]
          if st == 1 and (v.get("category") in pv.get("mutually_exclusive_with", [])
                          or pv.get("category") in v.get("mutually_exclusive_with", [])):
            bentrok = pv.get("code") or pv.get("name")
            break
        alasan = (f"Voucher '{v_name}' saling eksklusif dengan voucher '{bentrok}' "
                  f"(kategori yang sama: {v.get('category')}), sehingga tidak boleh digabung dalam satu transaksi.")
      return json.dumps({
          "status": "invalid_combination",
          "voucher_gagal": v_name,
          "jenis_pelanggaran": jenis,
          "voucher_bentrok": bentrok,
          "alasan": alasan,
      })
    assignment[idx] = 1
    total_benefit += solver.calculate_single_benefit(v)

  return json.dumps(
      {
          "status": "valid_combination",
          "voucher_valid": [c.upper() for c in validated.kode_voucher],
          "total_penghematan_rp": total_benefit,
          "total_bayar_akhir_rp": max(
              0.0, validated.subtotal_belanja - total_benefit
          ),
      },
      ensure_ascii=False,
  )


if __name__ == "__main__":
  mcp.run(transport="stdio")