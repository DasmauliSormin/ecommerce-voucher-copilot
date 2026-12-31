# Berkas tes yang membuka server MCP lewat subprocess. Semuanya dijalankan paling awal
# (lihat catatan di atas), sebelum tes ChromaDB di tests/knowledge_base.
TES_SUBPROCESS_MCP = ("test_app_engine", "test_sesi", "test_max_steps", "test_usage")


def pytest_collection_modifyitems(config, items):
    first = [i for i in items if any(n in str(i.fspath) for n in TES_SUBPROCESS_MCP)]
    rest = [i for i in items if i not in first]
    items[:] = first + rest