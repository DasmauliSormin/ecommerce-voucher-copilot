import json
import time
from typing import Dict, List, Tuple


class VoucherCSPSolver:

    def __init__(self, vouchers_data: List[Dict], total_belanja: float, subsidy_cap: float = None):
        """Inisialisasi variabel keputusan, domain, dan batasan CSP.

        subsidy_cap: plafon subsidi global per checkout (Constraint G1, SOP_08 Pasal 2).
        Jika diisi, total manfaat dipangkas (capping) pada nilai tersebut. None = tanpa plafon.
        """
        self.vouchers = vouchers_data
        self.total_belanja = total_belanja
        self.subsidy_cap = subsidy_cap
        self.last_raw_benefit = 0.0  # total manfaat terpilih SEBELUM plafon
        self.num_vouchers = len(vouchers_data)

        # Variabel pelacak performa
        self.nodes_explored = 0
        self.pruned_count = 0

    def calculate_single_benefit(self, voucher: Dict) -> float:
        """Menghitung nominal potongan dari satu voucher berdasarkan total belanja."""
        if self.total_belanja < voucher["min_purchase"]:
            return 0.0

        if voucher["discount_type"] == "percent":
            raw_discount = (voucher["discount_value"] / 100.0) * self.total_belanja
            return min(raw_discount, float(voucher["max_discount"]))
        else:
            return float(voucher["discount_value"])

    def is_consistent(
        self, voucher_idx: int, current_assignment: Dict[int, int]
    ) -> bool:
        """Fungsi Batasan (Constraint Checker):

        1. Syarat Minimum Belanja
        2. Aturan Stacking / Mutual Exclusivity
        """
        candidate = self.vouchers[voucher_idx]

        # Batasan 1: Minimum Belanja
        if self.total_belanja < candidate["min_purchase"]:
            return False

        # Batasan 2: Mutual Exclusivity dengan voucher lain yang sudah diambil (assignment == 1)
        for prev_idx, status in current_assignment.items():
            if status == 1:
                prev_voucher = self.vouchers[prev_idx]

                # Cek apakah kategori saling membatasi
                if (
                    candidate["category"] in prev_voucher["mutually_exclusive_with"]
                    or prev_voucher["category"] in candidate["mutually_exclusive_with"]
                ):
                    return False

        return True


    def solve_backtracking(self) -> Tuple[List[Dict], float, float]:
        """Menjalankan Backtracking Search dengan Propagasi Batasan."""
        best_assignment = {}
        best_benefit = -1.0

        def backtrack(index: int, current_assignment: Dict[int, int]):
            nonlocal best_assignment, best_benefit
            self.nodes_explored += 1

            # Base Case: Seluruh voucher telah diputuskan (Goal State)
            if index == self.num_vouchers:
                raw_benefit = sum(
                    self.calculate_single_benefit(self.vouchers[i])
                    for i, val in current_assignment.items()
                    if val == 1
                )
                current_benefit = (
                    min(raw_benefit, float(self.subsidy_cap)) if self.subsidy_cap is not None else raw_benefit
                )
                n_chosen = sum(1 for v in current_assignment.values() if v == 1)
                n_best = sum(1 for v in best_assignment.values() if v == 1)
                # Lebih hemat menang; jika imbang (mis. sama-sama kena plafon), pilih voucher lebih sedikit.
                if current_benefit > best_benefit or (current_benefit == best_benefit and n_chosen < n_best):
                    best_benefit = current_benefit
                    best_assignment = current_assignment.copy()
                    self.last_raw_benefit = raw_benefit
                return

            # Opsi 1: Coba AMBIL Voucher (Assignment = 1)
            if self.is_consistent(index, current_assignment):
                current_assignment[index] = 1
                backtrack(index + 1, current_assignment)
                del current_assignment[index]
            else:
                self.pruned_count += 1  # Cabang terpangkas oleh batasan

            # Opsi 2: Coba LEWATI Voucher (Assignment = 0)
            current_assignment[index] = 0
            backtrack(index + 1, current_assignment)
            del current_assignment[index]

        start_time = time.perf_counter()
        backtrack(0, {})
        execution_time = time.perf_counter() - start_time

        # Rekonstruksi hasil voucher terpilih
        selected_vouchers = [
            self.vouchers[i] for i, val in best_assignment.items() if val == 1
        ]
        return selected_vouchers, best_benefit, execution_time


def main():
    print("==================================================")
    print("=== VOUCHERWISE - CSP SOLVER (MILESTONE 2) ===")
    print("==================================================\n")

    # Load dataset JSON lokal
    try:
        with open("data/vouchers_real.json", "r") as f:
            vouchers_data = json.load(f)
    except FileNotFoundError:
        print("[ERROR] File 'data/vouchers_real.json' tidak ditemukan!")
        return

    # Input bebas total belanja dari user
    try:
        user_input = input("Masukkan Total Belanja Keranjang (Rp): ")
        total_belanja = float(user_input)
    except ValueError:
        print("[ERROR] Masukkan angka yang valid!")
        return

    # Inisialisasi dan Jalankan Solver
    solver = VoucherCSPSolver(vouchers_data, total_belanja)
    selected_vouchers, total_benefit, exec_time = solver.solve_backtracking()

    # Tampilkan Hasil
    print("\n--------------------------------------------------")
    print("MEMPROSES PROPAGASI BATASAN (CSP BACKTRACKING)...")
    print(f"- Total Voucher Diuji       : {solver.num_vouchers}")
    print(f"- Node Dieksplorasi         : {solver.nodes_explored}")
    print(f"- Cabang Terpangkas (Pruned): {solver.pruned_count}")
    print(f"- Waktu Komputasi          : {exec_time * 1000:.3f} ms")

    print("\n==================================================")
    print("HASIL REKOMENDASI KOMBINASI VOUCHER OPTIMAL:")
    if not selected_vouchers or total_benefit == 0:
        print("Tidak ada voucher yang memenuhi syarat/valid.")
    else:
        for idx, v in enumerate(selected_vouchers, 1):
            benefit_val = solver.calculate_single_benefit(v)
            print(
                f"{idx}. {v['code']} ({v['category']}) -> Hemat Rp {benefit_val:,.2f}"
            )

        total_bayar = max(0.0, total_belanja - total_benefit)
        print("--------------------------------------------------")
        print(f"Total Penghematan : Rp {total_benefit:,.2f}")
        print(f"Harga Akhir Bayar : Rp {total_bayar:,.2f}")
    print("==================================================")


if __name__ == "__main__":
    main()