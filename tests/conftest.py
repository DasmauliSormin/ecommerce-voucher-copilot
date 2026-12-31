"""Pengaturan pytest tingkat proyek.

Catatan teknis (Windows): tes yang membuka server MCP lewat subprocess (tests/test_app_engine.py)
gagal dengan `PermissionError: [WinError 5]` pada CreateProcess jika dijalankan SETELAH tes
folder tests/knowledge_base (ChromaDB) dalam satu proses pytest. Dijalankan sendirian atau lebih dulu,
semua lulus. Sebagai penanganan, tes subprocess dijalankan paling awal. Penyebab akar belum diketahui.
"""

# Berkas tes yang membuka server MCP lewat subprocess. Semuanya dijalankan paling awal
# (lihat catatan di atas), sebelum tes ChromaDB di tests/knowledge_base.
TES_SUBPROCESS_MCP = ("test_app_engine", "test_sesi", "test_max_steps", "test_usage")


def pytest_collection_modifyitems(config, items):
    first = [i for i in items if any(n in str(i.fspath) for n in TES_SUBPROCESS_MCP)]
    rest = [i for i in items if i not in first]
    items[:] = first + rest