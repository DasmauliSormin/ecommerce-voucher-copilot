"""Pengaturan pytest tingkat proyek.

Catatan teknis (Windows): tes yang membuka server MCP lewat subprocess (tests/test_app_engine.py)
gagal dengan `PermissionError: [WinError 5]` pada CreateProcess jika dijalankan SETELAH tes
folder tests/knowledge_base (ChromaDB) dalam satu proses pytest. Dijalankan sendirian atau lebih dulu,
semua lulus. Sebagai penanganan, tes subprocess dijalankan paling awal. Penyebab akar belum diketahui.
"""


def pytest_collection_modifyitems(config, items):
    first = [i for i in items if "test_app_engine" in str(i.fspath)]
    rest = [i for i in items if "test_app_engine" not in str(i.fspath)]
    items[:] = first + rest
